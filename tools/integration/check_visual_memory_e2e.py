"""Visual memory by appearance, end to end against a RUNNING backend with the real models (2026-11-28).

What it checks (functional, not an accuracy benchmark: the scenes come from the evaluation photos):
1. scenes shown to the camera are stored as keyframes and embedded in the background (coverage reaches 100%);
2. GET /memory/visual finds the right stored view for descriptions in English, French and Arabic, and answers
   nothing for something never shown;
3. GET /memory/similar-to-current finds the stored view of the same kind of thing from a DIFFERENT photo held to the
   camera (image -> image), and /frames/{id}/similar answers without exposing vectors;
4. spoken memory questions ("Did I pass a fire extinguisher?", French, Arabic, and an absent thing) go through
   Whisper -> appearance ranking -> Qwen, which examines the retrieved view; the absent thing gets no false "yes".

Start a backend with a throwaway key (WOL_TEST_KEY, port 8453, same environment as start-worldoutloud.ps1) and
WOL_KEYFRAME_INTERVAL=2 so each scene is stored, then:
  python -m tools.integration.check_visual_memory_e2e
Questions are spoken by local voices (Windows English, Piper French/Arabic). Result: data/audit/visual-memory-e2e.json.
"""
import json
import os
from pathlib import Path
import time

import cv2
import numpy as np

from tools.integration import e2e_ai_improvements as e2e
from tools.integration.benchmark_spoken_latency import windows_voice
from tools.integration.check_language_voice_e2e import ask, piper_question

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data/audit/visual-retrieval'
SCENES = [('red_chair', 'red_chair/6334752.jpg'), ('white_car', 'white_car/65198935.jpg'), ('open_door', 'open_door/150087896.jpg'),
          ('fire_extinguisher', 'fire_extinguisher/67815067.jpg'), ('bicycle', 'bicycle/63379586.jpg'),
          ('plant', 'potted_plant/55021393.jpg'), ('trash_bin', 'trash_bin/89011952.jpg'),
          ('pizza', '../negatives/images/pizza_05.jpg'), ('clock', '../negatives/images/clock_08.jpg')]
NEUTRAL = '../negatives/images/manhole_03.jpg'
TEXT = [('en', 'a red chair', 'red_chair'), ('fr', 'une chaise rouge', 'red_chair'), ('ar', 'كرسي أحمر', 'red_chair'),
        ('en', 'a white car', 'white_car'), ('fr', 'une voiture blanche', 'white_car'), ('ar', 'سيارة بيضاء', 'white_car'),
        ('en', 'a fire extinguisher', 'fire_extinguisher'), ('fr', 'un extincteur', 'fire_extinguisher'), ('ar', 'طفاية حريق', 'fire_extinguisher'),
        ('en', 'an open door', 'open_door'), ('fr', 'un vélo', 'bicycle'), ('ar', 'سلة مهملات', 'trash_bin'),
        ('en', 'a horse', None), ('fr', 'une piscine', None), ('ar', 'حصان', None)]
SIMILAR = [('red_chair/6334757.jpg', 'red_chair'), ('white_car/65199147.jpg', 'white_car'), ('fire_extinguisher/67815068.jpg', 'fire_extinguisher')]
SPOKEN = [('en', 'Did I pass a fire extinguisher?', 'fire_extinguisher'), ('fr', "Est-ce que j'ai vu un vélo ?", 'bicycle'),
          ('ar', 'شفت سيارة بيضاء؟', 'white_car'), ('en', 'Did I see a horse?', None)]


def load(name):
    return e2e.fit(cv2.imread(str((DATA / name).resolve())))


def show(client, image, seconds, rng):
    end = time.time() + seconds
    while time.time() < end:
        started = time.time()
        dx, dy = rng.integers(-5, 6, 2)
        moved = cv2.warpAffine(image, np.float32([[1, 0, dx], [0, 1, dy]]), (image.shape[1], image.shape[0]), borderMode=cv2.BORDER_REFLECT)
        try:
            client.frame(np.clip(moved.astype(np.int16) + rng.normal(0, 2, moved.shape).astype(np.int16), 0, 255).astype(np.uint8))
        except Exception:
            pass
        time.sleep(max(0.05, 0.4 - (time.time() - started)))


def audio(language, text, index):
    if language == 'en':
        path = ROOT / f'data/audit/latency/audio/visual-{index}.wav'
        path.parent.mkdir(parents=True, exist_ok=True)
        windows_voice(text, str(path))
        return path.read_bytes()
    return piper_question(text, language)


def main():
    rng = np.random.default_rng(3)
    client = e2e.Client(os.environ.get('WOL_ORIGIN', 'https://localhost:8453'), os.environ['WOL_TEST_KEY'], 'en')
    report = {'scenes': {}, 'text': [], 'similar': [], 'spoken': []}
    windows = {}
    try:
        for name, path in SCENES:
            started = time.time()
            show(client, load(path), 3.2, rng)
            windows[name] = (started, time.time())
        show(client, load(NEUTRAL), 2.0, rng)
        deadline, status = time.time() + 120, None
        while time.time() < deadline:
            status = client.http.get(f'/sessions/{client.sid}/memory/visual/status', headers=client.auth).json()
            coverage = status['coverage']
            if coverage['stored_views'] and coverage['embedded'] == coverage['stored_views'] and not status['indexer']['running']:
                break
            show(client, load(NEUTRAL), 1.0, rng)   # the camera keeps running; the indexer works between frames
        report['status'] = status
        frames = client.http.get(f'/sessions/{client.sid}/frames', headers=client.auth).json()
        from datetime import datetime
        scene_of = {}
        for row in frames:
            at = datetime.fromisoformat(row['sampled_at'].replace('Z', '+00:00')).timestamp()
            for name, (start, end) in windows.items():
                if start <= at <= end:   # the capture time of the stored frame (exact window, no overlap)
                    scene_of[row['id']] = name
        report['scenes'] = {name: [fid for fid, s in scene_of.items() if s == name] for name in windows}
        for language, text, expected in TEXT:
            started = time.perf_counter()
            reply = client.http.get(f'/sessions/{client.sid}/memory/visual', params={'q': text, 'language': language}, headers=client.auth).json()
            top = reply['results'][0] if reply['results'] else None
            got = scene_of.get(top['frame_id']) if top and reply['answered'] else None
            report['text'].append({'language': language, 'query': text, 'expected': expected, 'got': got,
                                   'similarity': top and top['similarity'], 'answered': reply['answered'],
                                   'ok': got == expected, 'ms': round((time.perf_counter() - started) * 1000)})
        for path, expected in SIMILAR:
            show(client, load(path), 1.2, rng)
            reply = client.http.get(f'/sessions/{client.sid}/memory/similar-to-current', headers=client.auth).json()
            got = scene_of.get(reply['results'][0]['frame_id']) if reply['results'] else None
            report['similar'].append({'camera': path, 'expected': expected, 'got': got, 'ok': got == expected,
                                      'no_vectors': 'vector' not in json.dumps(reply)})
        stored = next(iter(scene_of), None)
        if stored is not None:
            reply = client.http.get(f'/sessions/{client.sid}/frames/{stored}/similar', headers=client.auth)
            report['frame_similar_status'] = reply.status_code
        client.view = (load(NEUTRAL), 'unknown')
        for index, (language, text, expected) in enumerate(SPOKEN):
            result = ask(client, audio(language, text, index), None, 'local')
            final = (result.get('final') or {}).get('response') or {}
            visual = final.get('visual_evidence')
            report['spoken'].append({'language': language, 'question': text, 'expected': expected, 'heard': final.get('question'),
                                     'evidence_mode': final.get('evidence_mode'), 'answer_source': final.get('answer_source'), 'frame_id': final.get('frame_id'),
                                     'retrieved_scene': scene_of.get(final.get('frame_id')), 'visual': visual,
                                     'retrieval_method': final.get('retrieval_method'), 'answer': final.get('answer'),
                                     'error': result.get('error'), 'seconds': result.get('seconds')})
        client.view = None
    finally:
        client.http.delete('/local/session', headers=client.local)
    out = ROOT / 'data/audit/visual-memory-e2e.json'
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'coverage': (report.get('status') or {}).get('coverage'),
                      'text_ok': f"{sum(t['ok'] for t in report['text'])}/{len(report['text'])}",
                      'similar_ok': f"{sum(s['ok'] for s in report['similar'])}/{len(report['similar'])}",
                      'spoken': [(s['question'], s['retrieved_scene'], (s['answer'] or s['error'] or '')[:120]) for s in report['spoken']]},
                     indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
