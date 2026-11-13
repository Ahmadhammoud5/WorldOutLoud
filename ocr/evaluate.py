"""Opt-in manifest evaluation. No downloads; explicit reports may contain OCR text."""

import argparse
from collections import defaultdict
from contextlib import redirect_stdout
from datetime import datetime, timezone
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import warnings
from time import perf_counter

from .evidence import build_evidence
from .extractor import (ARABIC_PROFILES, DEFAULT_MODEL_ROOT, MAX_IMAGE_BYTES,
                        MAX_IMAGE_PIXELS, OCRError, OCRExtractor, RECOGNITION_MODELS)
from .metrics import aggregate_metrics, recognition_metrics


class EvaluationError(ValueError):
    """Fixed diagnostics: no source paths, media or vendor exception details."""


def _reject_constant(_value):
    raise ValueError("Nonstandard JSON constant")


def load_manifest(path: str | Path) -> tuple[dict, list[dict]]:
    """Validate labeled images before loading a model. Pending rows remain pending."""
    from PIL import Image
    try:
        path = Path(path).resolve()
        if path.stat().st_size > 2 * 1024 * 1024:
            raise EvaluationError("Evaluation manifest is too large.")
        document = json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_constant)
        if document.get("schema_version") != "1.0" or not isinstance(document.get("samples"), list):
            raise EvaluationError("Use evaluation manifest schema 1.0 with a samples list.")
        seen, records = set(), []
        for sample in document["samples"]:
            if not isinstance(sample, dict):
                raise EvaluationError("Invalid evaluation sample.")
            sample = dict(sample)
            identifier = sample.get("id")
            if not isinstance(identifier, str) or not identifier.strip() or identifier in seen:
                raise EvaluationError("Evaluation sample IDs must be nonempty and unique.")
            seen.add(identifier)
            if sample.get("language") not in RECOGNITION_MODELS:
                raise EvaluationError("Evaluation language must be en, fr, or ar.")
            if not all(isinstance(sample.get(k), str) and sample[k] for k in ("scenario", "split")):
                raise EvaluationError("Each sample needs scenario and split metadata.")
            if sample.get("status") == "missing_data":
                if sample.get("image") is not None or sample.get("expected_text") is not None:
                    raise EvaluationError("Pending rows must not pretend to contain labeled images.")
                records.append(sample)
                continue
            if sample.get("status") != "ready" or not isinstance(sample.get("expected_text"), str):
                raise EvaluationError("Ready samples require explicit ground-truth text.")
            if sample.get("ground_truth_verified") is not True:
                raise EvaluationError("Ground truth must be verified independently of OCR output.")
            provenance = sample.get("provenance", {})
            if (not isinstance(provenance, dict) or provenance.get("kind") not in ("synthetic", "project_owned", "licensed")
                    or not all(isinstance(provenance.get(k), str) and provenance[k].strip()
                               for k in ("source", "rights", "ground_truth_origin"))):
                raise EvaluationError("Ready images require declared provenance and usage rights.")
            relative = sample.get("image")
            if not isinstance(relative, str) or ":" in relative or "\\" in relative:
                raise EvaluationError("Use local relative image paths inside the manifest directory.")
            image_path = (path.parent / relative).resolve()
            if Path(relative).is_absolute() or not image_path.is_relative_to(path.parent):
                raise EvaluationError("Evaluation images must remain inside the manifest directory.")
            if image_path.stat().st_size > MAX_IMAGE_BYTES:
                raise EvaluationError("Evaluation image exceeds the encoded-byte limit.")
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            if digest != sample.get("sha256"):
                raise EvaluationError("Evaluation image hash does not match the labeled manifest.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(image_path, formats=("PNG", "JPEG", "WEBP")) as image:
                    if image.width * image.height > MAX_IMAGE_PIXELS or getattr(image, "n_frames", 1) != 1:
                        raise EvaluationError("Provide bounded, single still evaluation images.")
                    image.load()
                    sample["resolution"] = [image.width, image.height]
            sample["_path"] = image_path
            records.append(sample)
        return document, records
    except EvaluationError:
        raise
    except (OSError, ValueError, TypeError, AttributeError, KeyError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise EvaluationError("Cannot read a valid local evaluation manifest and its images.") from None


def coverage(records: list[dict]) -> dict:
    counts = {language: {"ready": 0, "missing_data": 0} for language in RECOGNITION_MODELS}
    for sample in records:
        counts[sample["language"]][sample["status"]] += 1
    return {"by_language": counts,
            "ready_images": sum(v["ready"] for v in counts.values()),
            "missing_data": [{k: s.get(k) for k in ("id", "language", "scenario", "split", "reason")}
                             for s in records if s["status"] == "missing_data"]}


def environment_info() -> dict:
    packages = {}
    for name in ("paddleocr", "paddlepaddle", "paddlex", "numpy", "Pillow", "opencv-python", "opencv-contrib-python", "opencv-python-headless", "python-bidi"):
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    hardware = {"cpu": platform.processor() or None, "logical_cores": os.cpu_count(), "memory_bytes": None}
    if sys.platform == "darwin":
        for key, name in (("cpu", "machdep.cpu.brand_string"), ("memory_bytes", "hw.memsize")):
            try:
                result = subprocess.run(["/usr/sbin/sysctl", "-n", name], capture_output=True, text=True, timeout=3)
                if result.returncode == 0:
                    hardware[key] = int(result.stdout) if key == "memory_bytes" else result.stdout.strip()
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
    try:
        import cv2
        opencv = {"version": cv2.__version__, "threads": cv2.getNumThreads()}
    except ImportError:
        opencv = None
    return {"python": platform.python_version(), "os": platform.system(), "os_release": platform.release(),
            "architecture": platform.machine(), "hardware": hardware, "packages": packages,
            "device": "cpu", "opencv_runtime": opencv, "OMP_NUM_THREADS": os.environ.get("OMP_NUM_THREADS"),
            "background_load": "uncontrolled; no concurrent evaluation workers"}


def _summarize(records: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for record in records:
        groups[(record["language"], record["arabic_profile"], record["provenance"]["kind"], record["split"])].append(record)
    result = []
    for (language, profile, kind, split), images in sorted(groups.items()):
        successful = [item["metrics"] for item in images if item["metrics"] is not None]
        metrics = aggregate_metrics(successful)
        times = [run["seconds"] for item in images for run in item["runs"] if run["status"] == "ok"]
        result.append({"language": language, "arabic_profile": profile, "source_kind": kind, "split": split,
                       "eligible_images": len(images), "successful_images": len(successful),
                       "failed_images": len(images) - len(successful), "metrics": metrics,
                       "end_to_end_exact_match_accuracy": metrics["exact_matches"] / len(images),
                       "median_warm_seconds": statistics.median(times) if times else None,
                       "max_warm_seconds": max(times) if times else None})
    return result


def evaluate_manifest(path: str | Path, *, model_root: str | Path = DEFAULT_MODEL_ROOT,
                      repeats: int = 3, arabic_profiles=("default", "compact", "binarized"),
                      extractor_factory=OCRExtractor, timer=perf_counter) -> dict:
    """Real inference by default; injection is for separate lightweight unit tests."""
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1:
        raise EvaluationError("Repeats must be a positive integer.")
    if not arabic_profiles or len(set(arabic_profiles)) != len(arabic_profiles) or any(p not in ARABIC_PROFILES for p in arabic_profiles):
        raise EvaluationError("Choose unique supported Arabic profiles.")
    document, samples = load_manifest(path)
    ready = [s for s in samples if s["status"] == "ready"]
    if not ready:
        raise EvaluationError("No labeled images are ready. Collect verified data before inference.")
    engines, initialization, records = {}, [], []
    for language in RECOGNITION_MODELS:
        images = [s for s in ready if s["language"] == language]
        if not images:
            continue
        profiles = arabic_profiles if language == "ar" else ("default",)
        for profile in profiles:
            start = timer()
            extractor = extractor_factory(language=language, arabic_profile=profile, model_root=model_root)
            constructor = timer() - start
            start = timer()
            timing = {"language": language, "arabic_profile": profile, "constructor_seconds": constructor}
            try:
                extractor.initialize()
                timing["initialization_seconds"] = timer() - start
                engines[(language, profile)] = extractor
                start = timer()
                extractor.extract_text(images[0]["_path"])
                timing["first_extract_seconds"] = timer() - start
                timing["cold_start_seconds"] = timing["initialization_seconds"] + timing["first_extract_seconds"]
                timing["first_image_id"] = images[0]["id"]
                timing["status"] = "ok"
            except (OCRError, ValueError) as error:
                timing.update(status="error", error_type=type(error).__name__,
                              stage="first_extract" if "initialization_seconds" in timing else "initialization")
            initialization.append(timing)
        for image in images:
            runs = {profile: [] for profile in profiles}
            for repeat in range(repeats):
                for profile in (profiles if repeat % 2 == 0 else tuple(reversed(profiles))):
                    engine = engines.get((language, profile))
                    if engine is None:
                        runs[profile].append({"status": "error", "error_type": "initialization_failed", "seconds": None})
                        continue
                    start = timer()
                    try:
                        lines = engine.extract_text(image["_path"])
                        evidence = build_evidence(lines, language=language, arabic_profile=profile,
                                                  image_size=tuple(image["resolution"]))
                        seconds = timer() - start
                        runs[profile].append({"status": "ok", "seconds": seconds, "evidence": evidence})
                    except (OCRError, ValueError) as error:
                        runs[profile].append({"status": "error", "error_type": type(error).__name__, "seconds": timer() - start})
            for profile in profiles:
                first = runs[profile][0]
                actual = first["evidence"]["text"] if first["status"] == "ok" else None
                record = {k: image.get(k) for k in ("id", "language", "scenario", "split", "condition", "sha256", "resolution", "provenance", "expected_text", "derived_from")}
                record.update(arabic_profile=profile, runs=runs[profile],
                              metrics=recognition_metrics(image["expected_text"], actual) if actual is not None else None,
                              repeat_consistent=(all(r["status"] == "ok" for r in runs[profile])
                                                 and len({r["evidence"]["text"] for r in runs[profile] if r["status"] == "ok"}) == 1))
                records.append(record)
    fingerprints = {}
    for directory in ("PP-OCRv5_mobile_det_infer", *(f"{v}_infer" for v in RECOGNITION_MODELS.values())):
        for name in ("inference.yml", "inference.json", "inference.pdiparams"):
            file = Path(model_root) / directory / name
            if file.is_file():
                fingerprints[f"{directory}/{name}"] = hashlib.sha256(file.read_bytes()).hexdigest()
    failures = (sum(run["status"] != "ok" for record in records for run in record["runs"])
                + sum(item["status"] != "ok" for item in initialization))
    sources = {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
               for name in ("extractor.py", "evidence.py", "evaluate.py", "metrics.py",
                            "build_evaluation.py", "render_fixture.swift", "arabic_benchmark.py", "multilingual_smoke_test.py")}
    return {"schema_version": "1.0", "created_utc": datetime.now(timezone.utc).isoformat(),
            "dataset": document.get("description"), "manifest_sha256": hashlib.sha256(Path(path).read_bytes()).hexdigest(),
            "environment": environment_info(), "coverage": coverage(samples), "repeats": repeats,
            "initialization": initialization, "model_fingerprints": fingerprints, "source_fingerprints": sources,
            "records": records, "summary": _summarize(records), "runtime_failures": failures,
            "detection_metrics": {"status": "not_evaluated", "reason": "No verified region-level detection ground truth."},
            "method": {"accuracy": "First measured run per unique image; raw vendor order; NFC-only scoring; no text repair or GT alignment.",
                       "wer": "Whitespace tokens; punctuation, diacritics and digits retained. Not morphological Arabic tokenization.",
                       "timing": "Fresh extractor initialization and first extract separately; warm calls include file decode/copy, preprocess, predict, parse and evidence conversion, exclude report writing.",
                       "cold_limit": "Process imports, filesystem/vendor caches and background load not isolated. Later initializations share the process runtime.",
                       "errors": "Failed first runs excluded from CER/WER, counted as non-exact in end-to-end exact accuracy. Coverage/failures must accompany metrics.",
                       "repeats": "Repeated timing calls do not increase the independent accuracy sample count."},
            "limitations": document.get("limitations", [])}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--report", type=Path, help="Explicit output JSON; may contain text/ground truth. Keep ignored.")
    parser.add_argument("--model-root", type=Path, default=DEFAULT_MODEL_ROOT)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--arabic-profiles", nargs="+", choices=tuple(ARABIC_PROFILES), default=list(ARABIC_PROFILES))
    parser.add_argument("--validate-only", action="store_true", help="Check provenance, hashes and coverage without loading models")
    args = parser.parse_args(argv)
    if not args.validate_only and args.report is None:
        parser.error("--report is required for an explicit evaluation run")
    try:
        if args.validate_only:
            _, records = load_manifest(args.manifest)
            print(json.dumps(coverage(records), ensure_ascii=False, allow_nan=False))
            return 0
        # Explicit local evaluation CLI: suppress vendor source probes before any
        # Paddle import. Library callers configure their process in the same way.
        os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["HF_DATASETS_OFFLINE"] = "1"
        with redirect_stdout(sys.stderr):
            report = evaluate_manifest(args.manifest, model_root=args.model_root, repeats=args.repeats,
                                       arabic_profiles=tuple(args.arabic_profiles))
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print(json.dumps({"summary": report["summary"], "runtime_failures": report["runtime_failures"],
                          "coverage": report["coverage"]}, ensure_ascii=False, allow_nan=False))
        return 1 if report["runtime_failures"] else 0
    except (EvaluationError, OCRError, OSError) as error:
        print(str(error) if isinstance(error, (EvaluationError, OCRError)) else "Cannot write the evaluation report.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
