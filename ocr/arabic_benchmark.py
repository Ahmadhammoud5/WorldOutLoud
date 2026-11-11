"""Opt-in synthetic Arabic tuning/held-out evaluation; no model downloads.

Metrics include raw API-order CER and geometry-aligned CER to distinguish
segmentation/ordering errors from recognition errors. Ground truth is never used
to alter model output. Run from the repository root in the OCR environment.
"""

import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import statistics
import subprocess
from time import perf_counter

import cv2
import numpy as np
from PIL import Image

from .extractor import DEFAULT_MODEL_ROOT, OCRExtractor, _binarize, _parse_prediction
from .metrics import character_errors, fixture_rows
from .smoke_test import validate_geometry

DEVELOPMENT = [
    ("challenge", "Arial", 90, ["مختبر الحاسوب", "الغرفة: 204", "الوقت: ١٢:٣٠"]),
    ("challenge_tahoma", "Tahoma", 90, ["مختبر الحاسوب", "الغرفة: 204", "الوقت: ١٢:٣٠"]),
    ("standard", "Tahoma", 90, ["مرحبا بالعالم", "الغرفة ٢٠٤", "مرحبا، بالعالم؟"]),
    ("numbers", "Arial", 90, ["الغرفة 204", "الساعة 12:30", "السعر: 25.50"]),
    ("mixed", "Tahoma", 90, ["مختبر LAB 204", "Wi-Fi: متصل", "الباب A-12"]),
    ("punctuation", "Geeza Pro", 90, ["مرحبا!", "مرحبا، بالعالم؟", "رقم الهاتف: ٠١٢٣٤٥٦٧٨٩"]),
]
HELD_OUT = [
    ("heldout_a", "Tahoma", 90, ["الطابق B2", "الموعد 09:45", "السعر ١٥٫٧٥"]),
    ("heldout_b", "Arial", 90, ["مختبر العلوم", "الغرفة: ٣٠٥", "الوقت: ١٤:٢٠"]),
    ("heldout_c", "Geeza Pro", 90, ["اتصل: 123-456", "النتيجة ٩٨٪", "اضغط OK"]),
    ("heldout_small", "Arial", 72, ["المدخل 12", "المخرج ١٣", "مفتوح؟ نعم!"]),
]
SETTINGS = {
    "baseline": {},
    "max960": {"text_det_limit_side_len": 960, "text_det_limit_type": "max"},
    "max1280": {"text_det_limit_side_len": 1280, "text_det_limit_type": "max"},
    "min960": {"text_det_limit_side_len": 960, "text_det_limit_type": "min"},
    "low_threshold": {"text_det_thresh": 0.1, "text_det_box_thresh": 0.3},
    "unclip2": {"text_det_unclip_ratio": 2.0},
    "max960_unclip2": {"text_det_limit_side_len": 960, "text_det_limit_type": "max", "text_det_unclip_ratio": 2.0},
    "half": {}, "double": {}, "otsu": {}, "clahe": {}, "padding": {},
}


def prepare(image, profile):
    scale, offset = 1.0, 0
    if profile in ("half", "double"):
        scale = .5 if profile == "half" else 2.
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    elif profile == "otsu":
        image = _binarize(image)
    elif profile == "clahe":
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        gray = cv2.createCLAHE(clipLimit=2., tileGridSize=(8, 8)).apply(gray)
        image = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    elif profile == "padding":
        offset = 30
        image = cv2.copyMakeBorder(image, offset, offset, offset, offset,
                                   cv2.BORDER_CONSTANT, value=(255, 255, 255))
    return image, scale, offset


def evaluate(pipeline, image, expected, profile):
    start = perf_counter()
    prepared, scale, offset = prepare(image, profile)
    prediction = pipeline.predict(input=prepared, **SETTINGS[profile])
    lines = [line.to_dict() for line in _parse_prediction(prediction)]
    for line in lines:
        line["coordinates"] = [[(x-offset)/scale, (y-offset)/scale]
                               for x, y in line["coordinates"]]
    seconds = perf_counter() - start
    # Padded-image polygons may slightly cross the original boundary; record
    # preprocessing experiments without silently clipping those coordinates.
    if profile != "padding":
        validate_geometry(lines, (image.shape[1], image.shape[0]))
    raw = "\n".join(line["text"] for line in lines)
    aligned = fixture_rows(lines, len(expected))
    reference = "\n".join(expected)
    return {"lines": lines, "raw_text": raw, "aligned_rows": aligned,
            "raw": character_errors(reference, raw),
            "aligned": character_errors(reference, "\n".join(aligned)),
            "seconds": seconds, "effective_detection": prediction[0]["text_det_params"]}


def summarize(records):
    summary = {}
    for kind in ("raw", "aligned"):
        edits = sum(item[kind]["edits"] for item in records)
        characters = sum(item[kind]["characters"] for item in records)
        summary[kind] = {"edits": edits, "characters": characters, "cer": edits/characters}
    summary["median_seconds"] = statistics.median(item["seconds"] for item in records)
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "heldout"), default="development")
    parser.add_argument("--profiles", nargs="+", choices=tuple(SETTINGS), default=["baseline", "max960"])
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_MODEL_ROOT / "arabic-benchmark")
    args = parser.parse_args(argv)
    if args.repeats < 1:
        parser.error("repeats must be positive")
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    fixtures = DEVELOPMENT if args.split == "development" else HELD_OUT
    renderer = Path(__file__).with_name("render_fixture.swift")
    extractor = OCRExtractor(language="ar")
    images = []
    for name, font, size, expected in fixtures:
        input_path, image_path = output / f"{name}.input.json", output / f"{name}.png"
        input_path.write_text(json.dumps({"lines": expected, "rtl": True, "font": font,
                                          "font_size": size}, ensure_ascii=False))
        rendered = subprocess.run(["xcrun", "swift", "-module-cache-path", str(DEFAULT_MODEL_ROOT / ".swift-module-cache"),
            str(renderer), str(input_path), str(image_path)], capture_output=True, text=True, timeout=180, check=True)
        with Image.open(image_path) as opened:
            image = np.asarray(opened.convert("RGB"))[:, :, ::-1].copy()
        metadata = json.loads(rendered.stdout)
        metadata["image_sha256"] = hashlib.sha256(image_path.read_bytes()).hexdigest()
        images.append((name, expected, image, metadata))
    # Warm models before comparison; use predict directly with explicit profiles
    # so the baseline remains reproducible after a product default changes.
    extractor.extract_text(images[0][2])
    pipeline = extractor._pipeline
    records = {profile: [] for profile in args.profiles}
    for repeat in range(args.repeats):
        # Alternate profile order to reduce systematic warm-up/order bias.
        profiles = args.profiles if repeat % 2 == 0 else list(reversed(args.profiles))
        for name, expected, image, metadata in images:
            for profile in profiles:
                result = evaluate(pipeline, image, expected, profile)
                result.update({"fixture": name, "expected": expected, "repeat": repeat, "rendering": metadata})
                records[profile].append(result)
            print(name, {p: round(records[p][-1]["raw"]["cer"], 4) for p in profiles}, flush=True)
    report = {"split": args.split, "repeats": args.repeats, "profiles": records,
              "unique_images": len(fixtures),
              "unique_reference_characters": sum(character_errors("\n".join(expected), "")["characters"]
                                                  for _, _, _, expected in fixtures),
              "versions": {p: version(p) for p in ("paddlepaddle", "paddleocr", "paddlex")},
              "summary": {profile: summarize(items) for profile, items in records.items()},
              "metric": "NFC Unicode code-point Levenshtein CER; spaces, punctuation, digits and newlines retained. Aligned CER uses known fixture row geometry only.",
              "limitations": "Synthetic development/held-out split, not real-world accuracy. Initialization excluded from inference times."}
    path = output / f"{args.split}-{'-'.join(args.profiles)}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
