"""Plain-wall evaluation on REAL photos (2026-11-23 iPhone failure: no warning walking at a white wall).

Data (local, never committed): the 166 openly licensed Wikimedia Commons corridor/door photos in
data/audit/commons/images, and a CC0 close-up of a white wall (data/audit/real-surfaces, see sources.json).
Plain-surface candidates are chosen by a DIFFERENT measure than the one evaluated (Canny edge density < 0.4%,
portrait windows of 35% or 50% of the photo height, at most one per photo), then labelled by eye (LABELS below).

1. Single views (surface.analyse) at phone sample size (540x960): plain walls/doors, sky, textured and partly plain
   windows, the 166 full corridor photos and blurred/motion-blurred/overexposed copies.
2. Approaches: a 3 s walk-in from the whole photo to its plain window at 2.5 samples/s through the REAL tracker
   (AwarenessTracker.plain_surface, plus the whole-view ExpansionEstimator), with the camera level (pitch 0), the
   tilt unknown (no sensor) and the camera tilted up 50 degrees (a ceiling): when is it warned, if at all?
The zoom of a still photo is not a walk (no parallax, no auto-exposure or focus changes): an upper bound on what
the image alone shows, not an iPhone measurement.

Usage: python -m tools.integration.evaluate_plain_surfaces   -> data/audit/plain-surfaces.json
"""
import glob
import json
from pathlib import Path

import cv2
import numpy as np

from backend.integration.awareness import AwarenessTracker
from backend.integration.motion import ExpansionEstimator
from backend.integration.surface import analyse

ROOT = Path(__file__).resolve().parents[2]
PHONE = (540, 960)
# Manual labels of the candidate windows, in selection order (verified by eye on a contact sheet, 2026-11-23).
LABELS = {'plain': [0, 1, 2, 4, 8, 9, 10, 13, 14, 15, 16, 18, 22, 24], 'sky': [3, 6, 7, 11, 12, 28],
          'textured': [21, 26], 'partial': [5, 17, 19, 20, 23, 25, 27, 29]}
CLOSE_WALL = 'data/audit/real-surfaces/plain_wall/194584207.jpg'
CLOSE_CROPS = [(0, 0, 0.25, 0.6), (0.75, 0.5, 1.0, 1.0), (0.1, 0, 0.4, 0.35)]   # wall only, away from the insect


def candidates():
    found = []
    for name in sorted(glob.glob(str(ROOT / 'data/audit/commons/images/*.jpg'))):
        image = cv2.imread(name)
        height, width = image.shape[:2]
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        edges = cv2.Canny(gray, 40, 120)
        for frac in (0.35, 0.5):
            wh = int(height * frac); ww = int(wh * 9 / 16)
            for y in range(0, height - wh + 1, max(1, wh // 3)):
                for x in range(0, width - ww + 1, max(1, ww // 3)):
                    density = edges[y:y + wh, x:x + ww].mean() / 255
                    if density < 0.004 and gray[y:y + wh, x:x + ww].mean() > 60:
                        found.append((density, name, x, y, ww, wh))
    found.sort()
    seen, picked = set(), []
    for item in found:
        if item[1] not in seen:
            seen.add(item[1]); picked.append(item[1:])
    return picked[:40]


def portrait(image):
    height, width = image.shape[:2]
    crop = min(width, int(height * 9 / 16))
    x = (width - crop) // 2
    return cv2.resize(image[:, x:x + crop], PHONE, interpolation=cv2.INTER_AREA)


def approach(image, window, pitch, steps=8):
    """Zoom from the whole photo (portrait crop around the window) into the window; returns per-step results."""
    x, y, ww, wh = window
    height, width = image.shape[:2]
    start_h = height; start_w = min(width, int(height * 9 / 16))
    cx, cy = x + ww / 2, y + wh / 2
    tracker, expansion = AwarenessTracker(), ExpansionEstimator()
    out = []
    for step in range(steps):
        p = step / (steps - 1)
        h = start_h + (wh - start_h) * p; w = start_w + (ww - start_w) * p
        x0 = int(np.clip(cx - w / 2, 0, width - w)); y0 = int(np.clip(cy - h / 2, 0, height - h))
        frame = cv2.resize(image[y0:y0 + int(h), x0:x0 + int(w)], PHONE, interpolation=cv2.INTER_AREA)
        t = 100 + step * 0.4
        e = expansion.update(frame, t)
        if e.get('reliable') and e.get('scale', 1.0) >= 1.05:
            tracker.expanded_at = t
        view = analyse(frame)
        alerts, state = tracker.plain_surface(t, view, pitch=pitch, forward=True)
        out.append({'t': round(t - 100, 1), 'view': view['view'], 'share': view['plain_share'], 'expansion': e.get('scale'),
                    'reliable': bool(e.get('reliable')), 'state': state, 'alert': bool(alerts)})
    return out


def main():
    picked = candidates()
    report = {'single': {}, 'negatives': {}, 'approach': {}}
    for label, indices in LABELS.items():
        rows = []
        for i in indices:
            name, x, y, ww, wh = picked[i]
            a = analyse(cv2.resize(cv2.imread(name)[y:y + wh, x:x + ww], PHONE, interpolation=cv2.INTER_AREA))
            rows.append({'index': i, 'photo': Path(name).name, 'view': a['view'], 'plain_share': a['plain_share']})
        report['single'][label] = {'plain': sum(r['view'] == 'plain' for r in rows), 'of': len(rows), 'rows': rows}
    wall = cv2.imread(str(ROOT / CLOSE_WALL))
    if wall is not None:
        h, w = wall.shape[:2]
        views = [analyse(cv2.resize(wall[int(a * h):int(c * h), int(b0 * w):int(b1 * w)], PHONE))['view']
                 for b0, a, b1, c in [(c[0], c[1], c[2], c[3]) for c in CLOSE_CROPS]]
        report['single']['close_real_wall'] = {'plain': views.count('plain'), 'of': len(views)}
    variants = {'original': lambda im: im, 'defocus_8px': lambda im: cv2.GaussianBlur(im, (0, 0), 8),
                'defocus_16px': lambda im: cv2.GaussianBlur(im, (0, 0), 16),
                'motion_61px': lambda im: cv2.filter2D(im, -1, np.ones((1, 61)) / 61),
                'overexposed_x3': lambda im: np.clip(im.astype(np.float32) * 3, 0, 255).astype(np.uint8)}
    photos = [portrait(cv2.imread(n)) for n in sorted(glob.glob(str(ROOT / 'data/audit/commons/images/*.jpg')))]
    for name, make in variants.items():
        views = [analyse(make(p))['view'] for p in photos]
        report['negatives'][name] = {'plain': views.count('plain'), 'overexposed': views.count('overexposed'), 'of': len(views)}
    for pitch_name, pitch in (('level', 0.0), ('no_tilt_reading', None), ('tilted_up_50', 50.0)):
        runs = []
        for i in LABELS['plain']:
            name, x, y, ww, wh = picked[i]
            steps = approach(cv2.imread(name), (x, y, ww, wh), pitch)
            first_plain = next((s['t'] for s in steps if s['view'] == 'plain'), None)
            warned = next((s['t'] for s in steps if s['alert']), None)
            runs.append({'index': i, 'first_plain_s': first_plain, 'warned_s': warned, 'states': [s['state'] for s in steps],
                         'expansion_reliable_frames': sum(s['reliable'] for s in steps)})
        report['approach'][pitch_name] = {'warned': sum(r['warned_s'] is not None for r in runs), 'of': len(runs), 'runs': runs}
    out = ROOT / 'data/audit/plain-surfaces.json'
    out.write_text(json.dumps(report, indent=1), encoding='utf-8')
    for label, value in report['single'].items():
        print(f"single {label}: plain {value['plain']}/{value['of']}")
    for name, value in report['negatives'].items():
        print(f"166 corridor photos, {name}: plain {value['plain']}, overexposed {value['overexposed']}")
    for name, value in report['approach'].items():
        delays = [r['warned_s'] - r['first_plain_s'] for r in value['runs'] if r['warned_s'] is not None]
        print(f"approach, camera {name}: warned {value['warned']}/{value['of']}"
              + (f", {min(delays):.1f}-{max(delays):.1f} s after the view became plain" if delays else ''))
    print('written', out)


if __name__ == '__main__':
    main()
