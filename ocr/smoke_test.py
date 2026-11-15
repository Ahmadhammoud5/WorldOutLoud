"""Opt-in real OCR smoke test; requires separately provisioned model weights.

Run from the repository root with `python -m ocr.smoke_test --help`.
This is deliberately outside automatic unittest discovery.
"""

import argparse
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import subprocess
import sys
from time import perf_counter

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import OCRExtractor

EXPECTED = ["COMPUTER LAB", "ROOM 204"]
SIZE = (1000, 360)


def validate(lines):
    """Check exact text, model scores and nondegenerate input-pixel polygons."""
    if [line["text"] for line in lines] != EXPECTED:
        raise AssertionError(f"Expected {EXPECTED!r}; received {[line['text'] for line in lines]!r}")
    validate_geometry(lines, SIZE)
    first_y = np.asarray(lines[0]["coordinates"])[:, 1]
    second_y = np.asarray(lines[1]["coordinates"])[:, 1]
    assert first_y.max() < second_y.min(), "Expected distinct top and bottom text regions"


def validate_geometry(lines, size):
    """Validate scores/polygons independently from recognition correctness."""
    for line in lines:
        score = line["confidence"]
        assert math.isfinite(score) and 0 <= score <= 1, "Invalid recognition score"
        points = np.asarray(line["coordinates"], dtype=float)
        assert points.shape == (4, 2) and np.isfinite(points).all(), "Invalid polygon"
        assert ((points >= 0) & (points <= np.array(size))).all(), "Polygon outside image"
        x, y = points[:, 0], points[:, 1]
        area = abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))) / 2
        assert area > 0, "Degenerate polygon"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detection-model-dir", default="models/ocr/PP-OCRv5_mobile_det_infer")
    parser.add_argument("--recognition-model-dir", default="models/ocr/en_PP-OCRv5_mobile_rec_infer")
    parser.add_argument("--output-dir", default="models/ocr/smoke")
    parser.add_argument("--font", default="/System/Library/Fonts/Supplemental/Arial Bold.ttf")
    args = parser.parse_args(argv)

    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    image_path = output / "computer_lab.png"
    font = ImageFont.truetype(args.font, 80)
    image = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(image)
    for text, y in zip(EXPECTED, (45, 195)):
        draw.text((65, y), text, font=font, fill="black")
    image.save(image_path)

    extractor = OCRExtractor(detection_model_dir=args.detection_model_dir,
                             recognition_model_dir=args.recognition_model_dir,
                             language="en")
    start = perf_counter()
    lines = [line.to_dict() for line in extractor.extract_text(image_path)]
    cold_seconds = perf_counter() - start
    validate(lines)
    # Reuse the actual initialized model with a second input representation.
    pipeline = extractor._pipeline
    start = perf_counter()
    array_lines = [line.to_dict() for line in extractor.extract_text(np.asarray(image)[:, :, ::-1])]
    warm_seconds = perf_counter() - start
    assert extractor._pipeline is pipeline, "Pipeline was not reused"
    validate(array_lines)
    assert json.loads(json.dumps(lines, allow_nan=False)) == lines, "JSON round-trip failed"

    command = [sys.executable, "-m", "ocr", str(image_path), "--language", "en",
               "--detection-model-dir", args.detection_model_dir,
               "--recognition-model-dir", args.recognition_model_dir]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180, env=os.environ.copy())
    (output / "cli.stderr.txt").write_text(completed.stderr)
    (output / "cli.stdout.json").write_text(completed.stdout)
    assert completed.returncode == 0, f"CLI exit {completed.returncode}; see {output / 'cli.stderr.txt'}"
    cli_result = json.loads(completed.stdout)
    validate(cli_result["lines"])
    assert cli_result["text"] == "\n".join(EXPECTED)
    assert cli_result["language"] == "en"

    report = {
        "status": "PASS", "python": platform.python_version(), "architecture": platform.machine(),
        "versions": {package: version(package) for package in ("paddlepaddle", "paddleocr", "paddlex")},
        "image": str(image_path), "image_size": list(SIZE), "font": args.font,
        "image_sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(),
        "detection_model_dir": args.detection_model_dir,
        "recognition_model_dir": args.recognition_model_dir,
        "path_lines": lines, "array_lines": array_lines,
        "cold_seconds": cold_seconds, "warm_seconds": warm_seconds,
        "model_reused": True, "json_round_trip": True,
        "cli_command": command, "cli_exit": completed.returncode, "cli_result": cli_result,
        "limitation": "One generated English image; not a real-world accuracy or performance benchmark.",
    }
    (output / "results.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
