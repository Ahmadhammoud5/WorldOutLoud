"""Plain-surface views: a wall, closed door or other featureless surface filling the camera view (2026-11-23).

iPhone test: walking toward a plain white wall produced no warning. Why, measured in this code path:
* the object detector names no class for a wall;
* whole-view expansion (motion.ExpansionEstimator) needs image structure: a plain surface gives no correlation
  peak, so approach is never measured when the camera sees only the wall;
* the old "flat view" test needed a grey-level spread below 8 over the WHOLE frame, which a real close wall rarely
  has (light falls off across it, lens vignetting, the user's own shadow);
* the same frames fall under the sharpness floor and were reported as "blur" ("My view is blurry").

What an RGB camera can and cannot say. It cannot measure the distance to a uniform surface: nothing in the image
changes scale. It CAN tell that one plain surface fills the whole view, separately from blur (a blurred scene keeps
its large bright/dark regions), darkness and overexposure (clipped pixels). With the camera's tilt from the phone's
motion sensor (Safari DeviceOrientation, sent by the app as ``camera_pitch``) there is real geometric evidence:
held at chest height (about 1.2-1.5 m) and pointing roughly level, a phone camera (portrait vertical field of view
about 65 degrees, landscape about 50) sees the floor from about 2-3 m onward and the ceiling junction above that.
A view filled by one plain surface while pointing level therefore means a surface roughly within 2-3 m, in the
way. Pointing up (ceiling), down (floor) or with unknown tilt it means nothing of the kind. A blank sheet of paper
held in front of the lens looks the same as a close wall: the warning says "may", and the alternative is that the
camera cannot see the way ahead, which is announced either way. It is never said that the way is clear.

This module only measures the view (``analyse``); awareness.py decides what to say.
"""
import cv2
import numpy as np

LONG_SIDE = 128           # analysis size (long side, px)
GRID = (10, 6)            # cells along the long and short side
DETAIL_SIGMA = 2.0        # fine detail = image minus this Gaussian blur (edges, texture, print)
PLAIN_DETAIL = 2.5        # grey levels: within-cell detail below this is featureless (JPEG noise ~1 after downscale)
PLAIN_RESIDUAL = 8.0      # grey levels: cell mean within this of a smooth (quadratic) lighting fit
SATURATED = 250           # grey level counted as clipped
OVEREXPOSED_SHARE = 0.35  # clipped share of the view above which it is "overexposed", not a surface
PLAIN_SHARE = 0.85        # share of plain cells for "one plain surface fills the view"
CENTRE_SHARE = 0.9        # and of the central cells (the walking direction)
LEVEL_UP, LEVEL_DOWN = 30.0, -40.0    # degrees: camera pointing roughly level (not at the ceiling / floor)


def analyse(bgr):
    """{'plain_share', 'centre_share', 'saturated', 'brightness', 'detail', 'view'} for one BGR frame.

    ``view``: 'overexposed' (clipped), 'plain' (one featureless surface fills the view) or None."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape
    portrait = height > width
    scale = LONG_SIDE / max(height, width)
    size = (max(8, round(width * scale)), max(8, round(height * scale)))
    small = cv2.resize(gray, size, interpolation=cv2.INTER_AREA).astype(np.float32)
    saturated = float((small >= SATURATED).mean())
    detail = small - cv2.GaussianBlur(small, (0, 0), DETAIL_SIGMA)
    cols, rows = (GRID[1], GRID[0]) if portrait else GRID
    # Per-cell mean and detail spread by area averaging (no Python loop: ~1 ms per frame).
    means = cv2.resize(small, (cols, rows), interpolation=cv2.INTER_AREA)
    texture = np.sqrt(np.maximum(0.0, cv2.resize(detail * detail, (cols, rows), interpolation=cv2.INTER_AREA)
                                 - cv2.resize(detail, (cols, rows), interpolation=cv2.INTER_AREA) ** 2))
    # Smooth lighting (fall-off across a wall, vignetting, a soft shadow) is a quadratic in x, y: fit and subtract it.
    yy, xx = np.mgrid[0:rows, 0:cols].astype(np.float32)
    xx, yy = xx / max(1, cols - 1) - 0.5, yy / max(1, rows - 1) - 0.5
    design = np.stack([np.ones_like(xx), xx, yy, xx * xx, yy * yy, xx * yy], -1).reshape(-1, 6)
    coefficients, *_ = np.linalg.lstsq(design, means.reshape(-1), rcond=None)
    residual = np.abs(means.reshape(-1) - design @ coefficients).reshape(rows, cols)
    plain = (texture < PLAIN_DETAIL) & (residual < PLAIN_RESIDUAL) & (means < SATURATED - 2)
    r0, r1, c0, c1 = rows // 4, rows - rows // 4, cols // 4, cols - cols // 4
    result = {"plain_share": round(float(plain.mean()), 2), "centre_share": round(float(plain[r0:r1, c0:c1].mean()), 2),
              "saturated": round(saturated, 2), "brightness": round(float(small.mean()), 1),
              "detail": round(float(np.median(texture)), 2)}
    if saturated >= OVEREXPOSED_SHARE:
        view = "overexposed"
    elif result["plain_share"] >= PLAIN_SHARE and result["centre_share"] >= CENTRE_SHARE:
        view = "plain"
    else:
        view = None
    return {**result, "view": view}


def heading(pitch):
    """'level' / 'up' / 'down' from the camera's elevation in degrees (None: unknown, e.g. no motion sensor)."""
    if pitch is None:
        return None
    return "up" if pitch > LEVEL_UP else "down" if pitch < LEVEL_DOWN else "level"
