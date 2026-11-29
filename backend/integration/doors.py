"""Door detection for visual-memory events only (YOLOE-26n prompt-free, CPU).

Runs in the background OCR thread and ONLY on stored frames where OCR found
reliable text, to record whether that text was on a detected door. It never
runs in the live obstacle loop (~180-220 ms per frame on this laptop, measured)
and never produces warnings. Loaded lazily; when the weights are not
provisioned, door relations are reported as ``unknown`` instead of guessed.
Measured precision/recall on real door photos: docs/evaluation/VISUAL_MEMORY.md.
"""
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "models" / "detection" / "yoloe-26n-seg-pf.pt"
DOOR_CLASSES = {"door", "doorway", "glass door", "screen door", "elevator door", "bathroom door", "garage door",
                "shower door"}
DOOR_CONFIDENCE = 0.25
# Floor surfaces in the prompt-free vocabulary (checked before saying an object is "on the floor").
FLOOR_CLASSES = {"floor", "carpet", "rug", "floor mat", "doormat", "mat", "hardwood floor", "kitchen floor", "ceramic tile",
                 "tile", "pavement", "sidewalk", "ground", "glass floor", "dance floor", "red carpet", "parquet"}



def is_floor(name):
    """A floor-surface class ("floor", "wood floor", "carpet", "pavement"...), not "floor fan"/"floor plan"."""
    name = name.lower()
    return name in FLOOR_CLASSES or (name.endswith(" floor") and name not in {"forest floor"})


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


    def objects(self, bgr):
        """Every prompt-free detection of one pass: [(class name, confidence, pixel xyxy, 'yoloe')].

        Used by the background memory path once per frame with readable text: door boxes and the object the
        text is written on (bottle, box, label...) come from the same ~200 ms CPU pass."""
        result = self.analyse(bgr)
        names = result.names
        return [(names[int(box.cls.item())], float(box.conf.item()), tuple(float(v) for v in box.xyxy[0].tolist()), 'yoloe')
                for box in result.boxes]

    def analyse(self, bgr):
        """One prompt-free pass (boxes, classes and masks), shared by the checks below for this frame."""
        with self.lock:
            if self.model is None:
                from ultralytics import YOLO
                self.model = YOLO(str(self.weights))
            return self.model.predict(bgr, conf=DOOR_CONFIDENCE, device="cpu", verbose=False, retina_masks=False)[0]

    def surface_ahead(self, bgr, result=None):
        """'door' | 'wall' | None: what fills the centre of the view (used only when the view looms).

        A detected door/wall must contain the image centre and cover enough of the view. "doorway" (an
        opening) is deliberately not reported as a door: open and closed doors are not separated reliably,
        so no door state is ever claimed (docs/evaluation/OBSTACLE_AWARENESS.md §9)."""
        result = result if result is not None else self.analyse(bgr)
        height, width = bgr.shape[:2]
        best = None
        for box in result.boxes:
            name = result.names[int(box.cls.item())].lower()
            kind = 'door' if name in DOOR_CLASSES - {"doorway"} else 'wall' if name == 'wall' else None
            if kind is None:
                continue
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0].tolist())
            share = (x2 - x1) * (y2 - y1) / (width * height)
            if x1 <= width / 2 <= x2 and y1 <= height / 2 <= y2 and share >= (0.15 if kind == 'door' else 0.30):
                score = float(box.conf.item()) + (0.1 if kind == 'door' else 0.0)   # a door in a wall is the door
                if best is None or score > best[0]:
                    best = (score, kind)
        return None if best is None else best[1]

    def floor_under(self, bgr, box, result=None):
        """True when a segmented floor surface (floor, carpet, tiles, pavement...) lies at the base of
        ``box`` (normalized xyxy): a band from just above to just below its bottom edge. False otherwise.
        Used before ever saying "a bag on the floor": the class label alone is not evidence (§9)."""
        import numpy as np
        result = result if result is not None else self.analyse(bgr)
        height, width = bgr.shape[:2]
        x1, x2 = int(box[0] * width), int(box[2] * width)
        y_base = box[3] * height
        y1, y2 = int(max(0, y_base - 0.05 * height)), int(min(height, y_base + 0.04 * height))
        if x2 <= x1 or y2 <= y1:
            return False
        floor = [i for i, c in enumerate(result.boxes.cls.tolist()) if is_floor(result.names[int(c)])]
        if not floor:
            return False
        if result.masks is not None:
            masks = result.masks.data[floor].cpu().numpy() > 0.5
            union = masks.any(axis=0).astype(np.uint8)
            import cv2
            union = cv2.resize(union, (width, height), interpolation=cv2.INTER_NEAREST)
            band = union[y1:y2, x1:x2]
            return bool(band.size and band.mean() >= 0.15)
        for i in floor:   # no masks: a floor box containing the base point
            fx1, fy1, fx2, fy2 = result.boxes.xyxy[i].tolist()
            if fx1 <= (x1 + x2) / 2 <= fx2 and fy1 <= y_base <= fy2:
                return True
        return False


_shared = None


def shared():
    global _shared
    if _shared is None:
        candidate = DoorDetector()
        if not candidate.available():
            return None
        _shared = candidate
    return _shared
