"""Object check on the actual mask-audit video frames (zoom and pan included), live redaction path.

For every 5th frame of every face segment of data/audit/video/mask-audit.json: YOLO26n objects at the
awareness threshold (0.25), YuNet + pose, then privacy redaction with the object check on and off.
A face counts as protected when >= 70% of its ground-truth box is masked. In memory only.
"""
import json
import os

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import numpy as np  # noqa: E402

from backend.integration import privacy  # noqa: E402
from tools.integration.evaluate_preview_masks import Truth  # noqa: E402


def main():
    from pathlib import Path
    from ultralytics import YOLO
    root = Path(__file__).resolve().parents[2]
    detector, redactor, truth = YOLO(str(root / "yolo26n.pt")), privacy.FaceRedactor(), Truth()
    counts = {"on": [0, 0, 0, 0], "off": [0, 0, 0, 0]}   # >=32 protected, >=32 total, <32 protected, <32 total
    differences = []
    for item in truth.timeline:
        if item["category"] in ("negative", "face_like"):
            continue
        for index in range(item["start"], item["start"] + item["frames"], 5):
            image = np.ascontiguousarray(truth.original(item, index))
            result = detector.predict(image, conf=0.25, device="cpu", verbose=False)[0]
            persons = [(tuple(b.xyxy[0].tolist()), float(b.conf.item())) for b in result.boxes if int(b.cls.item()) == 0]
            objects = [(tuple(b.xyxy[0].tolist()), result.names[int(b.cls.item())], float(b.conf.item()))
                       for b in result.boxes if int(b.cls.item()) != 0]
            found, poses = redactor.scored_faces(image), redactor.poses(image)
            saved = privacy.OBJECT_VETO_CONFIDENCE
            masks = {}
            try:
                for mode in ("off", "on"):
                    privacy.OBJECT_VETO_CONFIDENCE = None if mode == "off" else saved
                    result_mode = redactor.redact(image, persons, faces=found, poses=poses, objects=objects)
                    mask = np.zeros(image.shape[:2], bool)
                    for x1, y1, x2, y2, *_ in result_mode.regions:
                        mask[y1:y2, x1:x2] = True
                    masks[mode] = mask
            finally:
                privacy.OBJECT_VETO_CONFIDENCE = saved
            for face in truth.faces(item, index):
                x1, y1, x2, y2 = [int(round(v)) for v in face["box"]]
                x1, y1 = max(0, x1), max(0, y1)
                big = face["height"] >= 32
                for mode in ("off", "on"):
                    region = masks[mode][y1:y2, x1:x2]
                    covered = region.size > 0 and region.mean() >= 0.7
                    counts[mode][0 if big else 2] += covered
                    counts[mode][1 if big else 3] += 1
                if masks["on"][y1:y2, x1:x2].mean() < masks["off"][y1:y2, x1:x2].mean():
                    differences.append({"frame": index, "category": item["category"], "objects": sorted({o[1] for o in objects})})
    print(json.dumps({mode: {"faces_ge_32px": f"{c[0]}/{c[1]}", "faces_lt_32px": f"{c[2]}/{c[3]}"} for mode, c in counts.items()}, indent=1))
    print(json.dumps({"frames_where_the_check_reduced_a_face_mask": differences[:20], "count": len(differences)}, indent=1))


if __name__ == "__main__":
    main()
