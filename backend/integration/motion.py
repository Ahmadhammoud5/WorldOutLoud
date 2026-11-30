"""Global camera motion between consecutive usable live frames (sparse optical flow).

Used by obstacle awareness to decide whether box growth can be interpreted at
all. A bounding box also grows when the camera shakes, pans an object into
view, or tilts, so "getting closer" is only considered while the camera image
is measured to be steady (or moving smoothly forward) and the estimate is
reliable. Features inside detected objects are excluded so that the estimate
describes the background, not the object being judged.

Cost: ~2-4 ms per frame at 320 px analysis width (measured, docs/evaluation/OBSTACLE_AWARENESS.md).
It does not estimate depth or the object's own movement: a monocular image
cannot separate "the user walked forward" from "the object came closer" for an
object nearer than the background, so wording never claims who moved.
"""
import math

import cv2
import numpy as np

WIDTH = 320
MAX_GAP = 1.6          # s: older reference frames are not compared
MIN_FEATURES = 15
MIN_INLIERS = 12
MIN_INLIER_RATIO = 0.5


class CameraMotion:
    def __init__(self):
        self.previous = None
        self.previous_at = None

    def reset(self):
        self.previous = self.previous_at = None

    def update(self, bgr, captured_at, exclude=()):
        """Motion from the previous usable frame to this one.

        ``exclude``: normalized boxes (objects) whose features are ignored.
        Returns {'reliable': bool, 'reason', 'shift', 'scale', 'rotation_deg', 'features', 'inlier_ratio'}.
        ``shift`` is the background translation as a fraction of the image width.
        """
        height, width = bgr.shape[:2]
        size = (WIDTH, max(1, round(height * WIDTH / width)))
        gray = cv2.cvtColor(cv2.resize(bgr, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        previous, previous_at = self.previous, self.previous_at
        self.previous, self.previous_at = gray, captured_at
        if previous is None or previous.shape != gray.shape or captured_at - previous_at > MAX_GAP:
            return {"reliable": False, "reason": "no_reference"}
        mask = np.full(gray.shape, 255, np.uint8)
        for x1, y1, x2, y2 in exclude:
            mask[int(y1 * size[1]):int(math.ceil(y2 * size[1])), int(x1 * size[0]):int(math.ceil(x2 * size[0]))] = 0
        points = cv2.goodFeaturesToTrack(previous, maxCorners=200, qualityLevel=0.01, minDistance=7, mask=mask)
        if points is None or len(points) < MIN_FEATURES:
            return {"reliable": False, "reason": "few_background_features", "features": 0 if points is None else len(points)}
        moved, status, _ = cv2.calcOpticalFlowPyrLK(previous, gray, points, None, winSize=(21, 21), maxLevel=3)
        found = status.reshape(-1) == 1
        if found.sum() < MIN_FEATURES:
            return {"reliable": False, "reason": "tracking_lost", "features": int(found.sum())}
        matrix, inliers = cv2.estimateAffinePartial2D(points[found], moved[found], method=cv2.RANSAC,
                                                      ransacReprojThreshold=2.0)
        if matrix is None:
            return {"reliable": False, "reason": "no_model", "features": int(found.sum())}
        count = int(inliers.sum())
        ratio = count / int(found.sum())
        a, b = float(matrix[0, 0]), float(matrix[1, 0])
        # Translation is measured at the IMAGE CENTRE (2026-11-22). The matrix translation is relative to the
        # top-left corner, so pure forward motion (an expansion about the centre) used to look like a large
        # shift: walking straight ahead was classed as "camera moving" and approach could not be interpreted.
        cx, cy = size[0] / 2, size[1] / 2
        centre_dx = a * cx - b * cy + float(matrix[0, 2]) - cx
        centre_dy = b * cx + a * cy + float(matrix[1, 2]) - cy
        result = {"features": int(found.sum()), "inlier_ratio": round(ratio, 2),
                  "scale": round(math.hypot(a, b), 3), "rotation_deg": round(math.degrees(math.atan2(b, a)), 2),
                  "shift": round(math.hypot(centre_dx, centre_dy) / size[0], 3),
                  # Background translation of the image centre as fractions (x of width, y of height), for pans.
                  "dx": round(centre_dx / size[0], 4), "dy": round(centre_dy / size[1], 4)}
        result["reliable"] = count >= MIN_INLIERS and ratio >= MIN_INLIER_RATIO
        result["reason"] = None if result["reliable"] else "inconsistent_motion"
        return result


# --- Whole-view expansion (looming) by scale search, 2026-11-23 -----------------------------------------------
# The sparse-feature model above needs corners: approaching a plain wall or a closed door it reported "few
# background features" / "inconsistent motion" on every frame, so looming never accumulated (measured,
# tools/integration/evaluate_close_hazards.py). This estimator uses ALL image structure: the previous frame is
# zoomed about the centre by each candidate factor and phase-correlated with the current one (which also absorbs
# sideways sway). The best correlation peak gives the expansion; a weak peak means "unknown", never "no motion".
# Measured on known zooms with 1.5% sway and 1.5 deg rotation: within about +-0.03 of the true factor for walls,
# doors and rooms; pans 1.00; low-texture close-ups and >5 deg rotations give peaks < 0.7 (rejected). ~10 ms CPU.
# (A Fourier-Mellin log-polar estimate was tried first and rejected: fixed JPEG/window frequencies dominated it.)
EXP_SIZE = (192, 108)
EXP_COARSE = np.exp(np.linspace(math.log(0.90), math.log(1.70), 23))
EXP_MIN_RESPONSE = 0.7
FLAT_STD = 8.0          # grey-level spread (0-255) of a 160x90 view below which nothing but one surface is visible


class ExpansionEstimator:
    """Whole-view expansion. Portrait frames (a phone held upright) are analysed at 108x192, landscape at 192x108:
    one fixed landscape size squashed portrait frames ~9x vertically (2026-11-23). A change of orientation
    restarts the reference."""

    def __init__(self):
        self.previous = self.previous_at = None
        self.size = EXP_SIZE
        self.window = cv2.createHanningWindow(EXP_SIZE, cv2.CV_32F)

    def reset(self):
        self.previous = self.previous_at = None

    def _prepare(self, bgr, exclude):
        size = self.size
        gray = cv2.resize(cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY), size, interpolation=cv2.INTER_AREA).astype(np.float32)
        spread = float(cv2.resize(gray, (160, 90) if size[0] >= size[1] else (90, 160), interpolation=cv2.INTER_AREA).std())
        gray = cv2.GaussianBlur(gray, (0, 0), 1.0)
        mean = float(gray.mean())
        for x1, y1, x2, y2 in exclude:   # a held or nearby object must not decide whether the whole view expands
            gray[int(y1 * size[1]):int(math.ceil(y2 * size[1])), int(x1 * size[0]):int(math.ceil(x2 * size[0]))] = mean
        return gray - gray.mean(), spread

    def _response(self, previous, current, factor):
        size = self.size
        matrix = cv2.getRotationMatrix2D((size[0] / 2, size[1] / 2), 0, float(factor))
        warped = cv2.warpAffine(previous, matrix, size, borderMode=cv2.BORDER_REFLECT)
        return cv2.phaseCorrelate((warped - warped.mean()) * self.window, current * self.window)[1]

    def update(self, bgr, captured_at, exclude=()):
        """{'reliable', 'scale', 'response', 'std', 'flat'} from the previous bright frame to this one."""
        height, width = bgr.shape[:2]
        size = EXP_SIZE if width >= height else EXP_SIZE[::-1]
        if size != self.size:   # the phone was turned: a new reference at the new orientation
            self.size, self.window = size, cv2.createHanningWindow(size, cv2.CV_32F)
            self.previous = self.previous_at = None
        current, spread = self._prepare(bgr, exclude)
        previous, previous_at = self.previous, self.previous_at
        self.previous, self.previous_at = current, captured_at
        result = {"reliable": False, "std": round(spread, 1), "flat": spread < FLAT_STD}
        if previous is None or captured_at - previous_at > MAX_GAP * 1.6:
            return {**result, "reason": "no_reference"}
        coarse = [self._response(previous, current, s) for s in EXP_COARSE]
        best = int(np.argmax(coarse))
        low = EXP_COARSE[max(0, best - 1)]; high = EXP_COARSE[min(len(EXP_COARSE) - 1, best + 1)]
        fine = np.exp(np.linspace(math.log(low), math.log(high), 7))
        responses = [self._response(previous, current, s) for s in fine]
        best_fine = int(np.argmax(responses))
        response = float(responses[best_fine])
        return {**result, "scale": round(float(fine[best_fine]), 3), "response": round(response, 2),
                "reliable": response >= EXP_MIN_RESPONSE, "reason": None if response >= EXP_MIN_RESPONSE else "weak_peak"}


def steady(motion):
    """Camera image steady or moving smoothly forward: box growth may be interpreted."""
    return bool(motion and motion.get("reliable") and motion["shift"] <= 0.04
                and abs(motion["rotation_deg"]) <= 3.0 and 0.95 <= motion["scale"] <= 1.15)
