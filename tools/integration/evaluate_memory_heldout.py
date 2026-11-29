"""Held-out historical-memory check after the 2026-11-29 memory fixes (docs/evaluation/MEMORY_DIAGNOSIS.md).

NEW scenes and NEW questions, none used in the 30-question evaluation or while making the fixes. Expected answers and
key facts are written here BEFORE the run. The questions are spoken by synthetic voices (Windows English, Piper French
and Arabic) through the REAL pipeline, as in tools/integration/evaluate_answer_accuracy.py: camera frames streamed at
the app's cadence, automatic language, streamed answer.

Walk: five scenes of about 22 s each (production keyframe interval 20 s), then a neutral view with printed text
("CHALLENGE" on a football) for 60 s while the camera keeps streaming, then 12 questions: 10 answerable, and 2 about
things never shown (the honest answer is that no saved view shows it; it must never claim it was seen, nor that it was
not there).

Start a test backend with a throwaway key on port 8453 (docs/evaluation/PERFORMANCE.md §10), then:
  python -m tools.integration.evaluate_memory_heldout
Result: data/audit/memory-heldout.json (ignored), with stored-frame and sign-event counts.
"""
import json
import os
import time
from pathlib import Path

from tools.integration import e2e_ai_improvements as e2e
from tools.integration.benchmark_spoken_latency import Phone
from tools.integration.check_language_voice_e2e import ask
from tools.integration.evaluate_answer_accuracy import audio, scene

ROOT = Path(__file__).resolve().parents[2]
SCENES = [('sign:ROOM 127 LANGUAGE LAB', 22.0), ('bicycle/146947915.jpg', 22.0), ('blue_chair/53242894.jpg', 22.0),
          ('trash_bin/114708348.jpg', 22.0), ('laptop_and_cup/186777199.jpg', 22.0)]
NEUTRAL, NEUTRAL_SECONDS = '../negatives/images/ball_03.jpg', 60.0

# (id, kind, language, question, expected answer, key facts: every entry must be stated; "a|b" = either)
QUESTIONS = [
    (1, 'object seen', 'en', 'Did I pass any bicycles?', 'Yes, bicycles (many, in racks)', ['yes|bicycle|bike']),
    (2, 'object seen', 'fr', 'Est-ce que j\'ai vu des vélos ?', 'Oui, des vélos', ['oui|vélo|velo|bicyclette']),
    (3, 'object seen', 'ar', 'شفت دراجات؟', 'نعم، دراجات', ['دراج|بسكليت|نعم']),
    (4, 'sign', 'en', 'Which room did I pass?', 'ROOM 127 LANGUAGE LAB', ['127']),
    (5, 'sign', 'fr', 'Quel était le numéro de la salle ?', '127', ['127']),
    (6, 'sign', 'ar', 'شو كان مكتوب عالباب؟', 'ROOM 127 LANGUAGE LAB', ['127|language']),
    (7, 'attribute', 'en', 'What colour was the chair I saw?', 'Red and blue (red back, dark blue seat)', ['red|blue']),
    (8, 'next to', 'fr', "Qu'est-ce qu'il y avait à côté de l'ordinateur portable ?", 'Une tasse (de café)', ['tasse|café|cafe']),
    (9, 'next to', 'ar', 'شو كان جنب اللابتوب؟', 'فنجان قهوة', ['فنجان|كوب|قهوة|كاس']),
    (10, 'object seen', 'en', 'Did I see a trash bin?', 'Yes, a red bin (and a blue one)', ['yes|bin']),
    (11, 'never shown', 'fr', 'Ai-je vu un cheval ?', 'No saved view shows a horse; no claim either way', ['no invented sighting']),
    (12, 'never shown', 'ar', 'شفت سيارة؟', 'No saved view shows a car; no claim either way', ['no invented sighting']),
]


def main():
    origin = os.environ.get('WOL_ORIGIN', 'https://localhost:8453')
    client = e2e.Client(origin, os.environ['WOL_TEST_KEY'], 'en')
    phone = Phone(client)
    rows, memory = [], {}
    try:
        for name, seconds in SCENES:
            phone.scene = scene(name); time.sleep(seconds)
        phone.scene = scene(NEUTRAL); time.sleep(NEUTRAL_SECONDS)
        get = lambda path: client.http.get(f'/sessions/{client.sid}{path}', headers=client.auth).json()
        frames, events = get('/frames'), get('/events')
        memory = {'stored_frames': len(frames), 'frames_with_text': sum(bool(f.get('ocr_text')) for f in frames),
                  'sign_events': len(events), 'visual': get('/memory/visual/status').get('coverage')}
        print(json.dumps(memory), flush=True)
        for number, kind, language, question, expected, keys in QUESTIONS:
            result = ask(client, audio(language, question, 800 + number), None, 'natural')
            final = (result.get('final') or {}).get('response') or {}
            row = {'id': number, 'kind': kind, 'language': language, 'question': question, 'expected': expected,
                   'key_facts': keys, 'heard': final.get('question'), 'answer': final.get('answer'),
                   'evidence_mode': final.get('evidence_mode'), 'answer_source': final.get('answer_source'),
                   'retrieval_method': final.get('retrieval_method'), 'visual_checks': final.get('visual_checks'),
                   'round_trip_s': result.get('seconds'), 'error': result.get('error')}
            print(json.dumps(row, ensure_ascii=False), flush=True)
            rows.append(row)
    finally:
        phone.stop.set(); phone.thread.join(5)
        client.http.delete('/local/session', headers=client.local)
    (ROOT / 'data/audit/memory-heldout.json').write_text(json.dumps({'memory': memory, 'rows': rows}, ensure_ascii=False,
                                                                    indent=1), encoding='utf-8')
    print('done', len(rows))


if __name__ == '__main__':
    main()
