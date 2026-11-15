"""Repeatable obstacle-awareness benchmark: baseline (v2, git HEAD before this change) vs v3.

SYNTHETIC SEQUENCES FROM REAL PHOTOS (data/audit/coco, ignored): each scenario is a
deterministic frame sequence at 2 frames/s with a known expected outcome. They
reproduce mechanisms (an arm/hand or object brought close to the camera, camera
shake, pans, approach) but are not a substitute for supervised physical tests.

Per scenario and pipeline: alerts spoken, false person announcements, false
"getting closer" claims, missed expected obstacles, repeated announcements and
frames to the first alert. Also raw detector comparison (YOLO26n vs RF-DETR
Nano ONNX) on the same frames: person false positives on close-up frames and
CPU latency. Optional: --video FILE --expect JSON replays a real recording.

Run (launcher paths): python -m tools.integration.evaluate_awareness
Results: data/audit/awareness-benchmark.json (ignored).
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import statistics
import subprocess
import time

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

from backend.integration.awareness import AwarenessTracker  # noqa: E402
from backend.integration.motion import CameraMotion  # noqa: E402
from backend.integration.privacy import FaceRedactor  # noqa: E402
from backend.mira.detectors import Detection  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
COCO = sorted((ROOT / "data/audit/coco").glob("*.jpg"))
W, H = 1280, 720
STEP = 0.5


def frame_of(image):
    """Center-crop/resize a photo to a 1280x720 'webcam' frame."""
    h, w = image.shape[:2]
    target = W / H
    if w / h > target:
        nw = int(h * target); x = (w - nw) // 2; image = image[:, x:x + nw]
    else:
        nh = int(w / target); y = (h - nh) // 2; image = image[y:y + nh]
    return cv2.resize(image, (W, H), interpolation=cv2.INTER_AREA)


def jpeg(frame):
    """Browser-like JPEG q80 round trip, as the live client sends."""
    return cv2.imdecode(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1], cv2.IMREAD_COLOR)


def photo(index):
    return cv2.imread(str(COCO[index]))


def grow_patch(background, patch, n, start, end, centre=(0.5, 0.6)):
    """Patch brought toward a static camera: its size grows from start to end (fraction of frame width)."""
    frames = []
    for i in range(n):
        frac = start + (end - start) * i / max(1, n - 1)
        pw = int(W * frac); ph = int(pw * patch.shape[0] / patch.shape[1])
        if ph > H * 1.1:
            ph = int(H * 1.1); pw = int(ph * patch.shape[1] / patch.shape[0])
        scaled = cv2.resize(patch, (pw, ph), interpolation=cv2.INTER_CUBIC)
        frame = background.copy()
        x = int(centre[0] * W - pw / 2); y = int(centre[1] * H - ph / 2)
        x0, y0 = max(0, x), max(0, y); x1, y1 = min(W, x + pw), min(H, y + ph)
        frame[y0:y1, x0:x1] = scaled[y0 - y:y1 - y, x0 - x:x1 - x]
        frames.append(frame)
    return frames


def zoom(image, n, end_scale, centre=(0.5, 0.55)):
    """Camera moving toward a point: the whole view (object and background) grows."""
    frames = []
    base = frame_of(image)
    for i in range(n):
        scale = 1 + (end_scale - 1) * i / max(1, n - 1)
        cw, ch = W / scale, H / scale
        x = min(max(0, centre[0] * W - cw / 2), W - cw); y = min(max(0, centre[1] * H - ch / 2), H - ch)
        crop = base[int(y):int(y + ch), int(x):int(x + cw)]
        frames.append(cv2.resize(crop, (W, H), interpolation=cv2.INTER_LINEAR))
    return frames


def shake(image, n, amplitude, seed=0):
    rng = np.random.default_rng(seed)
    base = frame_of(image)
    frames = []
    for _ in range(n):
        angle = rng.uniform(-4, 4)
        scale = rng.uniform(0.92, 1.12)   # hand bobbing toward/away
        matrix = cv2.getRotationMatrix2D((W / 2, H / 2), angle, scale)
        matrix[:, 2] += rng.uniform(-amplitude, amplitude, 2) * np.array([W, H])
        frames.append(cv2.warpAffine(base, matrix, (W, H), borderMode=cv2.BORDER_REFLECT))
    return frames


def pan(image, n, travel=0.45):
    """Horizontal pan across a wider view of the photo."""
    h, w = image.shape[:2]
    wide = cv2.resize(image, (int(H * w / h * 1.0), H)) if w / h > 1.5 else cv2.resize(image, (int(W * 1.6), H))
    frames = []
    for i in range(n):
        x = int((wide.shape[1] - W) * travel * i / max(1, n - 1))
        frames.append(wide[:, x:x + W].copy())
    return frames


def crop(index, x1, y1, x2, y2):
    return photo(index)[y1:y2, x1:x2]


def scenarios():
    room = frame_of(photo(20))
    office = frame_of(photo(3))
    return [
        # name, frames, expectation
        ("hands_and_camera_held_close", grow_patch(room, crop(11, 27, 147, 160, 240), 12, 0.35, 1.0),
         {"person": False, "closer": False}),
        ("hand_and_bottle_held_close", grow_patch(office, crop(17, 240, 253, 333, 373), 12, 0.3, 1.0),
         {"person": False, "closer": False}),
        ("forearm_close_to_lens", grow_patch(room, crop(21, 533, 293, 640, 480), 12, 0.3, 0.95, centre=(0.55, 0.65)),
         {"person": False, "closer": False}),
        ("plate_held_close", grow_patch(office, crop(8, 60, 40, 600, 440), 12, 0.3, 1.0),
         {"person": False, "closer": False}),
        ("walking_toward_person", zoom(photo(9), 12, 2.2, centre=(0.72, 0.6)),
         {"person": True, "closer": "allowed"}),
        ("static_person_in_view", [frame_of(photo(12))] * 8, {"person": True, "closer": False, "max_alerts_per_object": 1}),
        ("shaking_camera_chair_couch", shake(photo(10), 14, 0.05), {"named": ["chair", "couch"], "closer": False,
                                                                     "max_alerts_per_object": 1}),
        ("panning_living_room", pan(photo(20), 14), {"closer": False, "max_alerts_per_object": 1}),
        ("empty_kitchen", [frame_of(photo(2))] * 8, {"person": False, "closer": False}),
        ("person_from_behind_close", zoom(photo(6), 10, 1.6, centre=(0.45, 0.55)), {"person": True}),
    ]


class Yolo:
    name = "yolo26n"

    def __init__(self):
        from ultralytics import YOLO
        self.model = YOLO(str(ROOT / "yolo26n.pt"))

    def __call__(self, bgr):
        result = self.model.predict(bgr, conf=0.25, device="cpu", verbose=False)[0]
        return [Detection(result.names[int(b.cls.item())], float(b.conf.item()), b.xyxy[0].tolist()) for b in result.boxes]


class RFDetr:
    name = "rfdetr-nano-onnx"

    def __init__(self):
        import onnxruntime
        self.session = onnxruntime.InferenceSession(str(ROOT / "models/detection/rfdetr-nano/model.onnx"),
                                                    providers=["CPUExecutionProvider"])
        self.names = json.loads((ROOT / "models/detection/rfdetr-nano/config.json").read_text())["id2label"]

    def __call__(self, bgr, threshold=0.25):
        h, w = bgr.shape[:2]
        x = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB), (384, 384)).astype(np.float32) / 255
        x = ((x - np.array([0.485, 0.456, 0.406], np.float32)) / np.array([0.229, 0.224, 0.225], np.float32))
        boxes, logits = self.session.run(None, {"pixel_values": x.transpose(2, 0, 1)[None]})
        scores = 1 / (1 + np.exp(-logits[0])); best = scores.max(1); cls = scores.argmax(1)
        out = []
        for k in np.argsort(-best):
            if best[k] < threshold:
                break
            cx, cy, bw, bh = boxes[0][k]
            label = self.names.get(str(int(cls[k])))
            if label:
                out.append(Detection(label, float(best[k]), [(cx - bw / 2) * w, (cy - bh / 2) * h, (cx + bw / 2) * w, (cy + bh / 2) * h]))
        return out


def baseline_module():
    """awareness.py exactly as merged in develop before this change (git 216962f)."""
    source = subprocess.run(["git", "show", "216962f:backend/integration/awareness.py"], cwd=ROOT,
                            capture_output=True, text=True, check=True, encoding="utf-8").stdout
    path = ROOT / "data/audit/awareness_v2_baseline.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("awareness_v2_baseline", path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


def run(frames, detector, redactor, pipeline, v2=None):
    """Feed one scenario through a pipeline; returns per-frame alerts and timings."""
    tracker = v2.AwarenessTracker() if pipeline == "v2" else AwarenessTracker()
    motion = CameraMotion()
    alerts, timings = [], []
    for index, raw in enumerate(frames):
        frame = jpeg(raw)
        t = 100.0 + index * STEP
        started = time.perf_counter()
        detections = detector(frame)
        if pipeline == "v2":
            result = tracker.update(detections, W, H, t, language="en", forward=False)
        else:
            persons = [(d.box, d.confidence) for d in detections if d.label == "person"]
            redaction = redactor.redact(frame, persons)
            poses = redaction.poses if (redaction.pose_ran or not persons) else None
            from backend.integration.awareness import LABELS, normalized_box
            boxes = [normalized_box(d.box, W, H) for d in detections if d.label in LABELS]
            result = tracker.update(detections, W, H, t, language="en", forward=False, poses=poses,
                                    motion=motion.update(frame, t, boxes))
        timings.append((time.perf_counter() - started) * 1000)
        for alert in result["alerts"]:
            alerts.append({"frame": index, "label": alert["label"], "closer": alert["closer"], "text": alert["text"]})
    return alerts, timings


def judge(alerts, expect):
    person = [a for a in alerts if a["label"] == "person" and not a["closer"]]
    closer = [a for a in alerts if a["closer"]]
    labels = [a["label"] for a in alerts if not a["closer"]]
    verdict = {"alerts": len(alerts), "first_alert_frame": alerts[0]["frame"] if alerts else None,
               "false_person": int(expect.get("person") is False and bool(person)),
               "false_closer": int(expect.get("closer") is False and bool(closer)),
               "missed_person": int(expect.get("person") is True and not person),
               "missed_named": [n for n in expect.get("named", []) if n not in labels],
               "repeats": sum(max(0, labels.count(l) - expect.get("max_alerts_per_object", 99)) for l in set(labels)),
               "texts": [a["text"] for a in alerts]}
    return verdict


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", help="Real recording to replay at 2 frames/s (optional)")
    parser.add_argument("--expect", help='JSON expectation for --video, e.g. {"person": false, "closer": false}')
    args = parser.parse_args()
    cases = scenarios()
    if args.video:
        capture = cv2.VideoCapture(args.video); fps = capture.get(cv2.CAP_PROP_FPS) or 30
        frames, index = [], 0
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            if index % max(1, round(fps * STEP)) == 0:
                frames.append(cv2.resize(frame, (W, H)))
            index += 1
        cases = [(Path(args.video).name, frames, json.loads(args.expect or "{}"))]
    yolo, rfdetr, redactor, v2 = Yolo(), RFDetr(), FaceRedactor(), baseline_module()
    report = {"material": "synthetic sequences from real COCO photos (or the given real video)", "step_seconds": STEP,
              "scenarios": {}, "detectors": {}}
    totals = {}
    for name, frames, expect in cases:
        row = {"expect": expect, "frames": len(frames)}
        for pipeline, detector in (("v2", yolo), ("v3", yolo), ("v3+rfdetr", rfdetr)):
            alerts, timings = run(frames, detector, redactor, pipeline.split("+")[0], v2)
            verdict = judge(alerts, expect)
            verdict["median_ms"] = round(statistics.median(timings), 1)
            row[pipeline] = verdict
            total = totals.setdefault(pipeline, {"false_person": 0, "false_closer": 0, "missed_person": 0,
                                                 "missed_named": 0, "repeats": 0, "alerts": 0, "ms": []})
            for key in ("false_person", "false_closer", "missed_person", "repeats", "alerts"):
                total[key] += verdict[key]
            total["missed_named"] += len(verdict["missed_named"]); total["ms"] += timings
        # Raw detector view of the same frames: confident "person" boxes per detector.
        for detector in (yolo, rfdetr):
            persons = [sum(1 for d in detector(jpeg(f)) if d.label == "person" and d.confidence >= 0.35) for f in frames]
            row.setdefault("raw_person_frames", {})[detector.name] = sum(1 for p in persons if p)
        report["scenarios"][name] = row
        print(name, {k: (v["alerts"], v["false_person"], v["false_closer"], v["missed_person"], v["repeats"])
                     for k, v in row.items() if isinstance(v, dict) and "alerts" in v}, row["raw_person_frames"], flush=True)
    for pipeline, total in totals.items():
        ms = total.pop("ms")
        total["median_frame_ms"] = round(statistics.median(ms), 1)
        total["p95_frame_ms"] = round(float(np.percentile(ms, 95)), 1)
    report["totals"] = totals
    for detector in (yolo, rfdetr):
        sample = [jpeg(frame_of(photo(i))) for i in range(len(COCO))]
        detector(sample[0])
        started = time.perf_counter()
        for frame in sample:
            detector(frame)
        report["detectors"][detector.name] = {"median_ms_per_1280x720_frame": round((time.perf_counter() - started) * 1000 / len(sample), 1)}
    output = ROOT / "data/audit/awareness-benchmark.json"
    output.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report["totals"], indent=1)); print(report["detectors"])


if __name__ == "__main__":
    main()
