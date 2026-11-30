"""Historical questions minutes after the observation, end to end against a RUNNING backend (real models, 2026-11-28).

Timeline in real time: a red chair, a door with a rendered sign "ROOM 204 COMPUTER LAB", a fire extinguisher and a
bottle on a table are shown to the camera (a few seconds each), then the camera looks at a neutral manhole cover for
about two minutes. Then spoken questions in English, French and Lebanese Arabic ask about what was seen "two minutes
ago", the room number, the sign, where the bottle was, something never shown, and the current view.

Checks: the answer used the right stored view (or the sign memory), never the current view for a history question,
honest "no saved view" for the absent thing, and the answer text names what was asked. Functional check with public
photos, a rendered sign and synthetic voices (Windows English, Piper French/Arabic): not a real walk.

Start a backend with a throwaway key (WOL_TEST_KEY, port 8453) and WOL_KEYFRAME_INTERVAL=2, then:
  python -m tools.integration.check_memory_recall_e2e [--wait 120]
Result: data/audit/memory-recall-e2e.json (ignored).
"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import time

import numpy as np

from tools.integration import e2e_ai_improvements as e2e
from tools.integration.check_language_voice_e2e import ask
from tools.integration.check_visual_memory_e2e import audio, load, show
from tools.integration.evaluate_arabic_ocr import render
from tools.integration.evaluate_memory import photo, with_sign

ROOT = Path(__file__).resolve().parents[2]
NEUTRAL = '../negatives/images/manhole_03.jpg'
# (language, question, expected: scene name | 'sign' | 'absent' | 'current', words the answer should contain (any))
QUESTIONS = [
    ('en', 'Did I pass a chair two minutes ago?', 'chair', ('chair',)),
    ('en', 'What was the room number on the door?', 'sign', ('204',)),
    ('en', 'Where did I see the bottle?', 'bottle', ('bottle', 'table')),
    ('en', 'Did I see a horse two minutes ago?', 'absent', ()),
    ('fr', "Est-ce que j'ai vu un extincteur il y a deux minutes ?", 'extinguisher', ('extincteur',)),
    ('fr', 'Quel était le numéro de la salle ?', 'sign', ('204',)),
    ('ar', 'مرقت حد كرسي قبل دقيقتين؟', 'chair', ('كرسي',)),
    ('ar', 'شو كان رقم الغرفة اللي مرقت حدها؟', 'sign', ('204', '٢٠٤')),
    ('ar', 'شو كان مكتوب عاللافتة من شوي؟', 'sign', ('ROOM', '204', 'COMPUTER', 'غرفة')),
    ('en', 'What is in front of me?', 'current', ()),
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--wait', type=float, default=120.0, help='seconds of neutral view before the questions')
    args = parser.parse_args()
    rng = np.random.default_rng(5)
    door = with_sign(photo('014'), render(['ROOM 204 COMPUTER LAB'])[0])
    scenes = [('chair', load('red_chair/6334752.jpg'), 4.0), ('door_sign', e2e.fit(door), 8.0),
              ('extinguisher', load('fire_extinguisher/67815067.jpg'), 4.0), ('bottle', load('bottle_on_table/24902154.jpg'), 4.0)]
    client = e2e.Client(os.environ.get('WOL_ORIGIN', 'https://localhost:8453'), os.environ['WOL_TEST_KEY'], 'en')
    windows, report = {}, {'questions': []}
    try:
        for name, image, seconds in scenes:
            started = time.time()
            show(client, image, seconds, rng)
            windows[name] = (started, time.time())
        neutral = load(NEUTRAL)
        end = time.time() + args.wait
        while time.time() < end:
            show(client, neutral, 2.0, rng)
        frames = client.http.get(f'/sessions/{client.sid}/frames', headers=client.auth).json()
        scene_of = {}
        for row in frames:
            at = datetime.fromisoformat(row['sampled_at'].replace('Z', '+00:00')).timestamp()
            for name, (start, stop) in windows.items():
                if start <= at <= stop:
                    scene_of[row['id']] = name
        report['stored'] = {name: [f for f, s in scene_of.items() if s == name] for name in windows}
        report['events'] = [e['text'] for e in client.http.get(f'/sessions/{client.sid}/events', headers=client.auth).json()]
        status = client.http.get(f'/sessions/{client.sid}/memory/visual/status', headers=client.auth)
        report['image_embeddings'] = status.json().get('coverage') if status.status_code == 200 else None
        import threading
        streaming = threading.Event()

        def camera():   # the phone keeps streaming while questions are synthesized and answered
            while not streaming.is_set():
                show(client, neutral, 0.8, rng)
        sender = threading.Thread(target=camera, daemon=True)
        sender.start()
        for index, (language, question, expected, words) in enumerate(QUESTIONS):
            result = ask(client, audio(language, question, 100 + index), None, 'local')
            final = (result.get('final') or {}).get('response') or {}
            answer = final.get('answer') or ''
            mode, source = final.get('evidence_mode'), final.get('answer_source')
            scene = scene_of.get(final.get('frame_id'))
            if expected == 'sign':
                ok = source == 'memory' and any(w in answer for w in words)
            elif expected == 'absent':
                ok = source == 'memory_no_matching_view' or (mode == 'historical' and not answer.lower().startswith('yes'))
            elif expected == 'current':
                ok = mode == 'current'
            else:
                ok = scene == expected and any(w in answer.lower() for w in words)
            report['questions'].append({'language': language, 'question': question, 'heard': final.get('question'),
                                        'expected': expected, 'evidence_mode': mode, 'answer_source': source,
                                        'retrieved_scene': scene, 'retrieval_method': final.get('retrieval_method'),
                                        'answer': answer, 'ok': ok, 'error': result.get('error'), 'seconds': result.get('seconds')})
            print(json.dumps(report['questions'][-1], ensure_ascii=False), flush=True)
        streaming.set(); sender.join(5)
    finally:
        client.http.delete('/local/session', headers=client.local)
    out = ROOT / 'data/audit/memory-recall-e2e.json'
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding='utf-8')
    print(json.dumps({'ok': f"{sum(q['ok'] for q in report['questions'])}/{len(report['questions'])}",
                      'stored': {k: len(v) for k, v in report['stored'].items()}, 'events': report['events'],
                      'image_embeddings': report['image_embeddings']}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
