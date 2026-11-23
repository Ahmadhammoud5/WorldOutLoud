"""Integration-only sharpness calibration around Mira's unchanged FrameSelector.

Measured on this laptop (Nov 14, 2026): a clear, static 1280x720 webcam scene
after browser-like JPEG q80 scores Laplacian variance ~20 at native size, below
Mira's absolute threshold of 65, so every live frame was rejected as ``blur``.
The same frame blurred (Gaussian sigma 2, or 21 px motion) scores ~2.

Sharpness is therefore measured at a fixed 640 px analysis width (sharp ~51,
blurred ~6 on the same frames), with:

* an absolute floor that rejects genuinely unusable frames (heavy defocus/motion,
  covered lens, near-black images), and
* a relative check against this stream's own recent samples, so a sudden motion
  blur is still rejected after the camera's normal sharpness is known.

Every other decision (interval, duplicate, heartbeat, low-light enhancement) is
Mira's existing code, reused by delegating with her absolute blur check disabled.
Standalone Mira defaults are not changed.

Local-change override (Nov 14, 2026): Mira's duplicate test (9x8 gradient hash +
32x32 thumbnail) classed different signs with the same layout ("ROOM 101" then
"ROOM 204") as duplicates, so the second sign was never stored. When her test
says ``duplicate``, a finer, shift-tolerant, brightness-normalised comparison
(max 20x20-cell mean difference at 320x180, best of +-3 px) may still mark the
frame ``new``. Measured: same sign under re-encode/noise/brightness/contrast/
sub-pixel shift <= 9.8; number change on a large plate 21.7-27; different
signs 42-65. A plate at half the frame size or smaller is NOT detected (~3-5).
"""

from collections import deque
from statistics import median

import cv2
import numpy as np

from backend.mira.processing import Config, FrameSelector

ANALYSIS_WIDTH = 640
SHARPNESS_FLOOR = 10.0   # ~2x heavy blur, ~5x a soft but focused 720p webcam
RELATIVE_FLOOR = 0.4     # below 40% of this stream's recent median: motion blur
DARK_FLOOR = 20.0        # mean gray level; Mira enhances 20..70, below is unusable
HISTORY = 8
MIN_HISTORY = 4
SCENE_CHANGE_BITS = 20   # 9x8 gradient-hash distance: same scene blurred/shifted <=16, other scenes >=18 (COCO, measured)
STALL_SECONDS = 2.5      # a gap this long also starts a new sharpness baseline
LOCAL_CHANGE = 18.0      # max cell difference that overrides Mira's "duplicate"
FINE_SIZE = (320, 180)
FINE_CELL = 20
FINE_SHIFT = 3


def fine_signature(frame):
    """Brightness-normalised, lightly blurred 320x180 grayscale for local comparison."""
    gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), FINE_SIZE, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(gray, (0, 0), 1.5).astype(np.float32)
    return gray - gray.mean()


def local_change(previous, current):
    """Largest per-cell mean difference after the best alignment within +-FINE_SHIFT px."""
    best = float("inf")
    height, width = previous.shape
    for dy in range(-FINE_SHIFT, FINE_SHIFT + 1):
        for dx in range(-FINE_SHIFT, FINE_SHIFT + 1):
            a = previous[max(0, dy):height + min(0, dy), max(0, dx):width + min(0, dx)]
            b = current[max(0, -dy):height + min(0, -dy), max(0, -dx):width + min(0, -dx)]
            diff = np.abs(a - b)
            h, w = (diff.shape[0] // FINE_CELL) * FINE_CELL, (diff.shape[1] // FINE_CELL) * FINE_CELL
            cells = diff[:h, :w].reshape(h // FINE_CELL, FINE_CELL, w // FINE_CELL, FINE_CELL).mean(axis=(1, 3))
            best = min(best, float(cells.max()))
    return best


def measure(frame):
    """Return (sharpness at <=640 px width, mean brightness) for a BGR frame."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    if width > ANALYSIS_WIDTH:
        gray = cv2.resize(gray, (ANALYSIS_WIDTH, max(1, round(height * ANALYSIS_WIDTH / width))),
                          interpolation=cv2.INTER_AREA)
    return float(cv2.Laplacian(gray, cv2.CV_64F).var()), float(gray.mean())


class CalibratedFrameSelector(FrameSelector):
    """Mira's selector with resolution-normalized, stream-relative blur checks."""

    def __init__(self, config=None):
        config = config or Config()
        # Mira's own blur comparison is replaced by ``quality`` below.
        super().__init__(Config(**{**config.__dict__, "blur_threshold": 0.0}))
        self.history = deque(maxlen=HISTORY)
        self.last_quality = None
        self.last_fine = None
        self.last_scene = None
        self.last_sample = None

    def quality(self, frame, seconds=None):
        sharpness, brightness = measure(frame)
        # The relative motion-blur test only compares samples of the SAME scene. Turning
        # to a plainer scene (or resuming after a stall) previously looked like motion
        # blur for ~2 s and suppressed answers and obstacle alerts. Measured on COCO.
        tiny = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
        scene = tiny[:, 1:] > tiny[:, :-1]
        if ((self.last_scene is not None and np.count_nonzero(scene != self.last_scene) > SCENE_CHANGE_BITS)
                or (seconds is not None and self.last_sample is not None and seconds - self.last_sample > STALL_SECONDS)):
            self.history.clear()
        self.last_scene, self.last_sample = scene, seconds
        baseline = median(self.history) if len(self.history) >= MIN_HISTORY else None
        if brightness < DARK_FLOOR:
            reason = "dark"
        elif sharpness < SHARPNESS_FLOOR:
            reason = "blur"
        elif baseline is not None and sharpness < RELATIVE_FLOOR * baseline:
            reason = "motion_blur"
        else:
            reason = None
        # All samples enter the baseline, so a lower-texture new scene adapts
        # within a few samples instead of being rejected indefinitely.
        self.history.append(sharpness)
        self.last_quality = {
            "usable": reason is None, "issue": reason,
            "sharpness": round(sharpness, 1),
            "baseline": None if baseline is None else round(baseline, 1),
            "brightness": round(brightness, 1),
            "sharpness_floor": SHARPNESS_FLOOR,
        }
        return self.last_quality

    def prepare(self, frame, seconds):
        if frame is None or frame.size == 0:
            raise ValueError("Empty image")
        quality = self.quality(frame, seconds)
        if not quality["usable"]:
            return None, {"blur_score": quality["sharpness"], "brightness": quality["brightness"],
                          "enhanced": False, "reason": quality["issue"]}
        image, meta = super().prepare(frame, seconds)
        fine = fine_signature(frame)
        retry = getattr(self, "retry", None)
        if image is None and meta.get("reason") == "duplicate" and retry and seconds <= retry["until"] and retry["left"] > 0:
            # Re-read window (2026-11-22): OCR saw text on this view but could not read it confidently (far,
            # blurred). The same view a moment later is often sharper or closer, but would be a "duplicate":
            # admit a few such frames so OCR can read them. Nothing is stored unless OCR then finds text.
            retry["left"] -= 1
            saved, self.last_hash = self.last_hash, None
            try:
                image, meta = super().prepare(frame, seconds)
            finally:
                self.last_hash = saved
            meta = meta | {"text_retry": True}
        if image is None and meta.get("reason") == "duplicate" and self.last_fine is not None:
            change = local_change(self.last_fine, fine)
            if change >= LOCAL_CHANGE:
                # Re-run Mira's own path without the coarse duplicate verdict so her
                # enhancement and fingerprints are used unchanged for the new frame.
                saved, self.last_hash = self.last_hash, None
                try:
                    image, meta = super().prepare(frame, seconds)
                finally:
                    self.last_hash = saved
                meta = meta | {"local_change": round(change, 1)}
        if image is not None:
            meta = meta | {"_fine": fine}
        self.last_reason = meta.get("reason")  # lets the caller skip redundant work on heartbeats
        return image, meta

    def commit(self, seconds, meta):
        super().commit(seconds, meta)
        self.last_fine = meta.get("_fine")
