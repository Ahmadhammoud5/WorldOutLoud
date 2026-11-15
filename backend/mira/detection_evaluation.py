"""CPU fixed-operating-point evaluation; no database or model imports at startup."""

import argparse
from dataclasses import asdict
import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import math
from pathlib import Path
import platform
import statistics
import time

import cv2

from .detectors import Detector


def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Labels must be nonempty strings")
    return value.strip().casefold()


def box(value):
    if (not isinstance(value, (list, tuple)) or len(value) != 4
            or any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) for v in value)):
        raise ValueError("Boxes must contain four finite numbers")
    x1, y1, x2, y2 = value
    if x2 <= x1 or y2 <= y1:
        raise ValueError("Boxes must have positive width and height")
    return value


def iou(a, b):
    a, b = box(a), box(b)
    intersection = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(
        0, min(a[3], b[3]) - max(a[1], b[1]))
    area = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    return intersection / (area(a) + area(b) - intersection)


def metrics(tp, fp, fn, matched_ious):
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 0.0,
            "mean_iou": statistics.mean(matched_ious) if matched_ious else None}


def match_detections(predictions, objects, confidence=0.5):
    """Greedy confidence order; best unmatched same-class GT at IoU >= .50."""
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("Confidence must be between zero and one")
    for obj in objects:
        label(obj["label"])
        box(obj["box"])
    for prediction in predictions:
        label(prediction.label)
        box(prediction.box)
        if not math.isfinite(prediction.confidence) or not 0 <= prediction.confidence <= 1:
            raise ValueError("Invalid prediction confidence")
    ordered = sorted((i for i, p in enumerate(predictions) if p.confidence >= confidence),
                     key=lambda i: -predictions[i].confidence)
    available = set(range(len(objects)))
    matches = []
    for index in ordered:
        prediction = predictions[index]
        candidates = [(iou(prediction.box, objects[j]["box"]), j)
                      for j in sorted(available)
                      if label(prediction.label) == label(objects[j]["label"])]
        if candidates:
            overlap, target = max(candidates, key=lambda pair: pair[0])
            if overlap >= 0.50:
                available.remove(target)
                matches.append({"prediction_index": index, "ground_truth_index": target,
                                "iou": overlap})
    return {**metrics(len(matches), len(ordered) - len(matches), len(available),
                      [m["iou"] for m in matches]), "matches": matches}


def load_dataset(annotation_file, image_dir):
    """Validate all annotations/images before constructing either model."""
    raw = Path(annotation_file).read_bytes()
    document = json.loads(raw)
    if document.get("version") != 1 or not document.get("images"):
        raise ValueError("Expected version 1 and a nonempty images list")
    root = Path(image_dir).resolve()
    seen, samples = set(), []
    for entry in document["images"]:
        filename = entry["file"]
        path = (root / filename).resolve()
        if not path.is_relative_to(root) or path in seen:
            raise ValueError("Image paths must be unique and inside image_dir")
        seen.add(path)
        encoded = path.read_bytes()
        import numpy as np
        image = cv2.imdecode(np.frombuffer(encoded, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError(f"Cannot decode {filename}")
        height, width = image.shape[:2]
        if entry["width"] != width or entry["height"] != height:
            raise ValueError(f"Annotation dimensions disagree with decoded image: {filename}")
        if not isinstance(entry["objects"], list):
            raise ValueError("objects must be a list, including [] for negative images")
        for obj in entry["objects"]:
            label(obj["label"])
            x1, y1, x2, y2 = box(obj["box"])
            if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                raise ValueError(f"Ground-truth box outside image: {filename}")
        samples.append((entry, image, hashlib.sha256(encoded).hexdigest()))
    return samples, hashlib.sha256(raw).hexdigest()


def evaluate(annotation_file, image_dir, confidence=0.5, warmup=3,
             detector_factory=Detector):
    if not math.isfinite(confidence) or not 0 <= confidence <= 1 or warmup < 1:
        raise ValueError("Require confidence in [0,1] and at least one warm-up")
    samples, annotation_hash = load_dataset(annotation_file, image_dir)
    versions = {}
    for package in ("numpy", "opencv-python", "torch", "ultralytics", "rfdetr"):
        try:
            versions[package] = version(package)
        except PackageNotFoundError:
            versions[package] = None
    report = {"schema_version": 1, "device": "cpu", "confidence": confidence,
              "iou_threshold": 0.5, "warmup_calls": warmup,
              "annotation_sha256": annotation_hash, "platform": platform.platform(),
              "python": platform.python_version(), "versions": versions,
              "preprocessing": "OpenCV BGR original dimensions; no enhancement/filtering; native model transforms",
              "models": []}
    for name in ("yolo26n", "rfdetr-nano"):
        started = time.perf_counter()
        detector = detector_factory(name, device="cpu", confidence=confidence)
        loading = time.perf_counter() - started
        started = time.perf_counter()
        for _ in range(warmup):
            detector.predict(samples[0][1].copy())
        warming = time.perf_counter() - started
        rows, overlaps = [], []
        for entry, image, digest in samples:
            prepared = image.copy()
            started = time.perf_counter()
            predictions = detector.predict(prepared)
            elapsed = time.perf_counter() - started
            score = match_detections(predictions, entry["objects"], confidence)
            overlaps.extend(m["iou"] for m in score["matches"])
            rows.append({"file": entry["file"], "image_sha256": digest,
                         "inference_seconds": elapsed, "ground_truth_count": len(entry["objects"]),
                         "predictions": [asdict(p) for p in predictions], **score})
        totals = [sum(r[key] for r in rows) for key in ("tp", "fp", "fn")]
        report["models"].append({"model": name, "loading_seconds": loading,
                                 "warmup_seconds": warming, "images": rows,
                                 "summary": {**metrics(*totals, overlaps),
                                             "image_count": len(rows),
                                             "mean_inference_seconds": statistics.mean(
                                                 r["inference_seconds"] for r in rows)}})
        del detector
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", required=True)
    parser.add_argument("--images", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--confidence", type=float, default=0.5)
    parser.add_argument("--warmup", type=int, default=3)
    args = parser.parse_args()
    report = evaluate(args.annotations, args.images, args.confidence, args.warmup)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf-8")
    for model in report["models"]:
        print(model["model"], json.dumps(model["summary"]))


if __name__ == "__main__":
    main()
