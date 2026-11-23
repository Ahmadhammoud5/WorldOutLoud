"""Global camera motion between consecutive usable live frames (sparse optical flow).

Used by obstacle awareness to decide whether box growth can be interpreted at
all. A bounding box also grows when the camera shakes, pans an object into
view, or tilts, so "getting closer" is only considered while the camera image
is measured to be steady (or moving smoothly forward) and the estimate is
reliable. Features inside detected objects are excluded so that the estimate
describes the background, not the object being judged.

Cost: ~2-4 ms per frame at 320 px analysis width (measured, docs/OBSTACLE_AWARENESS.md).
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


def steady(motion):
    """Camera image steady or moving smoothly forward: box growth may be interpreted."""
    return bool(motion and motion.get("reliable") and motion["shift"] <= 0.04
                and abs(motion["rotation_deg"]) <= 3.0 and 0.95 <= motion["scale"] <= 1.15)
