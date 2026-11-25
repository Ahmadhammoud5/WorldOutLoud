"""Bottle-label memory end to end against a RUNNING backend, through the phone's HTTP API (2026-11-23).

The iPhone failure: a bottle with readable text was shown to the camera; about a minute later "what was written on
the bottle?" was not answered. This replays that use with REAL models (YOLO26n, privacy, PaddleOCR, Whisper, Qwen,
Piper) and a REAL photo of a labelled bottle (Wikimedia Commons, public domain; data/audit/real-surfaces), sent as
the phone sends it: portrait 540x960 samples at ~2.5/s, full 1280 px while the laptop asks for detail.

  1. still room (3 s); 2. the bottle is raised (motion-blurred, 3 samples) and held (2.4 s), never "saved" by the user;
  3. the camera moves on: a minute of panning across other real scenes (some with their own text: doors, signs);
  4. spoken questions, English (Windows voice WAVs, --voices) and Arabic (Piper), past and present tense, at ~1 min;
  5. more panning, the same questions again at ~5 min; 6. the stored event is checked in PostgreSQL (read-only).
Not a physical iPhone: no Safari, Wi-Fi or real hand movement. Output: ignored data/audit/e2e-bottle-memory.json.
Usage: WOL_TEST_KEY=... python -m tools.integration.e2e_bottle_memory --voices <dir with en_*.wav> [--origin ...]
"""
import argparse
import glob
import json
import os
import time
from pathlib import Path

import cv2
import numpy as np

from tools.integration.e2e_ai_improvements import Client, piper

ROOT = Path(__file__).resolve().parents[2]
BOTTLE = 'data/audit/real-surfaces/bottle_label/114335203.jpg'   # "HOT SPRINGS THERMAL WATER" jug (public domain)
LABEL_WORDS = ('THERMAL', 'SPRINGS', 'WATER', 'ARKANSAS', 'MINERAL')


def portrait(image, size=(540, 960), centre=0.5, zoom=1.0):
    width, height = size
    scale = max(width / image.shape[1], height / image.shape[0]) * zoom
    scaled = cv2.resize(image, (round(image.shape[1] * scale), round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    x = int(np.clip(centre * scaled.shape[1] - width / 2, 0, scaled.shape[1] - width))
    y = (scaled.shape[0] - height) // 2
    return scaled[y:y + height, x:x + width].copy()


def stream(client, frames, report, label, facing='forward'):
    """Upload like the phone: ~2.5 samples/s, full detail (720x1280) while the laptop asks for it."""
    detail = 0
    for make in frames:
        started = time.time()
        frame = make((720, 1280) if detail > 0 else (540, 960))
        ack = client.frame(frame, facing)
        detail = 3 if ack.get('detail_wanted') else max(0, detail - 1)
        report['frames'].append({'phase': label, 'size': f'{frame.shape[1]}x{frame.shape[0]}', 'reason': ack.get('reason'),
                                 'detail_wanted': ack.get('detail_wanted'), 'latency_ms': ack.get('latency_ms'),
                                 'dropped': ack.get('dropped', False)})
        time.sleep(max(0.0, 0.4 - (time.time() - started)))


def scenes():
    photos = [cv2.imread(p) for p in sorted(glob.glob(str(ROOT / 'data/audit/commons/images/*.jpg')))[:60:3]]
    return [p for p in photos if p is not None]


def pan(photos, seconds, start=0):
    """A camera that keeps moving: a slow pan across one scene after another (new views all the time)."""
    count = int(seconds / 0.4)
    return [(lambda size, i=i: portrait(photos[(start + i // 12) % len(photos)], size, centre=0.2 + 0.05 * (i % 12)))
            for i in range(count)]


def stored_events(sid):
    from backend.mira.database import Database
    db = Database()
    try:
        rows = db.connection.execute("SELECT id,kind,text,confidence,details,first_seen,last_seen FROM wol_events "
                                     "WHERE session_id=%s ORDER BY last_seen", (sid,)).fetchall()
        return [{'id': r['id'], 'kind': r['kind'], 'text': r['text'], 'confidence': round(r['confidence'], 3),
                 'carrier': ((r['details'] or {}).get('carrier') or {}).get('label'), 'facts': (r['details'] or {}).get('facts')}
                for r in rows]
    finally:
        db.connection.close()


def ask(client, report, label, audio, hint, started):
    result = client.ask(audio, hint)
    answer = result.get('answer') or ''
    result.update({'label': label, 'minutes_after_bottle': round((time.time() - started) / 60, 1),
                   'label_words_in_answer': [w for w in LABEL_WORDS if w.lower() in answer.lower()]})
    report['questions'].append(result)
    print(label, '|', result.get('heard'), '|', answer[:160], '|', result.get('source'), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--voices', required=True)
    args = parser.parse_args()
    voices = {name: (Path(args.voices) / f'{name}.wav').read_bytes() for name in ('en_past', 'en_present', 'en_read', 'en_label')}
    bottle = cv2.imread(str(ROOT / BOTTLE))
    room = cv2.imread(str(ROOT / 'data/audit/coco/000000000139.jpg'))
    photos = scenes()
    client = Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    report = {'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'bottle_photo': BOTTLE, 'frames': [], 'questions': []}
    stream(client, [lambda size: portrait(room, size)] * 8, report, 'room')

    def raised(size, k):   # the bottle coming up into view: vertical motion blur
        frame = portrait(bottle, size, zoom=1.0 + 0.1 * k)
        kernel = np.zeros((31, 31), np.float32); kernel[:, 15] = 1 / 31
        return cv2.filter2D(frame, -1, kernel)
    jitter = lambda size, i: np.roll(portrait(bottle, size, zoom=1.3), (i % 3) - 1, axis=1)
    stream(client, [lambda size, k=k: raised(size, k) for k in range(3)] + [lambda size, i=i: jitter(size, i) for i in range(6)],
           report, 'bottle')
    shown = time.time()
    client.view = (portrait(room), 'forward')   # what the camera shows while each question is answered
    stream(client, pan(photos, 55), report, 'moving_on')
    report['events_after_1_min'] = stored_events(client.sid)
    print('events after 1 min:', report['events_after_1_min'], flush=True)
    ask(client, report, 'en_past_1min', voices['en_past'], 'en', shown)
    ask(client, report, 'en_present_1min', voices['en_present'], 'en', shown)
    client.set_language('ar')
    ask(client, report, 'ar_past_1min', piper('شو كان مكتوب عالقنينة؟', 'ar'), 'ar', shown)
    ask(client, report, 'ar_present_1min', piper('شو مكتوب على القنينة اللي شفناها؟', 'ar'), 'ar', shown)
    client.set_language('en')
    while time.time() - shown < 290:
        stream(client, pan(photos, 20, start=int(time.time()) % len(photos)), report, 'moving_on')
    ask(client, report, 'en_read_5min', voices['en_read'], 'en', shown)
    ask(client, report, 'en_label_5min', voices['en_label'], 'en', shown)
    client.set_language('ar')
    ask(client, report, 'ar_past_5min', piper('ماذا كان مكتوبًا على الزجاجة؟', 'ar'), 'ar', shown)
    report['events_end'] = stored_events(client.sid)
    phases = {}
    for f in report['frames']:
        p = phases.setdefault(f['phase'], {'frames': 0, 'dropped': 0, 'detail': 0, 'reasons': {}})
        p['frames'] += 1; p['dropped'] += f['dropped']; p['detail'] += f['size'] == '720x1280'
        p['reasons'][f['reason']] = p['reasons'].get(f['reason'], 0) + 1
    report['phases'] = phases
    out = ROOT / 'data/audit/e2e-bottle-memory.json'
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps(phases, indent=1), '\nwritten', out)


if __name__ == '__main__':
    main()
