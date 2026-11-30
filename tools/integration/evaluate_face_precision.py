"""Face-mask precision vs recall: WIDER FACE (real faces) and hard negatives (no people).

Hard negatives: openly licensed Commons photos of clocks, plates, wheels, balls, manholes,
sockets, lamps, fans, door knobs and pizza (ignored data/audit/negatives; images showing
people were excluded by inspection). Face-like artworks (carnival masks, pareidolia,
a drawn smiley) are reported separately: masking them is acceptable but not required.

Raw model outputs are computed once per image (YuNet scores at 0.3, pose people,
detector people) and every masking rule is applied to the same outputs.
Results: data/audit/face-precision.json (ignored).
"""
import argparse
import json
import os
from pathlib import Path
import random

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from backend.integration import privacy  # noqa: E402
from tools.integration.evaluate_privacy import WIDER, annotations  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = {"ball_09", "bicycle_wheel_03", "bicycle_wheel_04", "bicycle_wheel_05", "button_01", "button_05",
            "clock_00", "doorknob_07", "mirror_00", "mirror_02", "mirror_04"}
FACE_LIKE = ("mask_", "pareidolia_", "smiley_")


def raw_outputs(redactor, detector, image):
    height, width = image.shape[:2]
    faces = redactor.scored_faces(image)
    poses = redactor.poses(image)
    result = detector.predict(image, conf=0.25, device="cpu", verbose=False)[0]
    persons = [(tuple(b.xyxy[0].tolist()), float(b.conf.item())) for b in result.boxes if int(b.cls.item()) == 0]
    # Every detected object (as the live pipeline has it): lets a rule ask "is this 'face' inside a clock?"
    objects = [(tuple(b.xyxy[0].tolist()), result.names[int(b.cls.item())], float(b.conf.item())) for b in result.boxes]
    return faces, poses, (persons, objects), (width, height)


def regions_for(rule, faces, poses, persons, size):
    """Masked pixel boxes under a rule (rule keys mirror privacy.py settings)."""
    width, height = size
    persons, objects = persons
    saved = (privacy.FACE_STRONG, privacy.POSE_CONFIDENCE, privacy.FACE_SMALL, privacy.OBJECT_VETO_CONFIDENCE)
    privacy.FACE_STRONG, privacy.POSE_CONFIDENCE, privacy.FACE_SMALL = rule["strong"], rule["pose_conf"], rule.get("small", 0)
    privacy.OBJECT_VETO_CONFIDENCE = rule.get("object_veto")  # None: rule off
    try:
        kept_poses = [p for p in poses if p.confidence >= rule["pose_conf"]]
        boxes = privacy.select_faces(faces, kept_poses, persons, width, height, objects=objects)
        regions = [(*b, "face") for b in boxes]
        for pose in kept_poses:
            box = privacy.head_box(pose, width, height)
            if box is None:
                if pose.box[3] - pose.box[1] < privacy.SMALL_PERSON:
                    regions.append((*privacy.head_band(pose.box, width, height), "small_person"))
                continue
            if any(privacy._overlap(f, box) >= 0.6 and privacy._inside_points(f, pose) for f in boxes):
                continue
            if rule.get("head_needs_body") and not privacy.plausible_head(pose):
                continue
            regions.append((*box, "pose_head"))
        return regions
    finally:
        privacy.FACE_STRONG, privacy.POSE_CONFIDENCE, privacy.FACE_SMALL, privacy.OBJECT_VETO_CONFIDENCE = saved


RULES = {
    "current (YuNet >= 0.3 alone, pose >= 0.2)": {"strong": 0.3, "pose_conf": 0.2},
    "YuNet >= 0.6 alone; weaker needs a person": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True},
    "same, but weaker masks < 48 px always kept": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True, "small": 48},
    "same, but weaker masks < 64 px always kept": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True, "small": 64},
    "same, but weaker masks < 96 px always kept": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True, "small": 96},
    "YuNet >= 0.5 alone; weaker < 64 px kept": {"strong": 0.5, "pose_conf": 0.2, "head_needs_body": True, "small": 64},
    # 2026-11-22: a face inside a confidently detected face-free object (clock, pizza, sink...) with no person
    # evidence nearby is that object (privacy.OBJECT_VETO_CLASSES; screens and vehicles are never vetoed).
    "previous chosen + object veto >= 0.5": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True, "small": 96, "object_veto": 0.5},
    "previous chosen + object veto >= 0.35": {"strong": 0.6, "pose_conf": 0.2, "head_needs_body": True, "small": 96, "object_veto": 0.35},
}


def attribute(cache_n):
    """Root cause of every false region on object photos under the previous chosen rule: which detector
    proposed it, its score/size band, and the detected object (if any) that contains it."""
    rule = RULES["same, but weaker masks < 96 px always kept"]
    counts = {}
    for stem, (f, p, pe, size) in cache_n:
        if stem.startswith(FACE_LIKE):
            continue
        scores = {tuple(item[0] if len(item) == 2 else item): (item[1] if len(item) == 2 else None) for item in f}
        for x1, y1, x2, y2, source in regions_for(rule, f, p, pe, size):
            box = (x1, y1, x2, y2)
            score = next((s for b, s in scores.items() if privacy._overlap(b, box) >= 0.6), None)
            inside = [label for obox, label, conf in pe[1] if conf >= 0.35 and label != "person" and privacy._contained(box, obox) >= 0.7]
            band = "" if score is None else (" >=0.9" if score >= 0.9 else " 0.6-0.9" if score >= 0.6 else " <0.6 small")
            key = f"{source}{band} | inside {inside[0] if inside else 'no detected object'}"
            counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--wider", type=int, default=1200)
    args = parser.parse_args()
    from ultralytics import YOLO
    detector = YOLO(str(ROOT / "yolo26n.pt"))
    redactor = privacy.FaceRedactor()
    redactor.yunet.setScoreThreshold(0.3)
    items = annotations(); random.Random(0).shuffle(items); items = items[:args.wider]
    negatives = sorted(p for p in (ROOT / "data/audit/negatives/images").glob("*.jpg") if p.stem not in EXCLUDED)
    cache_w = []
    for name, faces in items:
        image = cv2.imread(str(WIDER / "WIDER_val/images" / name))
        cache_w.append((faces, raw_outputs(redactor, detector, image)))
    cache_n = []
    for path in negatives:
        image = cv2.imread(str(path))
        if image is not None:
            cache_n.append((path.stem, raw_outputs(redactor, detector, image)))
    report = {"_false_regions_by_source": attribute(cache_n)}
    print("false regions on object photos, by source:", json.dumps(report["_false_regions_by_source"]), flush=True)
    for rule_name, rule in RULES.items():
        hits = {"all >=32px": [0, 0], "profile >=32px": [0, 0], "heavy occlusion >=32px": [0, 0], "16-31px": [0, 0]}
        for faces, (f, p, pe, size) in cache_w:
            mask = np.zeros((size[1], size[0]), bool)
            for x1, y1, x2, y2, _ in regions_for(rule, f, p, pe, size):
                mask[y1:y2, x1:x2] = True
            for face in faces:
                x1, y1, x2, y2 = face["box"]
                covered = mask[y1:y2, x1:x2].mean() >= 0.7 if (x2 > x1 and y2 > y1) else False
                keys = []
                if face["h"] >= 32:
                    keys.append("all >=32px")
                    if face["pose"] == 1: keys.append("profile >=32px")
                    if face["occl"] == 2: keys.append("heavy occlusion >=32px")
                elif face["h"] >= 16:
                    keys.append("16-31px")
                for key in keys:
                    hits[key][0] += covered; hits[key][1] += 1
        neg = {"objects": [0, 0, 0, 0.0], "face_like": [0, 0, 0, 0.0]}
        for stem, (f, p, pe, size) in cache_n:
            group = "face_like" if stem.startswith(FACE_LIKE) else "objects"
            regions = regions_for(rule, f, p, pe, size)
            mask = np.zeros((size[1], size[0]), bool)
            for x1, y1, x2, y2, _ in regions:
                mask[y1:y2, x1:x2] = True
            neg[group][0] += 1; neg[group][1] += bool(regions); neg[group][2] += len(regions); neg[group][3] += float(mask.mean())
        report[rule_name] = {
            "faces_protected": {k: f"{h}/{n} ({h / max(n, 1):.1%})" for k, (h, n) in hits.items()},
            "hard_negatives": {g: {"images": v[0], "images_with_false_masks": v[1], "false_regions": v[2],
                                   "mean_masked_area_pct": round(100 * v[3] / max(v[0], 1), 2)} for g, v in neg.items()}}
        print(rule_name, json.dumps(report[rule_name]), flush=True)
    (ROOT / "data/audit/face-precision.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
