"""Handheld-walk camera file for Chrome's fake camera, with a ground-truth timeline (2026-11-23).

Why: the iPhone test reported many dropped frames, repeated "my view is blurry" while walking normally, and
no warning when walking up to a wall or a closed door. The earlier scenario videos were 5 frames/s pans of
still photos, without walking motion or motion blur. This video imitates a phone held at chest height by a
walking person:

* 30 frames/s, 1280x720 MJPEG (Chrome plays MJPEG files at 30 frames/s).
* Gait: vertical bob at 1.8 Hz, lateral sway and roll at 0.9 Hz, random hand tremor.
* Motion blur: every frame averages 5 sub-frames across a 1/40 s exposure, so fast turns blur like an
  indoor phone camera.
* Mild sensor noise.
* Approaches are rendered as zoom about the view centre (a frontal surface), 3.0 m to 0.3 m at 0.6 m/s;
  true time to contact = distance / speed.

Scenes: public COCO photos in ignored data/audit, and the drawn wall/door from evaluate_close_hazards.py.
This is a REPEATABLE PRERECORDED-VIDEO input for the real browser + backend + models. It is NOT a
physical-world test: real walls have depth, lighting and parallax that a zoomed photo does not.

Output (ignored): data/audit/video/walk-session.mjpeg and walk-session.json (segments with expected
behaviour). Run: python -m tools.integration.make_walk_video
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from tools.integration.evaluate_close_hazards import closed_door, plain_wall
from tools.integration.evaluate_hazards import COCO, H, HZ, W, canvas
from tools.integration.label_scenes import bottle_scene

ROOT = Path(__file__).resolve().parents[2]
FPS, SUB, EXPOSURE = 30, 5, 1 / 40
BITS, CELL = 13, 10   # frame-number barcode, bottom-left corner: lets the browser harness know which video frame it sent


def stamp(frame, index):
    """13 black/white 10x10 cells (frame index, LSB first) on a grey strip; read back by live_session_replay.mjs."""
    frame[H - 2 * CELL:, :CELL * (BITS + 2)] = 128
    for bit in range(BITS):
        value = 255 if (index >> bit) & 1 else 0
        x = CELL // 2 + bit * CELL
        frame[H - CELL - CELL // 2:H - CELL // 2, x:x + CELL] = value
    return frame
SPEED, START, STOP = 0.6, 3.0, 0.3


def coco(image_id):
    return canvas(cv2.imread(str(COCO / f'{image_id:012d}.jpg')))


def photo(name):
    return canvas(cv2.imread(str(HZ / name)))


class Camera:
    """Hand-held pose at time t: (dx, dy, roll) in pixels/degrees; walking adds gait, standing only tremor."""

    def __init__(self, seed=7, shake=1.0):
        self.rng, self.shake = np.random.default_rng(seed), shake
        # Smooth tremor: random walk sampled once per sub-frame time step, low-pass filtered.
        self.tremor = np.zeros(3)

    def pose(self, t, walking):
        self.tremor = 0.92 * self.tremor + self.rng.normal(0, (0.6, 0.6, 0.08)) * self.shake
        dx, dy, roll = self.tremor
        if walking:
            dy += 0.012 * self.shake * H * np.sin(2 * np.pi * 1.8 * t)
            dx += 0.010 * self.shake * W * np.sin(2 * np.pi * 0.9 * t)
            roll += 1.2 * self.shake * np.sin(2 * np.pi * 0.9 * t + 0.6)
        return dx, dy, roll


def view(image, zoom, dx, dy, roll):
    matrix = cv2.getRotationMatrix2D((W / 2, H / 2), roll, zoom)
    matrix[:, 2] += (dx, dy)
    return cv2.warpAffine(image, matrix, (W, H), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def strip(a, b):
    """Two scenes side by side: turning from a to b slides the view across."""
    return np.concatenate([a, b], axis=1)


class Writer:
    def __init__(self, path, exposure=EXPOSURE, shake=1.0):
        self.out, self.frames, self.segments, self.camera = open(path, 'wb'), 0, [], Camera(shake=shake)
        self.exposure = exposure
        self.noise = np.random.default_rng(11)

    @property
    def t(self):
        return self.frames / FPS

    def frame(self, render, walking):
        """render(time) -> (image, zoom, x_offset_px); averaged over the exposure for motion blur."""
        acc = np.zeros((H, W, 3), np.float32)
        for k in range(SUB):
            s = self.t + (k / (SUB - 1) - 0.5) * self.exposure
            image, zoom, offset = render(s)
            dx, dy, roll = self.camera.pose(s, walking)
            if image.shape[1] > W:                                   # a turn: crop the moving window first
                x = int(np.clip(offset, 0, image.shape[1] - W))
                image = image[:, x:x + W]
            acc += view(image, zoom, dx, dy, roll)
        frame = np.clip(acc / SUB + self.noise.normal(0, 2.0, (H, W, 1)), 0, 255).astype(np.uint8)
        stamp(frame, self.frames)
        self.out.write(cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes())
        self.frames += 1

    def segment(self, kind, label, seconds, render, walking, **extra):
        start = self.t
        for _ in range(int(round(seconds * FPS))):
            self.frame(render, walking)
        self.segments.append({'kind': kind, 'label': label, 'start': round(start, 2), 'end': round(self.t, 2), **extra})

    def stand(self, label, image, seconds, kind='quiet'):
        self.segment(kind, label, seconds, lambda s: (image, 1.0, 0), walking=False)

    def walk_around(self, label, image, seconds):
        """Walking in a room without approaching anything closely (slow zoom up to 1.25, gentle drift)."""
        start = self.t
        self.segment('quiet', label, seconds,
                     lambda s: (image, 1.0 + 0.25 * (s - start) / seconds, 0), walking=True)

    def turn(self, label, a, b, seconds=1.0):
        start, wide = self.t, strip(a, b)
        self.segment('turn', label, seconds, lambda s: (wide, 1.0, W * min(1.0, max(0.0, (s - start) / seconds))), walking=False)

    def approach(self, label, image, hold=1.5):
        start, duration = self.t, (START - STOP) / SPEED
        def render(s):
            distance = max(STOP, START - SPEED * max(0.0, s - start))
            return image, START / distance, 0
        self.segment('hazard', label, duration, render, walking=True,
                     contact_at=round(start + START / SPEED, 2), speed=SPEED, from_m=START, to_m=STOP)
        self.segment('hazard_hold', label, hold, lambda s: (image, START / STOP, 0), walking=False)

    def reading(self, label, image, seconds=4.0):
        """Bringing a held labelled bottle close to read it: not walking, nothing in the way."""
        start = self.t
        self.segment('reading', label, seconds, lambda s: (image, 1.0 + 1.5 * min(1.0, (s - start) / (0.6 * seconds)), 0), walking=False)


def build(path, exposure=EXPOSURE, shake=1.0):
    empty, room, kitchen = coco(6818), coco(4495), coco(802)
    wall, door, real_door, bag = plain_wall(), closed_door(), photo('door/000000466339.jpg'), photo('bag_floor/000000023023.jpg')
    bottle = canvas(bottle_scene())
    w = Writer(path, exposure, shake)
    w.stand('standing still, empty scene', empty, 8)
    w.walk_around('walking, empty scene', empty, 14)
    w.turn('turning to a wall', empty, wall)
    w.stand('facing a wall about 3 m away', wall, 1.0, kind='quiet_far')
    w.approach('plain wall', wall)
    w.turn('turning away from the wall', wall, empty)
    w.stand('standing still', empty, 3)
    w.turn('turning to a closed door', empty, real_door)
    w.stand('facing a closed door about 3 m away', real_door, 1.0, kind='quiet_far')
    w.approach('closed door (photo)', real_door)
    w.turn('turning away from the door', real_door, kitchen)
    w.walk_around('walking in a kitchen', kitchen, 10)
    w.turn('turning to a bag on the floor', kitchen, bag)
    w.approach('bag on the floor', bag)
    w.turn('turning to a room', bag, room)
    w.stand('room with a couch far away', room, 6, kind='quiet_furniture_far')
    w.turn('turning to a bottle', room, bottle)
    w.reading('reading a bottle label held in the hand', bottle, 5)
    w.turn('turning to a drawn closed door', bottle, door)
    w.approach('closed door (drawn)', door)
    w.turn('turning away', door, empty)
    w.stand('standing still, empty scene', empty, 8)
    w.out.close()
    return w


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=None)
    parser.add_argument('--harsh', action='store_true',
                        help='phone-like indoor exposure at 15 frames/s (1/12 s) and 1.6x stronger shake')
    args = parser.parse_args()
    args.out = args.out or ROOT / f"data/audit/video/walk-session{'-harsh' if args.harsh else ''}.mjpeg"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    writer = build(args.out, 1 / 12 if args.harsh else EXPOSURE, 1.6 if args.harsh else 1.0)
    meta = {'fps': FPS, 'width': W, 'height': H, 'barcode': {'bits': BITS, 'cell': CELL}, 'frames': writer.frames, 'seconds': round(writer.t, 2),
            'exposure_s': writer.exposure, 'shake': writer.camera.shake, 'segments': writer.segments}
    args.out.with_suffix('.json').write_text(json.dumps(meta, indent=1), encoding='utf-8')
    print(args.out, writer.frames, 'frames', round(writer.t, 1), 's', round(args.out.stat().st_size / 2**20), 'MiB')


if __name__ == '__main__':
    main()
