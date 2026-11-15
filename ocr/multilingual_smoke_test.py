"""Opt-in real en/fr/ar evaluation with AppKit/CoreText synthetic fixtures.

Run `python -m ocr.multilingual_smoke_test`; requires macOS/Xcode and local models.
Reports failures as well as successes. Never downloads models or installs tools.
"""

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import numpy as np
from PIL import Image

from . import OCRExtractor
from .extractor import DEFAULT_MODEL_ROOT
from .smoke_test import validate_geometry

FIXTURES = {
    "en": ["COMPUTER LAB", "ROOM 204"],
    "fr": ["ÉCOLE FRANÇAISE", "Entrée côté café", "Cœur et œuvre"],
    "ar": ["مرحبا بالعالم", "الغرفة ٢٠٤", "مرحبا، بالعالم؟"],
}
ARABIC_CHALLENGE = ["مختبر الحاسوب", "الغرفة: 204", "الوقت: ١٢:٣٠"]


def codepoints(text):
    return [f"U+{ord(char):04X}" for char in text]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-root", type=Path, default=DEFAULT_MODEL_ROOT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_MODEL_ROOT / "multilingual")
    parser.add_argument("--challenge", action="store_true", help="Run the known difficult Arabic case; reports exact-match failures")
    parser.add_argument("--arabic-profile", choices=("default", "compact", "binarized"), default="default")
    args = parser.parse_args(argv)
    output = args.output_dir.resolve()
    if args.challenge:
        output = output / "challenge"
    if args.arabic_profile != "default":
        output = output / args.arabic_profile
    output.mkdir(parents=True, exist_ok=True)
    renderer = Path(__file__).with_name("render_fixture.swift")
    results = []
    fixtures = {"ar": ARABIC_CHALLENGE} if args.challenge else FIXTURES
    for language, expected in fixtures.items():
        input_path, image_path = output / f"{language}.input.json", output / f"{language}.png"
        input_path.write_text(json.dumps({"lines": expected, "rtl": language == "ar",
                                          "font": "Tahoma" if language == "ar" and not args.challenge else "Arial"}, ensure_ascii=False))
        rendered = subprocess.run(["xcrun", "swift", "-module-cache-path",
            str(args.model_root / ".swift-module-cache"), str(renderer), str(input_path), str(image_path)],
            capture_output=True, text=True, timeout=180, check=True)
        metadata = json.loads(rendered.stdout)
        profile = args.arabic_profile if language == "ar" else "default"
        extractor = OCRExtractor(language=language, model_root=args.model_root, arabic_profile=profile)
        start = perf_counter()
        lines = [line.to_dict() for line in extractor.extract_text(image_path)]
        cold = perf_counter() - start
        pipeline = extractor._pipeline
        with Image.open(image_path) as image:
            array = np.asarray(image.convert("RGB"))[:, :, ::-1]
        start = perf_counter()
        array_lines = [line.to_dict() for line in extractor.extract_text(array)]
        warm = perf_counter() - start
        assert extractor._pipeline is pipeline, "Pipeline not reused"
        validate_geometry(lines, metadata["size"])
        validate_geometry(array_lines, metadata["size"])
        assert json.loads(json.dumps(lines, ensure_ascii=False, allow_nan=False)) == lines

        # Exercise language-only CLI selection with the default model root.
        command = [sys.executable, "-m", "ocr", str(image_path), "--language", language]
        if profile != "default":
            command += ["--arabic-profile", profile]
        if args.model_root.resolve() != DEFAULT_MODEL_ROOT.resolve():
            command += ["--detection-model-dir", str(extractor._detection_dir),
                        "--recognition-model-dir", str(extractor._recognition_dir)]
        cli = subprocess.run(command, capture_output=True, text=True, timeout=180)
        (output / f"{language}.cli.stderr.txt").write_text(cli.stderr)
        (output / f"{language}.cli.stdout.json").write_text(cli.stdout)
        assert cli.returncode == 0, f"CLI failed for {language}; inspect stderr artifact"
        cli_result = json.loads(cli.stdout)
        validate_geometry(cli_result["lines"], metadata["size"])
        assert cli_result["language"] == language
        assert cli_result["text"] == "\n".join(line["text"] for line in cli_result["lines"])
        actual = [line["text"] for line in lines]
        array_actual = [line["text"] for line in array_lines]
        cli_actual = [line["text"] for line in cli_result["lines"]]
        exact = actual == expected and array_actual == expected and cli_actual == expected
        record = {
            "language": language, "arabic_profile": profile, "exact_match": exact, "expected": expected,
            "actual": actual, "lines": lines, "array_lines": array_lines,
            "expected_codepoints": [codepoints(text) for text in expected],
            "actual_codepoints": [codepoints(text) for text in actual],
            "geometry_valid": True, "json_round_trip": True, "pipeline_reused": True,
            "cli_exit": cli.returncode, "cli_result": cli_result, "cli_command": command,
            "cold_seconds": cold, "warm_seconds": warm, "rendering": metadata,
        }
        results.append(record)
        print(json.dumps({"language": language, "expected": expected, "actual": actual,
                          "exact_match": exact}, ensure_ascii=False))

    report = {"status": "PASS" if all(item["exact_match"] for item in results) else "FAIL",
              "python": platform.python_version(), "architecture": platform.machine(),
              "versions": {p: version(p) for p in ("paddlepaddle", "paddleocr", "paddlex", "python-bidi")},
              "results": results,
              "limitation": "Synthetic rendered text only; not real-world accuracy or performance evidence."}
    (output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
