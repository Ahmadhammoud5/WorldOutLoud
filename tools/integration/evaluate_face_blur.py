"""Is the privacy blur protective, and what does it cost? (real YuNet + YOLO26n-pose, WIDER FACE validation)

For each image the production redactor (``FaceRedactor.redact``) is run, then:

* **re-detection**: YuNet is run again on the REDACTED image at a low threshold (0.3). A face it still finds
  inside a masked region means facial structure survived. The same check is run on the old solid-grey masks
  (same regions) for comparison. This is a structural proxy only: no face recognition is run, by design.
* **residual detail**: fine detail (image minus its own Gaussian-smoothed copy, sigma 2) left inside each
  masked region of annotated faces >= 32 px, relative to the original.
* **time**: the masking step alone (blur vs solid fill), per frame.

WIDER FACE (CC BY-NC-ND) stays in ignored data/audit/wider; only numbers are written, to ignored
data/audit/face-blur.json. ``--samples N`` also writes N side-by-side images for a person to look at
(ignored data/audit/face-blur-samples/), never committed.
"""
import argparse
import json
from pathlib import Path
import random
import statistics
import time

import cv2
import numpy as np

from backend.integration import privacy

ROOT = Path(__file__).resolve().parents[2]
WIDER = ROOT / 'data/audit/wider'


def annotations(limit, seed):
    lines = (WIDER / 'wider_face_split/wider_face_val_bbx_gt.txt').read_text().splitlines()
    items, i = [], 0
    while i < len(lines):
        name, count = lines[i], int(lines[i + 1])
        boxes = [list(map(int, row.split()[:4])) for row in lines[i + 2:i + 2 + max(count, 1)]] if count else []
        items.append((name, [b for b in boxes if b[2] > 0 and b[3] > 0]))
        i += 2 + max(count, 1)
    random.Random(seed).shuffle(items)
    return items[:limit]


def detail(image):
    image = image.astype(np.float32)
    return image - cv2.GaussianBlur(image, (0, 0), 2.0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=int, default=300)
    parser.add_argument('--samples', type=int, default=0)
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--cells", type=int, default=privacy.BLUR_CELLS)
    args = parser.parse_args()
    redactor = privacy.FaceRedactor()
    check = cv2.FaceDetectorYN.create(str(privacy.YUNET_PATH), '', (320, 320), 0.3, 0.3, 5000)
    rows = {'blur': {'regions': 0, 'redetected': 0}, 'solid': {'regions': 0, 'redetected': 0}}
    blur_ms, solid_ms, residual, frames = [], [], [], []
    samples = ROOT / 'data/audit/face-blur-samples'
    for index, (name, faces) in enumerate(annotations(args.images, args.seed)):
        image = cv2.imread(str(WIDER / 'WIDER_val/images' / name))
        if image is None:
            continue
        started = time.perf_counter()
        result = redactor.redact(image)
        frames.append((time.perf_counter() - started) * 1000)
        boxes = [region[:4] for region in result.regions]
        solid = image.copy()
        started = time.perf_counter()
        for x1, y1, x2, y2 in boxes:
            solid[y1:y2, x1:x2] = privacy.MASK_COLOUR
        solid_ms.append((time.perf_counter() - started) * 1000)
        blurred = image.copy()
        started = time.perf_counter()
        privacy.blur_regions(blurred, boxes, cells=args.cells)
        blur_ms.append((time.perf_counter() - started) * 1000)
        if args.cells == privacy.BLUR_CELLS:
            assert np.array_equal(blurred, result.image)   # the timed copy is exactly the production output
        result.image = blurred
        for label, redacted in (('blur', result.image), ('solid', solid)):
            h, w = redacted.shape[:2]
            scale = min(1.0, privacy.YUNET_MAX_SIDE / max(w, h))
            small = redacted if scale == 1 else cv2.resize(redacted, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
            check.setInputSize((small.shape[1], small.shape[0]))
            _, found = check.detect(small)
            centres = [((r[0] + r[2] / 2) / scale, (r[1] + r[3] / 2) / scale) for r in (found if found is not None else [])]
            rows[label]['regions'] += len(boxes)
            rows[label]['redetected'] += sum(any(x1 <= cx <= x2 and y1 <= cy <= y2 for cx, cy in centres) for x1, y1, x2, y2 in boxes)
        before, after = detail(image), detail(result.image)
        for x, y, fw, fh in faces:
            if fh < 32:
                continue
            inside = any(x1 <= x and y1 <= y and x + fw <= x2 and y + fh <= y2 for x1, y1, x2, y2 in boxes)
            if inside:
                o, b = before[y:y + fh, x:x + fw], after[y:y + fh, x:x + fw]
                residual.append(float(b.std() / max(o.std(), 1e-3)))
        if index < args.samples and boxes:
            samples.mkdir(parents=True, exist_ok=True)
            cv2.imwrite(str(samples / f'{index:03d}.jpg'), np.hstack([solid, result.image]), [cv2.IMWRITE_JPEG_QUALITY, 85])

    def stats(values):
        values = sorted(values)
        return {'median': round(statistics.median(values), 2), 'p95': round(values[int(0.95 * (len(values) - 1))], 2),
                'max': round(values[-1], 2), 'n': len(values)}
    report = {'images': len(frames), 'redetected_inside_masks': rows,
              'residual_detail_ratio_faces_ge_32px': stats(residual),
              'mask_ms': {'blur': stats(blur_ms), 'solid': stats(solid_ms)}, 'redact_total_ms': stats(frames)}
    out = ROOT / 'data/audit/face-blur.json'
    out.write_text(json.dumps(report, indent=1), encoding='utf-8')
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
