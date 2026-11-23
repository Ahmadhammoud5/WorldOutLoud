"""Hazard-warning scenarios A-E and I on real photos: committed tracker vs the risk layer (2026-11-22).

Photos: public COCO val2017 images (data/audit/coco and data/audit/hazards, ignored; ground truth below
was assigned by looking at each photo). Each scenario is a camera sequence at 2.5 frames/s run through
the real models of the live path: YOLO26n (awareness threshold), YOLO26n-pose person check, camera-motion
estimation, and (new tracker only) the YOLOE door/wall namer, which runs only when the view looms.

* hold:      the photo held still for 4 s (Scenarios A and E: is anything said, and how often?)
* approach:  walking toward the scene at 0.75 m/s from 3.0 m to 0.9 m, rendered as a zoom about the
             horizon point. True time to contact = remaining distance / speed (Scenarios B, C, D).
* pan/shake: turning the camera across the scene, or shaking it (Scenario I: no approach claims).
The zoom models moving toward a frontal surface; it does not reproduce ground-plane parallax, so the
floor-contact cue is exercised only approximately. These are synthetic sequences of real photos, not a
physical test. Results: data/audit/hazard-scenarios.json (ignored).
Run: python -m tools.integration.evaluate_hazards [--head path/to/committed/export]
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from backend.integration import awareness  # noqa: E402
from backend.integration.motion import CameraMotion  # noqa: E402
from backend.integration.privacy import FaceRedactor  # noqa: E402
from backend.mira.detectors import Detection  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
H, W, STEP, SPEED, START, STOP = 720, 1280, 0.4, 0.75, 3.0, 0.9
HZ = ROOT / "data/audit/hazards"
COCO = ROOT / "data/audit/coco"
# Ground truth by inspection. expect: what a careful assistant may say on an approach.
PHOTOS = {
    # bags on the floor in the middle of the view (approach should end in a floor-bag warning)
    "bag_floor/000000023023.jpg": {"kind": "bag_floor"}, "bag_floor/000000112626.jpg": {"kind": "bag_floor"},
    "bag_floor/000000370478.jpg": {"kind": "bag_floor"}, "bag_floor/000000440507.jpg": {"kind": "bag_floor"},
    "bag_floor/000000580410.jpg": {"kind": "bag_floor"}, "bag_floor/000000475678.jpg": {"kind": "bag_floor"},
    "bag_floor/000000179174.jpg": {"kind": "bag_floor"},
    # bags NOT on the floor: a luggage rack, a train seat
    "bag_floor/000000294855.jpg": {"kind": "bag_raised"}, "bag_table/000000308394.jpg": {"kind": "bag_raised"},
    # doors filling the forward view at the end of the approach, and open doors / openings
    "door/000000466339.jpg": {"kind": "door_closed"}, "door/000000210502.jpg": {"kind": "door_closed"},
    "door/000000266206.jpg": {"kind": "door_open"}, "door/000000213816.jpg": {"kind": "door_open"},
    "door/000000508482.jpg": {"kind": "door_open"}, "door/000000502136.jpg": {"kind": "door_open"},
    "door/000000456292.jpg": {"kind": "wall"},
}
ROOMS = sorted(COCO.glob("*.jpg"))[::2]   # 13 ordinary rooms, kitchens, offices: Scenario A


def canvas(image):
    h, w = image.shape[:2]
    scale = max(W / w, H / h)
    big = cv2.resize(image, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_CUBIC)
    y0, x0 = (big.shape[0] - H) // 2, (big.shape[1] - W) // 2
    return big[y0:y0 + H, x0:x0 + W]


def zoom(base, factor, centre=(0.5, 0.45)):
    matrix = np.float32([[factor, 0, (1 - factor) * centre[0] * W], [0, factor, (1 - factor) * centre[1] * H]])
    return cv2.warpAffine(base, matrix, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def approach(base):
    frames, distance = [], START
    while distance >= STOP:
        frames.append((zoom(base, START / distance), round(distance / SPEED, 2)))   # (frame, true time to contact)
        distance -= SPEED * STEP
    return frames


def pan(base, n=12):
    return [(np.roll(base, -int(i * W * 0.035), axis=1), None) for i in range(n)]


def shake(base, n=12, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for _ in range(n):
        dx, dy, angle = rng.normal(0, 0.03 * W), rng.normal(0, 0.03 * H), rng.normal(0, 3)
        matrix = cv2.getRotationMatrix2D((W / 2, H / 2), angle, 1.0); matrix[:, 2] += (dx, dy)
        out.append((cv2.warpAffine(base, matrix, (W, H), borderMode=cv2.BORDER_REFLECT), None))
    return out


class Models:
    def __init__(self):
        from ultralytics import YOLO
        from backend.integration.doors import DoorDetector
        self.yolo = YOLO(str(ROOT / "yolo26n.pt"))
        self.privacy = FaceRedactor()
        self.doors = DoorDetector()
        self.namer_calls = 0
        self.floor_calls = 0

    def detect(self, bgr):
        r = self.yolo.predict(bgr, conf=awareness.DETECT_CONFIDENCE, device="cpu", verbose=False)[0]
        return [Detection(r.names[int(b.cls.item())], float(b.conf.item()), b.xyxy[0].tolist()) for b in r.boxes]

    def namer(self, bgr):
        def name():
            self.namer_calls += 1
            return self.doors.surface_ahead(bgr)
        return name

    def floor_check(self, bgr):
        def check(box):
            self.floor_calls += 1
            return self.doors.floor_under(bgr, box)
        return check


def run(module, models, frames, forward, new, motion_class=CameraMotion):
    tracker, motion = module.AwarenessTracker(), motion_class()
    alerts = []
    for i, (bgr, ttc) in enumerate(frames):
        detections = models.detect(bgr)
        objects = [module.normalized_box(d.box, W, H) for d in detections if d.label in module.LABELS]
        poses = models.privacy.poses(bgr)
        measured = motion.update(bgr, i * STEP, objects)
        options = dict(language="en", forward=forward, poses=poses, motion=measured)
        if new:
            options["namer"] = models.namer(bgr)
            options["floor_check"] = models.floor_check(bgr)
        result = tracker.update(detections, W, H, i * STEP, **options)
        for alert in result["alerts"]:
            alerts.append({"frame": i, "text": alert["text"], "true_ttc": ttc, "reason": alert.get("reason"),
                           "looming_ttc": (result.get("looming") or {}).get("ttc")})
    return alerts


def load_head(path, name="awareness"):
    spec = importlib.util.spec_from_file_location(f"head_{name}", Path(path) / f"backend/integration/{name}.py")
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--head", default=None)
    args = parser.parse_args()
    models = Models()
    # The committed pipeline uses its own tracker AND its own camera-motion code (fair baseline).
    pipelines = [("new", awareness, True, CameraMotion)] + (
        [("committed", load_head(args.head), False, load_head(args.head, "motion").CameraMotion)] if args.head else [])
    report = {"rows": []}
    cases = [(name, info["kind"], canvas(cv2.imread(str(HZ / name)))) for name, info in PHOTOS.items()]
    cases += [(p.name, "room", canvas(cv2.imread(str(p)))) for p in ROOMS]
    for name, kind, base in cases:
        sequences = {"hold": [(base, None)] * 10, "approach": approach(base)}
        if kind == "room":
            sequences.update(pan=pan(base), shake=shake(base))
        for sequence, frames in sequences.items():
            for label, module, new, motion_class in pipelines:
                for forward in ((True, False) if sequence == "approach" and kind != "room" else (True,)):
                    alerts = run(module, models, frames, forward, new, motion_class)
                    row = {"photo": name, "kind": kind, "sequence": sequence, "pipeline": label, "forward": forward, "alerts": alerts}
                    report["rows"].append(row)
                    print(json.dumps(row, ensure_ascii=False)[:400], flush=True)
    report["namer_calls"] = models.namer_calls
    report["floor_calls"] = models.floor_calls
    (ROOT / "data/audit/hazard-scenarios.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
