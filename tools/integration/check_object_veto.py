"""Does the face object check (privacy.OBJECT_VETO_*) ever remove a mask from a real face?

Runs the real server redaction (YuNet + YOLO26n-pose + YOLO26n objects) on every face picture of the
preview mask-audit video (data/audit/video/mask-audit.json, public WIDER FACE images) with the check
on and off, and reports any annotated face whose coverage drops. Also counts how many hard-negative
pictures lose a false mask. In memory only; results printed (no images written).
"""
import json
import os
from pathlib import Path

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from backend.integration import privacy  # noqa: E402
from tools.integration.evaluate_privacy import WIDER  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def masked(regions, shape):
    mask = np.zeros(shape[:2], bool)
    for x1, y1, x2, y2, *_ in regions:
        mask[y1:y2, x1:x2] = True
    return mask


def main():
    from ultralytics import YOLO
    detector = YOLO(str(ROOT / "yolo26n.pt"))
    redactor = privacy.FaceRedactor()
    timeline = json.loads((ROOT / "data/audit/video/mask-audit.json").read_text())["timeline"]
    lost, faces, vetoed_negatives, negatives = [], 0, 0, 0
    for item in timeline:
        source = WIDER / "WIDER_val/images" / item["source"] if item["category"] != "negative" else \
            ROOT / "data/audit/negatives/images" / Path(item["source"]).name
        image = cv2.imread(str(source))
        if image is None:
            continue
        result = detector.predict(image, conf=0.25, device="cpu", verbose=False)[0]
        persons = [(tuple(b.xyxy[0].tolist()), float(b.conf.item())) for b in result.boxes if int(b.cls.item()) == 0]
        objects = [(tuple(b.xyxy[0].tolist()), result.names[int(b.cls.item())], float(b.conf.item()))
                   for b in result.boxes if int(b.cls.item()) != 0]
        found, poses = redactor.scored_faces(image), redactor.poses(image)
        saved = privacy.OBJECT_VETO_CONFIDENCE
        try:
            privacy.OBJECT_VETO_CONFIDENCE = None
            off = redactor.redact(image, persons, faces=found, poses=poses, objects=objects)
            privacy.OBJECT_VETO_CONFIDENCE = saved
            on = redactor.redact(image, persons, faces=found, poses=poses, objects=objects)
        finally:
            privacy.OBJECT_VETO_CONFIDENCE = saved
        if item["category"] == "negative":
            negatives += 1
            vetoed_negatives += len(on.regions) < len(off.regions)
            continue
        mask_off, mask_on = masked(off.regions, image.shape), masked(on.regions, image.shape)
        for x1, y1, x2, y2, *_ in item["faces"]:
            if y2 - y1 < 32:
                continue
            faces += 1
            before, after = mask_off[y1:y2, x1:x2].mean(), mask_on[y1:y2, x1:x2].mean()
            if after < before - 1e-6:
                lost.append({"source": item["source"], "face": [x1, y1, x2, y2], "coverage_off": round(float(before), 2),
                             "coverage_on": round(float(after), 2), "objects": [o[1] for o in objects]})
    print(json.dumps({"faces_ge_32px_checked": faces, "faces_with_less_coverage_when_on": lost,
                      "negative_pictures": negatives, "negative_pictures_with_fewer_false_masks": vetoed_negatives}, indent=1))


if __name__ == "__main__":
    main()
