"""Portrait (phone held upright) moving-camera test video from REAL photos, for the browser replay harness.

2026-11-23 iPhone report: "stable while the camera is still, many dropped frames as soon as I move it". The
earlier walk video was landscape and mostly walked straight ahead; this one is 720x1280 portrait, 30 frames/s,
built from openly licensed Wikimedia Commons corridor/door photos (data/audit/commons, real cameras), with the
camera movements of ordinary hand-held use, each a labelled segment:

  still -> slow pan -> still -> fast pan (whip) -> hand-held walking -> rapid roll -> still -> slow approach
  to a door -> pan away -> still

Motion blur: every frame averages 7 sub-frames over the exposure (1/40 s by default, --exposure). A frame-number
barcode (bottom-left, same format as make_walk_video.py) ties each upload to its video frame. This is still a
rendered video, not an iPhone recording: rolling shutter, autofocus hunting and auto-exposure are not modelled.

Output (ignored): data/audit/video/motion-session.mjpeg + .json
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
W, H, FPS, SUB = 720, 1280, 30, 7
BITS = 13
SCALE = H / 720            # the harness reads the barcode at (5 + 10 bit + 5) * height/720
CELL = 10 * SCALE


def stamp(frame, index):
    frame[int(H - 2 * CELL):, :int(CELL * (BITS + 2))] = 128
    for bit in range(BITS):
        x0 = int(round((5 + bit * 10) * SCALE))
        frame[int(round(H - 1.5 * CELL)):int(round(H - 0.5 * CELL)), x0:int(round(x0 + CELL))] = 255 if (index >> bit) & 1 else 0
    return frame


def panorama(names):
    """Real photos side by side, each scaled to 1.25x the frame height (room to pan, zoom and roll)."""
    height = int(H * 1.25)
    parts = []
    for name in names:
        image = cv2.imread(str(ROOT / 'data/audit/commons/images' / name))
        if image is None:
            raise SystemExit(f'missing data/audit/commons/images/{name} (local evaluation photos)')
        parts.append(cv2.resize(image, (round(image.shape[1] * height / image.shape[0]), height), interpolation=cv2.INTER_AREA))
    return np.concatenate(parts, axis=1)


class Writer:
    def __init__(self, path, exposure, seed=5):
        self.out, self.frames, self.segments, self.exposure = open(path, 'wb'), 0, [], exposure
        self.rng = np.random.default_rng(seed)
        self.tremor = np.zeros(3)

    @property
    def t(self):
        return self.frames / FPS

    def frame(self, pano, pose):
        """pose(t) -> (centre x in panorama px, centre y offset px, zoom, roll deg, walking)."""
        acc = np.zeros((H, W, 3), np.float32)
        for k in range(SUB):
            s = self.t + (k / (SUB - 1) - 0.5) * self.exposure
            cx, cy, zoom, roll, walking = pose(s)
            self.tremor = 0.9 * self.tremor + self.rng.normal(0, (0.8, 0.8, 0.06))
            dx, dy, dr = self.tremor
            if walking:
                dy += 0.012 * H * np.sin(2 * np.pi * 1.8 * s)
                dx += 0.012 * W * np.sin(2 * np.pi * 0.9 * s)
                dr += 1.5 * np.sin(2 * np.pi * 0.9 * s + 0.6)
            centre = (float(cx + dx), float(pano.shape[0] / 2 + cy + dy))
            matrix = cv2.getRotationMatrix2D(centre, roll + dr, zoom)
            matrix[0, 2] += W / 2 - centre[0]
            matrix[1, 2] += H / 2 - centre[1]
            acc += cv2.warpAffine(pano, matrix, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        frame = np.clip(acc / SUB + self.rng.normal(0, 2.0, (H, W, 1)), 0, 255).astype(np.uint8)
        stamp(frame, self.frames)
        self.out.write(cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 70])[1].tobytes())
        self.frames += 1

    def segment(self, kind, label, seconds, pano, pose, **extra):
        start = self.t
        for _ in range(int(round(seconds * FPS))):
            self.frame(pano, lambda s: pose((s - start) / seconds))
        self.segments.append({'kind': kind, 'label': label, 'start': round(start, 2), 'end': round(self.t, 2), **extra})


def build(path, exposure):
    pano = panorama(['000.jpg', '031.jpg', '058.jpg', '090.jpg'])
    width = pano.shape[1]
    w = Writer(path, exposure)
    x0 = W * 0.8
    still = lambda x, zoom=1.0: (lambda p: (x, 0, zoom, 0.0, False))
    w.segment('still', 'camera still', 6, pano, still(x0))
    # Slow pan: about 20 degrees/s (a third of the frame width per second).
    x1 = x0 + W * 1.6
    w.segment('pan_slow', 'slow horizontal pan', 4.8, pano, lambda p: (x0 + (x1 - x0) * p, 0, 1.0, 0.0, False), deg_per_s=20)
    w.segment('still', 'camera still after a pan', 3, pano, still(x1))
    # Fast pan (whip): about 90 degrees/s, 1 s across, then back.
    x2 = min(width - W, x1 + W * 2.5)
    w.segment('pan_fast', 'fast pan', 1.0, pano, lambda p: (x1 + (x2 - x1) * p, 0, 1.0, 0.0, False), deg_per_s=90)
    w.segment('still', 'camera still after a fast pan', 3, pano, still(x2))
    w.segment('pan_fast', 'fast pan back', 1.0, pano, lambda p: (x2 + (x1 - x2) * p, 0, 1.0, 0.0, False), deg_per_s=90)
    # Hand-held walking: gait bob/sway, slow drift sideways and a gentle forward zoom.
    w.segment('walking', 'hand-held walking', 10, pano, lambda p: (x1 + W * 0.6 * p, 0, 1.0 + 0.25 * p, 0.0, True))
    xw = x1 + W * 0.6
    # Rapid rotation (roll) of the phone, e.g. while changing grip.
    w.segment('roll', 'rapid rotation', 2.0, pano, lambda p: (xw, 0, 1.25, 25 * np.sin(2 * np.pi * p), False))
    w.segment('still', 'camera still', 4, pano, still(xw, 1.25))
    # Slow approach (door-like scene in the panorama), then pan away.
    w.segment('approach', 'slow approach', 5, pano, lambda p: (xw, 0, 1.25 + 1.0 * p, 0.0, True))
    w.segment('pan_slow', 'pan away', 2.4, pano, lambda p: (xw - W * 0.8 * p, 0, 2.25, 0.0, False), deg_per_s=20)
    w.segment('still', 'camera still', 6, pano, still(xw - W * 0.8, 2.25))
    w.out.close()
    return w


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exposure', type=float, default=1 / 40)
    parser.add_argument('--out', type=Path, default=ROOT / 'data/audit/video/motion-session.mjpeg')
    args = parser.parse_args()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    writer = build(args.out, args.exposure)
    meta = {'fps': FPS, 'width': W, 'height': H, 'barcode': {'bits': BITS, 'cell': CELL}, 'frames': writer.frames,
            'seconds': round(writer.t, 2), 'exposure_s': args.exposure, 'segments': writer.segments}
    args.out.with_suffix('.json').write_text(json.dumps(meta, indent=1), encoding='utf-8')
    print(args.out, writer.frames, 'frames', round(writer.t, 1), 's', round(args.out.stat().st_size / 2**20), 'MiB')


if __name__ == '__main__':
    main()
