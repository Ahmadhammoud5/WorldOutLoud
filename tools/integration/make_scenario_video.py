"""Build a controlled, repeatable obstacle scenario video for Chrome's fake camera.

Source frames: public COCO val2017 photos (CC-BY 4.0) in ignored data/audit/coco,
with synthetic camera motion. Output: uncompressed Y4M (ignored data/audit/video).
This is a REPEATABLE REGRESSION input for the real frontend/backend/models; it is
not a physical camera test. Timeline (seconds):

  0-6   empty scene (no obstacle class), slow pan          -> no warning
  6-14  couch right, armchair left, slow pan               -> warning(s)
  14-20 lens covered (black)                                -> awareness limited: dark
  20-28 dining chairs and table                             -> warning(s), then restored
  28-38 person growing in view (approach)                   -> warning, then "getting closer"
"""
import argparse
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
W, H, FPS = 640, 360, 5


def photo(image_id):
    return cv2.imread(str(ROOT / f'data/audit/coco/{image_id:012d}.jpg'))


def pan(image, t, span):
    """Slow horizontal pan/crop to 16:9, like a hand-held camera drifting."""
    h, w = image.shape[:2]
    crop_w = min(w, int(h * 16 / 9)); crop_h = int(crop_w * 9 / 16)
    x = int((w - crop_w) * (0.5 + 0.4 * np.sin(t / span * np.pi)))
    y = (h - crop_h) // 2
    return cv2.resize(image[y:y + crop_h, x:x + crop_w], (W, H), interpolation=cv2.INTER_AREA)


def approach(image, progress):
    canvas = np.full((H, W, 3), 120, np.uint8)
    scale = 0.45 + 0.5 * progress
    ch = int(H * scale); cw = int(ch * image.shape[1] / image.shape[0])
    person = cv2.resize(image, (cw, ch), interpolation=cv2.INTER_AREA)
    x = (W - cw) // 2
    canvas[H - ch:, max(0, x):max(0, x) + min(cw, W)] = person[:, max(0, -x):max(0, -x) + min(cw, W)]
    return canvas


def frames_hold(seconds=34):
    """Question/answer variant: the couch scene only, so one warning precedes the question."""
    couch = photo(4495)
    for i in range(int(seconds * FPS)):
        yield pan(couch, i / FPS, 12)


def frames():
    empty, couch, chairs, person = photo(6818), photo(4495), photo(13923), photo(3156)
    for i in range(int(38 * FPS)):
        t = i / FPS
        if t < 6:
            yield pan(empty, t, 6)
        elif t < 14:
            yield pan(couch, t - 6, 8)
        elif t < 20:
            yield np.zeros((H, W, 3), np.uint8)
        elif t < 28:
            yield pan(chairs, t - 20, 8)
        else:
            yield approach(person, min(1.0, (t - 28) / 8))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--variant', choices=['scenario', 'couch-hold'], default='scenario')
    args = parser.parse_args()
    args.out = args.out or ROOT / f'data/audit/video/{"obstacle-scenario" if args.variant == "scenario" else "couch-hold"}.y4m'
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, 'wb') as out:
        out.write(f'YUV4MPEG2 W{W} H{H} F{FPS}:1 Ip A1:1 C420jpeg\n'.encode())
        count = 0
        for frame in (frames() if args.variant == 'scenario' else frames_hold()):
            out.write(b'FRAME\n'); out.write(cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420).tobytes()); count += 1
    print(f'{args.out} {count} frames {count / FPS:.0f} s {args.out.stat().st_size / 2**20:.1f} MiB')


if __name__ == '__main__':
    main()
