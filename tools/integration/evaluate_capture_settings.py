"""Which camera upload size/quality is enough? Payload vs detection agreement vs sign OCR.

Material: openly licensed Commons door/corridor photos made into 1920x1080 frames, with
rendered door signs (GDI+) at a realistic 1-2 m size (the memory evaluation's composition).
Reference = 1920x1080 at JPEG quality 95. For each width x quality: mean JPEG size, YOLO26n
object agreement with the reference (F1, same class, IoU >= 0.5) and exact OCR of the sign
through the real PaddleOCR bridge. Results: data/audit/capture-settings.json (ignored).
"""
import json
import os
from pathlib import Path
import statistics

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402

from backend.integration.events import fold, sign_text  # noqa: E402
from backend.integration.ocr_bridge import ProcessOCRExtractor  # noqa: E402
from tools.integration.evaluate_arabic_ocr import render  # noqa: E402
from tools.integration.evaluate_memory import CORRIDORS, DOORS, photo, with_sign  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SIGNS = ["ROOM 204 COMPUTER LAB", "ROOM 206 PHYSICS LAB", "EXIT", "LIBRARY", "ROOM 118 OFFICE", "STAFF ONLY"]


def iou(a, b):
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - ix * iy
    return ix * iy / union if union else 0


def detections(model, image):
    result = model.predict(image, conf=0.35, device="cpu", verbose=False)[0]
    h, w = image.shape[:2]
    return [(result.names[int(b.cls)], [v / s for v, s in zip(b.xyxy[0].tolist(), (w, h, w, h))]) for b in result.boxes]


def f1(reference, found):
    used, hits = set(), 0
    for label, box in found:
        match = next((i for i, (l, b) in enumerate(reference) if i not in used and l == label and iou(b, box) >= 0.5), None)
        if match is not None:
            used.add(match); hits += 1
    if not reference and not found:
        return 1.0
    return 2 * hits / (len(reference) + len(found))


def main():
    from ultralytics import YOLO
    model = YOLO(str(ROOT / "yolo26n.pt"))
    signs = render(SIGNS)
    from tools.integration.evaluate_awareness import COCO, frame_of
    scenes = [cv2.resize(frame_of(cv2.imread(str(path))), (1920, 1080), interpolation=cv2.INTER_CUBIC) for path in COCO]
    near = [cv2.resize(with_sign(photo(DOORS[i]), signs[i], seed=i), (1920, 1080), interpolation=cv2.INTER_CUBIC)
            for i in range(len(SIGNS))]
    far = [cv2.resize(with_sign(photo(DOORS[i]), signs[i], width=0.12, seed=i), (1920, 1080), interpolation=cv2.INTER_CUBIC)
           for i in range(len(SIGNS))]
    reference = [detections(model, cv2.imdecode(cv2.imencode(".jpg", s, [cv2.IMWRITE_JPEG_QUALITY, 95])[1], 1)) for s in scenes]
    ocr = ProcessOCRExtractor(str(ROOT / ".venv-ocr/Scripts/python.exe"), "en")
    ocr.initialize()
    report = {}
    try:
        for width in (1920, 1280, 960, 640):
            for quality in (95, 85, 75, 60):
                if width == 1920 and quality != 95 and quality != 85:
                    pass
                size, agree, reads, far_reads = [], [], 0, 0
                for scene, ref in zip(scenes, reference):
                    small = cv2.resize(scene, (width, round(1080 * width / 1920)), interpolation=cv2.INTER_AREA)
                    data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
                    size.append(len(data)); agree.append(f1(ref, detections(model, cv2.imdecode(data, 1))))
                for group, frames in (("near", near), ("far", far)):
                    for text, door in zip(SIGNS, frames):
                        small = cv2.resize(door, (width, round(1080 * width / 1920)), interpolation=cv2.INTER_AREA)
                        data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
                        lines = ocr.extract_text(cv2.imdecode(data, 1))
                        got = " ".join(l.text for l in lines if l.confidence >= 0.7)
                        hit = fold(text).replace(" ", "") in fold(got).replace(" ", "")
                        if group == "near":
                            reads += hit
                        else:
                            far_reads += hit
                key = f"{width}px_q{quality}"
                report[key] = {"mean_kib": round(statistics.mean(size) / 1024, 1),
                               "detection_f1_vs_1920_q95": round(statistics.mean(agree), 3),
                               "signs_read_exactly_near_26pct": f"{reads}/{len(SIGNS)}",
                               "signs_read_exactly_far_12pct": f"{far_reads}/{len(SIGNS)}"}
                print(key, report[key], flush=True)
    finally:
        ocr.close()
    (ROOT / "data/audit/capture-settings.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
