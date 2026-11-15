"""Door detection for visual-memory events only (YOLOE-26n prompt-free, CPU).

Runs in the background OCR thread and ONLY on stored frames where OCR found
reliable text, to record whether that text was on a detected door. It never
runs in the live obstacle loop (~180-220 ms per frame on this laptop, measured)
and never produces warnings. Loaded lazily; when the weights are not
provisioned, door relations are reported as ``unknown`` instead of guessed.
Measured precision/recall on real door photos: docs/VISUAL_MEMORY.md.
"""
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "models" / "detection" / "yoloe-26n-seg-pf.pt"
DOOR_CLASSES = {"door", "doorway", "glass door", "screen door", "elevator door", "bathroom door", "garage door",
                "shower door"}
DOOR_CONFIDENCE = 0.25


class DoorDetector:
    def __init__(self, weights=WEIGHTS):
        self.weights, self.model, self.lock = Path(weights), None, Lock()

    def available(self):
        return self.weights.is_file()

    def detect(self, bgr):
        """Pixel boxes of detected doors (possibly empty)."""
        with self.lock:
            if self.model is None:
                from ultralytics import YOLO
                self.model = YOLO(str(self.weights))
            result = self.model.predict(bgr, conf=DOOR_CONFIDENCE, device="cpu", verbose=False, retina_masks=False)[0]
        names = result.names
        return [tuple(float(v) for v in box.xyxy[0].tolist()) for box in result.boxes
                if names[int(box.cls.item())].lower() in DOOR_CLASSES]


_shared = None


def shared():
    global _shared
    if _shared is None:
        candidate = DoorDetector()
        if not candidate.available():
            return None
        _shared = candidate
    return _shared
