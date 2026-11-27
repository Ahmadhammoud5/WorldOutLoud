"""Obstacle warnings in the natural voice: how soon is the audio ready after the alert reaches the app?

Against a RUNNING backend (real YOLO26n, awareness, Kokoro). The camera approaches a wall and a closed door (drawn
scenes from evaluate_close_hazards, camera declared forward) at the app's 0.4 s cadence; for every alert in a frame
acknowledgement the app's request is made at once: ``POST /speech {alert_id, voice}``. Reported per alert: time from
receiving the acknowledgement to the WAV being ready (``natural``, and ``piper`` for French as the old server voice),
whether it came from the cache, plus frame round trips. Output: ignored data/audit/warning-voice.json.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

from tools.integration import e2e_ai_improvements as e2e

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--language', default='en')
    parser.add_argument('--voice', default='natural', choices=('natural', 'piper', 'none'))
    args = parser.parse_args()
    from tools.integration.evaluate_close_hazards import approach, closed_door, plain_wall
    e2e.LONG_SIDE = 960
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], args.language)
    rows, frames = [], []
    room = e2e.fit(__import__('cv2').imread(str(ROOT / 'data/audit/coco/000000000139.jpg')))
    try:
        time.sleep(3)   # the natural voice loads in the background when the session starts
        for round_number in range(2):
            for name, scene in (('wall', plain_wall()), ('door', closed_door())):
                for frame, _ in approach(scene, 0.4):
                    ack = client.frame(frame, 'forward')
                    received = time.perf_counter()
                    frames.append(ack.get('latency_ms'))
                    for alert in (ack.get('awareness') or {}).get('alerts', []):
                        row = {'round': round_number, 'scene': name, 'text': alert['text'], 'kind': alert.get('kind')}
                        if args.voice != 'none':
                            reply = client.http.post(f'/sessions/{client.sid}/speech', headers=client.auth,
                                                     json={'alert_id': alert['id'], 'voice': args.voice}, timeout=10)
                            row.update(status=reply.status_code, audio_ready_ms=round((time.perf_counter() - received) * 1000),
                                       voice=reply.headers.get('X-WOL-Speech-Voice'), bytes=len(reply.content))
                        rows.append(row)
                        print(json.dumps(row, ensure_ascii=False), flush=True)
                    time.sleep(max(0.0, 0.4 - (ack.get('latency_ms') or 0) / 1000))
                for _ in range(4):
                    client.frame(room); time.sleep(0.5)
    finally:
        client.http.delete('/local/session', headers=client.local)
    ready = [r['audio_ready_ms'] for r in rows if r.get('status') == 200]
    frame_ms = sorted(v for v in frames if v is not None)
    summary = {'language': args.language, 'voice': args.voice, 'alerts': len(rows),
               'audio_ready_ms': ready and {'median': statistics.median(ready), 'max': max(ready), 'n': len(ready)},
               'failed': sum(1 for r in rows if r.get('status') not in (None, 200)),
               'frame_round_trip_ms': frame_ms and {'median': statistics.median(frame_ms), 'p90': frame_ms[int(0.9 * (len(frame_ms) - 1))]}}
    out = ROOT / f'data/audit/warning-voice-{args.language}-{args.voice}.json'
    out.write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == '__main__':
    main()
