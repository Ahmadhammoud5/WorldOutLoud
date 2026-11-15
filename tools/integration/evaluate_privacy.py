"""Face-redaction coverage on WIDER FACE val (established public benchmark, CC BY-NC-ND 4.0).

Not committed: images and results stay under ignored data/audit/. The script
measures how much of each annotated face box the production masks cover, per
component (YuNet only, + pose heads, + small-person head bands), by face size,
pose, occlusion, illumination and blur, plus over-masking and CPU time.

A face counts as *protected* when >= 70% of its annotated box is masked.
WIDER boxes are tight around the visible face, so 70% covers the eyes, nose
and mouth in practice; this is a coverage proxy, not an identifiability study.

Run (launcher paths):  python -m tools.integration.evaluate_privacy [--limit N]
"""
import argparse
from collections import defaultdict
import json
import os
from pathlib import Path
import random
import time

import cv2
import numpy as np

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

from backend.integration import privacy  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
WIDER = ROOT / "data/audit/wider"
PROTECTED = 0.7


def annotations():
    lines = (WIDER / "wider_face_split/wider_face_val_bbx_gt.txt").read_text().split("\n")
    index, items = 0, []
    while index < len(lines) and lines[index].strip():
        name, count = lines[index].strip(), int(lines[index + 1])
        rows = lines[index + 2:index + 2 + max(count, 1)]
        faces = []
        for row in rows[:count]:
            x, y, w, h, blur, _expr, illum, invalid, occl, pose = map(int, row.split()[:10])
            if not invalid and w > 0 and h > 0:
                faces.append({"box": (x, y, x + w, y + h), "h": h, "blur": blur, "illum": illum,
                              "occl": occl, "pose": pose})
        items.append((name, faces))
        index += 2 + max(count, 1)
    return items


def size_bucket(h):
    return "tiny <16px" if h < 16 else "small 16-31px" if h < 32 else "medium 32-63px" if h < 64 else "large >=64px"


def coverage(mask, box):
    x1, y1, x2, y2 = box
    area = mask[y1:y2, x1:x2]
    return float(area.mean()) if area.size else 0.0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--output", default=str(ROOT / "data/audit/privacy-wider-results.json"))
    args = parser.parse_args()
    from ultralytics import YOLO
    detector = YOLO(str(ROOT / "yolo26n.pt"))
    redactor = privacy.FaceRedactor()
    # Collect all YuNet faces down to 0.3 so thresholds can be compared on one run.
    redactor.yunet.setScoreThreshold(0.3)
    items = annotations()
    if args.limit:
        random.Random(0).shuffle(items)
        items = items[:args.limit]
    variants = {"yunet@0.5": ("face",), "yunet@0.3": ("face",), "yunet@0.7": ("face",),
                "pose heads only": ("pose_head",),
                "yunet@0.5+pose": ("face", "pose_head"),
                "yunet@0.5+pose+small bands": ("face", "pose_head", "small_person"),
                "yunet@0.3+pose+small bands": ("face", "pose_head", "small_person")}
    hits = {v: defaultdict(lambda: [0, 0]) for v in variants}
    overmask = {v: [0, 0] for v in variants}
    timings = defaultdict(list)
    for count, (name, faces) in enumerate(items):
        image = cv2.imread(str(WIDER / "WIDER_val/images" / name))
        if image is None:
            continue
        height, width = image.shape[:2]
        started = time.perf_counter()
        result = detector.predict(image, conf=0.25, device="cpu", verbose=False)[0]
        timings["detector_ms"].append((time.perf_counter() - started) * 1000)
        persons = [(tuple(b.xyxy[0].tolist()), float(b.conf.item())) for b in result.boxes if int(b.cls.item()) == 0]
        # YuNet with scores (production keeps >= 0.5).
        started = time.perf_counter()
        scale = min(1.0, privacy.YUNET_MAX_SIDE / max(width, height))
        small = image if scale == 1 else cv2.resize(image, (round(width * scale), round(height * scale)))
        redactor.yunet.setInputSize((small.shape[1], small.shape[0]))
        _, found = redactor.yunet.detect(small)
        timings["yunet_ms"].append((time.perf_counter() - started) * 1000)
        scored = []
        for row in (found if found is not None else []):
            x, y, w, h = (float(v) / scale for v in row[:4])
            m = privacy.FACE_MARGIN
            scored.append((privacy.clip_box((x - w * m, y - h * m * 1.2, x + w * (1 + m), y + h * (1 + m)), width, height),
                           float(row[-1])))
        redactor.yunet.setScoreThreshold(privacy.FACE_SCORE)
        started = time.perf_counter()
        production = redactor.redact(image, persons)
        timings["redact_total_ms"].append((time.perf_counter() - started) * 1000)
        timings["pose_ran"].append(production.pose_ran)
        redactor.yunet.setScoreThreshold(0.3)
        gt_mask = np.zeros((height, width), bool)
        for face in faces:
            x1, y1, x2, y2 = face["box"]
            gt_mask[y1:y2, x1:x2] = True
        for variant, sources in variants.items():
            mask = np.zeros((height, width), bool)
            if variant.startswith("yunet@"):
                threshold = float(variant.split("@")[1].split("+")[0])
                for (x1, y1, x2, y2), score in scored:
                    if score >= threshold:
                        mask[y1:y2, x1:x2] = True
            for x1, y1, x2, y2, source in production.regions:
                if source in sources and source != "face":
                    mask[y1:y2, x1:x2] = True
            for face in faces:
                protected = coverage(mask, face["box"]) >= PROTECTED
                keys = ["all", size_bucket(face["h"])]
                if face["h"] >= 32:
                    keys.append("identifiable-size (>=32px)")
                    keys += [k for k, flag in (("profile/atypical pose >=32px", face["pose"] == 1),
                                               ("heavy occlusion >=32px", face["occl"] == 2),
                                               ("partial occlusion >=32px", face["occl"] == 1),
                                               ("extreme illumination >=32px", face["illum"] == 1),
                                               ("heavy blur >=32px", face["blur"] == 2)) if flag]
                for key in keys:
                    hits[variant][key][0] += protected
                    hits[variant][key][1] += 1
            overmask[variant][0] += int((mask & ~gt_mask).sum())
            overmask[variant][1] += height * width
        if count % 200 == 0:
            print(count, "images", flush=True)
    report = {"material": "WIDER FACE val (public benchmark); protected = >=70% of annotated face box masked",
              "images": len(items), "variants": {}}
    for variant in variants:
        report["variants"][variant] = {key: {"protected": f"{h}/{n}", "rate": round(h / n, 3)}
                                       for key, (h, n) in sorted(hits[variant].items())}
        report["variants"][variant]["masked_non_face_pixels_pct"] = round(100 * overmask[variant][0] / overmask[variant][1], 2)
    report["timing_ms_median"] = {k: round(float(np.median(v)), 1) for k, v in timings.items() if k != "pose_ran"}
    report["timing_ms_p95"] = {k: round(float(np.percentile(v, 95)), 1) for k, v in timings.items() if k != "pose_ran"}
    report["pose_ran_fraction"] = round(float(np.mean(timings["pose_ran"])), 3)
    Path(args.output).write_text(json.dumps(report, indent=1), encoding="utf-8")
    for variant, rows in report["variants"].items():
        print(variant, {k: v["rate"] for k, v in rows.items() if isinstance(v, dict)}, rows["masked_non_face_pixels_pct"])
    print(report["timing_ms_median"], report["timing_ms_p95"], report["pose_ran_fraction"])


if __name__ == "__main__":
    main()
