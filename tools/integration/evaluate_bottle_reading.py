"""Reading bottle labels from phone-sized frames: whole-frame OCR (before) vs the enlarged object region (after).

REAL photos (openly licensed, Wikimedia Commons; data/audit/real-surfaces/bottle_label + sources.json, never
committed): printed labels on a jug and a baby bottle, two water bottles photographed with a phone next to a printed
"No smoking" notice (which must NOT be attributed to the bottles), an embossed glass bottle and a label-free bottle.
Each photo is cut to a portrait phone frame around the detected bottle at the live sample size (540x960) and at the
full-detail size (720x1280). Real models: YOLO26n (bottle box, as in the live path) and PaddleOCR (the project's
separate OCR environment). Reported per photo: what was read (events.sign_text: the text memory would store), the
object it was attributed to (events.carrier_of) and OCR time.

Usage: python -m tools.integration.evaluate_bottle_reading   -> data/audit/bottle-reading.json
"""
import glob
import json
import time
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]


def phone_frame(image, centre_x, size):
    """Scale to cover a portrait frame of ``size`` and cut it around ``centre_x`` (0..1 of the photo width)."""
    width, height = size
    scale = max(width / image.shape[1], height / image.shape[0])
    scaled = cv2.resize(image, (round(image.shape[1] * scale), round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    x = int(np.clip(centre_x * scaled.shape[1] - width / 2, 0, scaled.shape[1] - width))
    y = (scaled.shape[0] - height) // 2
    return scaled[y:y + height, x:x + width].copy()


def main():
    from ultralytics import YOLO
    from backend.integration.events import carrier_of, sign_text
    from backend.integration.ocr_bridge import ProcessOCRExtractor
    from backend.integration.service import SessionWorker, run_ocr
    from backend.mira.detectors import Detection
    sources = json.loads((ROOT / 'data/audit/real-surfaces/sources.json').read_text(encoding='utf-8'))
    detector = YOLO(str(ROOT / 'yolo26n.pt'))
    extractor = ProcessOCRExtractor(str(ROOT / '.venv-ocr/Scripts/python.exe'), 'en')

    def detect(frame):
        result = detector.predict(frame, conf=0.25, device='cpu', verbose=False)[0]
        return [Detection(result.names[int(b.cls.item())], float(b.conf.item()), b.xyxy[0].cpu().tolist()) for b in result.boxes]

    rows = []
    for path in sorted(glob.glob(str(ROOT / 'data/audit/real-surfaces/bottle_label/*.jpg'))):
        name = 'bottle_label/' + Path(path).name
        image = cv2.imread(path)
        found = [d for d in detect(image) if d.label == 'bottle']
        centre = 0.5 if not found else (lambda b: (b[0] + b[2]) / 2 / image.shape[1])(max(found, key=lambda d: d.confidence).box)
        row = {'photo': name, 'title': sources.get(name, {}).get('title', '')[:90], 'licence': sources.get(name, {}).get('licence')}
        for size_name, size in (('960', (540, 960)), ('1280', (720, 1280))):
            frame = phone_frame(image, centre, size)
            detections = detect(frame)
            target = SessionWorker.readable_target(detections, frame.shape)
            for mode in ('whole_frame', 'object_region'):
                crop = None
                if mode == 'object_region':
                    if target is None:
                        row[f'{mode}_{size_name}'] = {'read': None, 'note': 'no readable object detected'}
                        continue
                    x1, y1, x2, y2 = target.box
                    crop = (x1 - 0.15 * (x2 - x1), y1 - 0.1 * (y2 - y1), x2 + 0.15 * (x2 - x1), y2 + 0.1 * (y2 - y1))
                started = time.perf_counter()
                text, evidence, extras = run_ocr(extractor, frame, None, None, detections, crop)
                seconds = time.perf_counter() - started
                sign, confidence, lines = sign_text(evidence)
                objects = [(d.label, d.confidence, tuple(d.box), 'yolo26n') for d in detections]
                carrier = carrier_of(lines, objects, (frame.shape[1], frame.shape[0])) if sign else None
                row[f'{mode}_{size_name}'] = {'read': sign or None, 'confidence': round(confidence, 3) if sign else None,
                                              'carrier': (carrier or {}).get('label'), 'seconds': round(seconds, 2),
                                              'target': None if target is None else target.label}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False))
    extractor.close()
    out = ROOT / 'data/audit/bottle-reading.json'
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding='utf-8')
    print('written', out)


if __name__ == '__main__':
    main()
