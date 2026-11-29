"""Face blur end to end through a RUNNING backend: real YuNet + pose, the real frame API and PostgreSQL.

Public WIDER FACE validation photos (ignored data/audit/wider; single faces, several faces, faces at the frame edge
and small faces) are uploaded as camera frames, then every copy the backend hands out is checked against the
original: the preview returned with the acknowledgement and, when the frame was stored, the bytes served by
``/frames/{id}/image``. A masked region counts as protected when its fine detail is gone (the image minus its own
sigma-2 smoothing keeps < 25% of the original's spread there) and what is left does not follow the original detail.
Nothing is written except ignored data/audit/blur-e2e.json. Needs WOL_TEST_KEY (docs/evaluation/PERFORMANCE.md §10).
"""
import argparse
import base64
import json
import os
from pathlib import Path
import time

import cv2
import numpy as np

from tools.integration import e2e_ai_improvements as e2e
from tools.integration.evaluate_face_blur import WIDER, annotations

ROOT = Path(__file__).resolve().parents[2]


def detail(image):
    image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return image - cv2.GaussianBlur(image, (0, 0), 2.0)


def protected(copy, original, box):
    """(protected?, remaining detail ratio, correlation) for a normalized box of ``copy`` vs ``original``."""
    h, w = copy.shape[:2]
    reference = cv2.resize(original, (w, h), interpolation=cv2.INTER_AREA)
    x1, y1, x2, y2 = int(box[0] * w) + 1, int(box[1] * h) + 1, int(box[2] * w) - 1, int(box[3] * h) - 1
    if x2 - x1 < 6 or y2 - y1 < 6:
        return None
    left, before = detail(copy)[y1:y2, x1:x2], detail(reference)[y1:y2, x1:x2]
    if before.std() < 4:
        return None   # nothing to remove (already smooth at this size)
    ratio = float(left.std() / before.std())
    correlation = float(abs(np.corrcoef(left.ravel(), before.ravel())[0, 1])) if left.std() > 0 else 0.0
    return ratio < 0.25 and correlation < 0.3, round(ratio, 3), round(correlation, 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--images', type=int, default=40)
    args = parser.parse_args()
    e2e.LONG_SIDE = 960
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    rows, timings = [], []
    try:
        for name, faces in annotations(args.images, 23):
            image = e2e.fit(cv2.imread(str(WIDER / 'WIDER_val/images' / name)))
            for _ in range(2):   # the second upload is usually the one stored (new scene)
                ack = client.frame(image)
                time.sleep(0.45)
            privacy = ack.get('privacy') or {}
            timings.append((ack.get('timings_ms') or {}).get('total'))
            copies = {}
            if ack.get('preview'):
                copies['preview'] = cv2.imdecode(np.frombuffer(base64.b64decode(ack['preview']), np.uint8), cv2.IMREAD_COLOR)
            if ack.get('stored') and ack.get('id'):
                served = client.http.get(f"/sessions/{client.sid}/frames/{ack['id']}/image", headers=client.auth)
                if served.status_code == 200:
                    copies['stored'] = cv2.imdecode(np.frombuffer(served.content, np.uint8), cv2.IMREAD_COLOR)
            for kind, copy in copies.items():
                for box in privacy.get('boxes') or []:
                    result = protected(copy, image, box)
                    if result is not None:
                        rows.append({'image': name.split('/')[0], 'copy': kind, 'protected': result[0], 'detail_left': result[1],
                                     'height_px': round((box[3] - box[1]) * copy.shape[0]),
                                     'correlation': result[2], 'edge': min(box[0], box[1], 1 - box[2], 1 - box[3]) < 0.02,
                                     'faces_in_frame': privacy.get('regions')})
    finally:
        client.http.delete('/local/session', headers=client.local)
    by = lambda rows: f"{sum(r['protected'] for r in rows)}/{len(rows)}"
    # Below ~24 px in the checked copy the 4 cell averages are as large as the sigma-2 detail filter itself, so the
    # check cannot tell blur from face there (and such faces are not identifiable): reported separately.
    sized = [r for r in rows if r['height_px'] >= 24]
    report = {'regions_checked': len(rows), 'protected': by(rows), 'protected_ge_24px': by(sized),
              'protected_lt_24px': by([r for r in rows if r['height_px'] < 24]),
              'preview': by([r for r in rows if r['copy'] == 'preview']), 'stored': by([r for r in rows if r['copy'] == 'stored']),
              'at_frame_edge_ge_24px': by([r for r in sized if r['edge']]),
              'several_faces_ge_24px': by([r for r in sized if (r['faces_in_frame'] or 0) > 1]),
              'worst': sorted(rows, key=lambda r: -r['detail_left'])[:5],
              'server_ms_per_frame_median': float(np.median([t for t in timings if t is not None]))}
    (ROOT / 'data/audit/blur-e2e.json').write_text(json.dumps({**report, 'rows': rows}, indent=1), encoding='utf-8')
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
