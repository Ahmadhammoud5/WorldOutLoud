"""Generate project-owned synthetic probes plus explicit missing real-data rows."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

import cv2
import numpy as np
from PIL import Image

from .arabic_benchmark import DEVELOPMENT, HELD_OUT
from .extractor import DEFAULT_MODEL_ROOT
from .multilingual_smoke_test import FIXTURES

SCENARIOS = ("street_sign", "room_number", "printed_label", "product_packaging",
             "short_notice", "lighting", "rotation_perspective")
DIACRITICS = ["مَرْحَبًا بِالْعَالَمِ", "الغُرْفَةُ ٢٠٤"]


def missing_samples() -> list[dict]:
    return [{"id": f"real-{language}-{scenario}", "language": language,
             "scenario": scenario, "split": "independent_real_camera",
             "status": "missing_data", "image": None, "expected_text": None,
             "ground_truth_verified": False, "sha256": None, "provenance": None,
             "reason": "No approved image with independently verified ground truth and usage rights supplied."}
            for language in ("en", "fr", "ar") for scenario in SCENARIOS]


def render_native(spec: dict, input_path: Path, image_path: Path) -> dict:
    input_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    renderer = Path(__file__).with_name("render_fixture.swift")
    result = subprocess.run(["xcrun", "swift", "-module-cache-path", str(DEFAULT_MODEL_ROOT / ".swift-module-cache"),
                             str(renderer), str(input_path), str(image_path)],
                            capture_output=True, text=True, check=True, timeout=180)
    return json.loads(result.stdout)


def transform(image: Image.Image, condition: str) -> Image.Image:
    """Evaluation corruptions ONLY. Does not change runtime OCR preprocessing."""
    image = image.convert("RGB")
    if condition == "dim":
        return image.point(lambda value: round(value * .35))
    if condition == "low_contrast":
        return image.point(lambda value: round(110 + value * .20))
    if condition == "rotated_15_degrees":
        return image.rotate(15, resample=Image.Resampling.BICUBIC, expand=True, fillcolor="white")
    if condition == "perspective":
        width, height = image.size
        source = np.float32([[0, 0], [width-1, 0], [width-1, height-1], [0, height-1]])
        target = np.float32([[width*.06, height*.08], [width*.94, 0],
                             [width*.99, height*.94], [0, height*.99]])
        matrix = cv2.getPerspectiveTransform(source, target)
        return Image.fromarray(cv2.warpPerspective(np.asarray(image), matrix, image.size,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255)))
    raise ValueError("Unsupported synthetic evaluation condition.")


def build_corpus(output: str | Path, *, render=render_native) -> dict:
    output = Path(output)
    if output.exists():
        raise ValueError("Choose a new output directory; existing evaluation artifacts are preserved.")
    output.mkdir(parents=True)
    specs = [("en-standard", "en", "Arial", 90, FIXTURES["en"], "smoke", "room_sign_proxy"),
             ("fr-standard", "fr", "Arial", 90, FIXTURES["fr"], "smoke", "entrance_notice_proxy")]
    specs += [(f"ar-{split}-{name}", "ar", font, size, text, split, "arabic_layout_digits_mixed_probe")
              for split, corpus in (("development", DEVELOPMENT), ("previously_used_validation", HELD_OUT))
              for name, font, size, text in corpus]
    specs += [("ar-diacritics", "ar", "Tahoma", 90, DIACRITICS, "new_synthetic_probe", "diacritics_probe")]
    samples = []
    bases = {}
    for identifier, language, font, size, text, split, scenario in specs:
        image_path = output / f"{identifier}.png"
        spec = {"lines": text, "rtl": language == "ar", "font": font, "font_size": size}
        metadata = render(spec, output / f"{identifier}.input.json", image_path)
        with Image.open(image_path) as image:
            image.load()
            if list(image.size) != metadata["size"]:
                raise ValueError("Renderer dimensions do not match its image.")
        if len(metadata["glyph_counts"]) != len(text) or any(count <= 0 for count in metadata["glyph_counts"]):
            raise ValueError("Renderer did not produce the expected text lines.")
        sample = {"id": identifier, "language": language, "scenario": scenario, "split": split,
                  "condition": "clean", "status": "ready", "image": image_path.name,
                  "expected_text": "\n".join(text), "ground_truth_verified": True,
                  "sha256": hashlib.sha256(image_path.read_bytes()).hexdigest(), "rendering": metadata,
                  "provenance": {"kind": "synthetic", "source": "Project CoreText fixture renderer and input JSON",
                                 "rights": "Project-generated fixture; installed macOS fonts, no font files redistributed",
                                 "ground_truth_origin": "Exact logical Unicode supplied to the renderer, never inferred from OCR"}}
        samples.append(sample)
        if identifier in ("en-standard", "fr-standard", "ar-development-standard"):
            bases[language] = sample
    for language, base in bases.items():
        for condition in ("dim", "low_contrast", "rotated_15_degrees", "perspective"):
            identifier = f"{language}-{condition}"
            with Image.open(output / base["image"]) as image:
                transformed = transform(image, condition)
            image_path = output / f"{identifier}.png"
            transformed.save(image_path)
            sample = {k: v for k, v in base.items() if k != "rendering"}
            sample.update(id=identifier, split="derived_stress", condition=condition,
                          scenario="synthetic_lighting_rotation_perspective", image=image_path.name,
                          derived_from=base["id"], sha256=hashlib.sha256(image_path.read_bytes()).hexdigest())
            samples.append(sample)
    document = {"schema_version": "1.0", "description": "Project-owned synthetic OCR probes; not a real-camera benchmark",
                "limitations": ["No labeled real-camera images supplied; missing rows are not scored.",
                    "Historical Arabic development/validation content already informed tuning; not independent holdout evidence.",
                    "Derived lighting/geometry probes share source text; they are not independent real scenes.",
                    "Ground truth is exact renderer input; no detection-region annotations or visual quality acceptance guarantee.",
                    "NFC-only scoring retains diacritics, punctuation and digits; vendor text order is not repaired."],
                "samples": samples + missing_samples()}
    (output / "manifest.json").write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return document


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New ignored output directory; no existing artifacts overwritten")
    args = parser.parse_args(argv)
    try:
        document = build_corpus(args.output_dir)
        print(json.dumps({"ready_synthetic_images": sum(s["status"] == "ready" for s in document["samples"]),
                          "missing_real_images": len(missing_samples())}))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError):
        print("Cannot build fixtures. Use a new writable directory and the installed macOS Swift/CoreText renderer.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
