"""Close-range obstacle scenarios through the PRODUCTION live path (quality check + observe), 2026-11-23.

Why: the iPhone test missed walls, closed doors and objects right in front of the camera. The earlier
scenario tool (evaluate_hazards.py) stopped the approach at 0.9 m and skipped the frame-quality check,
so it never exercised the last metre, where a wall or door fills the view and loses texture.

Each frame: browser-like JPEG (q0.8) -> CalibratedFrameSelector.quality (exactly as ingest) ->
IntegrationService.observe (real YOLO26n, YOLO26n-pose, camera motion, YOLOE door/wall namer and floor
check) with the declared camera direction. Sequences are rendered from real photos (public COCO,
ignored data/audit) and two drawn scenes (a plain painted wall and a closed door, no people), with
handheld jitter. An approach is rendered as a zoom about the view centre (walking toward a frontal
surface), from 3.0 m to 0.25 m at 0.75 m/s; true time to contact = distance / speed.
Synthetic sequences of real photos: evidence about the logic, NOT a physical-world validation.

Outcome per approach: 'timely' (first warning with >= 1.0 s to contact), 'late' (< 1.0 s), 'missed'.
Non-hazard sequences (hold far, pan, bag on a table, unknown direction where only "very close" is allowed)
count false or unsupported warnings. Output: ignored data/audit/close-hazards-<label>.json.
Run: python -m tools.integration.evaluate_close_hazards --label before
"""
import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace
import time

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from backend.integration import awareness  # noqa: E402
from backend.integration.selection import CalibratedFrameSelector  # noqa: E402
from backend.integration.service import SessionWorker  # noqa: E402
from tools.integration.evaluate_hazards import H, W, HZ, COCO, Models, canvas  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SPEED, START, STOP = 0.75, 3.0, 0.25


def plain_wall(seed=0):
    """A painted wall with fine paint texture, a skirting board, the floor and a light switch (no people)."""
    rng = np.random.default_rng(seed)
    image = np.full((H, W, 3), (196, 206, 214), np.float32)
    image += rng.normal(0, 3.0, (H, W, 1))                                         # paint grain
    image += np.linspace(-10, 10, W)[None, :, None]                                # soft light gradient
    image[int(0.80 * H):] = (120, 140, 160)                                        # floor
    image[int(0.80 * H):int(0.80 * H) + 14] = (235, 235, 235)                      # skirting board
    cv2.rectangle(image, (int(0.62 * W), int(0.42 * H)), (int(0.62 * W) + 34, int(0.42 * H) + 54), (240, 240, 240), -1)
    return np.clip(image, 0, 255).astype(np.uint8)


def closed_door():
    image = plain_wall(1)
    x1, x2, y1 = int(0.38 * W), int(0.62 * W), int(0.08 * H)
    cv2.rectangle(image, (x1, y1), (x2, int(0.80 * H)), (40, 70, 110), -1)          # wooden door
    cv2.rectangle(image, (x1 - 10, y1 - 10), (x2 + 10, int(0.80 * H)), (230, 230, 230), 8)   # frame
    for y in (0.22, 0.50):
        cv2.rectangle(image, (x1 + 30, int(y * H)), (x2 - 30, int((y + 0.20) * H)), (30, 55, 90), 3)   # panels
    cv2.circle(image, (x2 - 30, int(0.47 * H)), 9, (40, 190, 230), -1)              # handle
    return image


def jittered(base, factor, rng, centre=(0.5, 0.5)):
    """Zoom about the centre (approach) plus handheld sway: shift ~1.5% and rotation ~1.5 degrees."""
    angle = rng.normal(0, 1.5)
    matrix = cv2.getRotationMatrix2D((centre[0] * W, centre[1] * H), angle, factor)
    matrix[:, 2] += (rng.normal(0, 0.015 * W), rng.normal(0, 0.015 * H))
    return cv2.warpAffine(base, matrix, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def approach(base, step, seed=0):
    rng, frames, distance = np.random.default_rng(seed), [], START
    while distance >= STOP:
        frames.append((jittered(base, START / distance, rng), round(distance / SPEED, 2)))
        distance -= SPEED * step
    return frames


def hold(base, n=10, seed=0):
    rng = np.random.default_rng(seed)
    return [(jittered(base, 1.0, rng), None) for _ in range(n)]


def pan(base, n=10):
    """Turning toward the scene (horizontal sweep), no approach."""
    return [(np.roll(base, -int(i * W * 0.04), axis=1), None) for i in range(n)]


def shake(base, n=10, seed=3):
    """Handheld shake while standing (no approach): ~3% shifts and ~3 degree rotations."""
    rng, out = np.random.default_rng(seed), []
    for _ in range(n):
        matrix = cv2.getRotationMatrix2D((W / 2, H / 2), rng.normal(0, 3), 1.0)
        matrix[:, 2] += (rng.normal(0, 0.03 * W), rng.normal(0, 0.03 * H))
        out.append((cv2.warpAffine(base, matrix, (W, H), borderMode=cv2.BORDER_REFLECT), None))
    return out


def reading(base, step=0.4):
    """Bringing a held labelled bottle from 0.8 m to 0.2 m to read it (the user is not walking)."""
    rng, frames, distance = np.random.default_rng(5), [], 0.8
    while distance >= 0.2:
        frames.append((jittered(base, 0.8 / distance, rng), None))
        distance -= 0.25 * step
    return frames


def bottle_scene():
    from tools.integration.evaluate_arabic_consistency import synthetic
    return synthetic("bottle")[0]


def browser_jpeg(bgr):
    return cv2.imdecode(cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])[1], cv2.IMREAD_COLOR)


def run(models, frames, forward, step):
    """The production per-frame decision (service.ingest's quality check + service.observe)."""
    service = SimpleNamespace(awareness={}, motion={}, expansion={}, alerts={}, detector=True,
                              _remember_alerts=lambda sid, result, at: None)
    selector, row = CalibratedFrameSelector(), {"language": "en"}
    out, unusable, ms = [], 0, []
    for i, (frame, ttc) in enumerate(frames):
        bgr = browser_jpeg(frame)
        t = 1000.0 + i * step
        started = time.perf_counter()
        quality = selector.quality(bgr, t)
        detections = models.detect(bgr) if quality["usable"] else []
        poses = models.privacy.poses(bgr) if quality["usable"] else None
        result, _ = SessionWorker.observe(service, "s", row, bgr, t, quality, "forward" if forward else "unknown",
                                               detections=detections, poses=poses, detector_ms=0)
        ms.append((time.perf_counter() - started) * 1000)
        unusable += not quality["usable"]
        for alert in result["alerts"]:
            out.append({"frame": i, "text": alert["text"], "kind": alert.get("kind"), "label": alert.get("label"), "true_ttc": ttc, "reason": alert.get("reason"),
                        "quality": quality.get("issue")})
    return out, unusable, round(float(np.median(ms)), 1)


SCENES = {
    "plain_wall": ("wall", plain_wall), "drawn_closed_door": ("door_closed", closed_door),
    "door/000000466339.jpg": ("door_closed", None), "door/000000210502.jpg": ("door_closed", None),
    "door/000000266206.jpg": ("door_open", None), "door/000000213816.jpg": ("door_open", None),
    "door/000000456292.jpg": ("wall", None), "wall/000000106563.jpg": ("wall", None),
    "bag_floor/000000023023.jpg": ("bag_floor", None), "bag_floor/000000370478.jpg": ("bag_floor", None),
    "bag_table/000000308394.jpg": ("bag_table", None), "bag_table/000000375278.jpg": ("bag_table", None),
    "coco:139": ("chair", None), "coco:4495": ("room_far", None), "coco:802": ("room_far", None),
    "drawn_bottle_label": ("reading", bottle_scene),
}


def scene_image(name, maker):
    if maker is not None:
        return maker()
    path = COCO / f"{int(name[5:]):012d}.jpg" if name.startswith("coco:") else HZ / name
    return canvas(cv2.imread(str(path)))


def main(label):
    models = Models()
    rows = []
    for name, (kind, maker) in SCENES.items():
        base = scene_image(name, maker)
        plans = []
        for fps, step in (("2.5", 0.4), ("1.25", 0.8)):
            if kind not in ("room_far", "bag_table", "reading"):
                plans += [("approach", fps, step, True), ("approach", fps, step, False)]
        plans += [("hold", "2.5", 0.4, True)]
        if kind in ("wall", "room_far"):
            plans += [("pan", "2.5", 0.4, True), ("shake", "2.5", 0.4, True)]
        if kind == "reading":
            plans += [("reading", "2.5", 0.4, True), ("reading", "2.5", 0.4, False)]
        if kind == "bag_table":
            plans += [("approach", "2.5", 0.4, True)]
        for sequence, fps, step, forward in plans:
            frames = {"approach": lambda: approach(base, step), "hold": lambda: hold(base), "pan": lambda: pan(base),
                      "shake": lambda: shake(base), "reading": lambda: reading(base)}[sequence]()
            alerts, unusable, ms = run(models, frames, forward, step)
            first = alerts[0] if alerts else None
            hazard = sequence == "approach" and kind not in ("bag_table",)
            if hazard:
                outcome = "missed" if first is None else "timely" if (first["true_ttc"] or 0) >= 1.0 else "late"
            else:
                outcome = "false_warning" if alerts else "quiet"
            # Without a declared direction only "very close" (no name, no direction) may be said.
            unsupported = [a for a in alerts if not forward and a["kind"] != "near_field" and a.get("label") != "close"]
            row = {"scene": name, "kind": kind, "sequence": sequence, "fps": fps, "forward": forward, "outcome": outcome,
                   "first": first, "alerts": [a["text"] for a in alerts], "unsupported_named_without_direction": len(unsupported),
                   "frames": len(frames), "unusable_frames": unusable, "median_ms": ms}
            rows.append(row)
            print(json.dumps({k: row[k] for k in ("scene", "sequence", "fps", "forward", "outcome", "alerts", "unusable_frames")},
                             ensure_ascii=False)[:300], flush=True)
    hazards = [r for r in rows if r["sequence"] == "approach" and r["kind"] != "bag_table"]
    summary = {"label": label,
               "approaches": len(hazards),
               "timely": sum(r["outcome"] == "timely" for r in hazards), "late": sum(r["outcome"] == "late" for r in hazards),
               "missed": sum(r["outcome"] == "missed" for r in hazards),
               "missed_forward": sum(r["outcome"] == "missed" for r in hazards if r["forward"]),
               "missed_unknown_direction": sum(r["outcome"] == "missed" for r in hazards if not r["forward"]),
               "non_hazard_sequences": sum(r["outcome"] in ("quiet", "false_warning") for r in rows),
               "false_warnings": sum(r["outcome"] == "false_warning" for r in rows),
               "unsupported_named_without_direction": sum(r["unsupported_named_without_direction"] for r in rows),
               "median_ms_per_frame": float(np.median([r["median_ms"] for r in rows]))}
    print(json.dumps(summary, indent=1))
    (ROOT / f"data/audit/close-hazards-{label}.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=1, ensure_ascii=False),
                                                                encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", default="run")
    main(parser.parse_args().label)
