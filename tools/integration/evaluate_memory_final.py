"""Independent historical-memory evaluation (2026-11-29, final), after the memory diagnosis of the fresh evaluation.

NEW scenes and questions (none used before). A realistic walk: eight observations of 12-15 s each, then 40 s on a
manhole cover with stray text, then the questions. Expected answers and key facts are fixed here BEFORE the run.

The walk is run twice with the same scene sequence:
  A. written questions through the audit path (WOL_AUDIT_TEXT_QUESTIONS=1): memory and retrieval without speech;
  B. the same questions spoken by synthetic voices through the complete assistant (Whisper included).

18 answerable questions (6 English, 6 French, 6 Arabic) and 3 about things never shown.
Relative-time questions are scored against the scenes shown within +-15 s of the asked time (recorded per question).

  python -m tools.integration.evaluate_memory_final     (test backend on 8453 started with WOL_AUDIT_TEXT_QUESTIONS=1)
Result: data/audit/memory-final.json (ignored).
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
# (scene, seconds, key facts that name it in en/fr/ar, used for the relative-time questions)
WALK = [('sign:ROOM 118 MATHEMATICS', 15.0, ['118', 'mathemat', 'sign', 'panneau', 'لافتة', 'باب']),
        ('black_car/192636187.jpg', 15.0, ['car', 'voiture', 'سيارة']),
        ('bicycle/151669500.jpg', 12.0, ['bicycle', 'bike', 'vélo', 'velo', 'دراجة', 'بسكليت']),
        ('sign:غرفة ٢١٤ المكتبة', 15.0, ['214', '٢١٤', 'المكتبة', 'sign', 'panneau', 'لافتة', 'باب']),
        ('trash_bin/175351936.jpg', 12.0, ['bin', 'poubelle', 'سلة', 'trash']),
        ('wooden_chair/157784084.jpg', 15.0, ['chair', 'chaise', 'كرسي']),
        ('laptop_and_cup/95306325.jpg', 15.0, ['laptop', 'ordinateur', 'لابتوب', 'حاسوب', 'cup', 'tasse', 'café', 'كوب', 'فنجان', 'قهوة']),
        ('open_door/150087896.jpg', 12.0, ['door', 'porte', 'باب'])]
NEUTRAL, NEUTRAL_SECONDS = '../negatives/images/manhole_03.jpg', 40.0

# (id, kind, language, question, expected, key facts; 'TIME:<seconds>' = scenes around that many seconds before asking)
QUESTIONS = [
    (1, 'relative time', 'en', 'What did I see about a minute ago?', 'The scene shown about 60 s earlier', ['TIME:60']),
    (2, 'object', 'en', 'Did I see a bicycle?', 'Yes, a bicycle', ['yes|bicycle|bike']),
    (3, 'colour', 'en', 'What colour was the car?', 'Red (with black stripes)', ['red']),
    (4, 'sign', 'en', 'What did the mathematics room sign say?', 'ROOM 118 MATHEMATICS', ['118']),
    (5, 'object', 'en', 'Was there a chair?', 'Yes, a wooden chair', ['yes|chair']),
    (6, 'next to', 'en', 'What was next to the laptop?', 'A cup of coffee', ['cup|mug|coffee']),
    (7, 'object', 'fr', "Est-ce que j'ai vu une poubelle ?", 'Oui, une poubelle (jaune)', ['oui|poubelle']),
    (8, 'colour', 'fr', 'De quelle couleur était la poubelle ?', 'Jaune', ['jaune']),
    (9, 'object', 'fr', "Est-ce que j'ai vu une porte ouverte ?", 'Oui, une porte ouverte', ['oui|porte']),
    (10, 'sign', 'fr', 'Quel était le numéro de la salle de mathématiques ?', '118', ['118']),
    (11, 'relative time', 'fr', "Qu'est-ce que j'ai vu il y a environ deux minutes ?", 'The scene shown about 120 s earlier', ['TIME:120']),
    (12, 'colour', 'fr', "De quelle couleur était la voiture que j'ai vue ?", 'Rouge', ['rouge']),
    (13, 'object', 'ar', 'شفت بسكليت؟', 'نعم، دراجة', ['نعم|دراج|بسكليت']),
    (14, 'sign', 'ar', 'شو كان مكتوب على باب المكتبة؟', 'غرفة ٢١٤ المكتبة', ['٢١٤|214']),
    (15, 'colour', 'ar', 'شو لون السيارة اللي شفتها؟', 'أحمر', ['أحمر|احمر|حمراء|حمرا']),
    (16, 'object', 'ar', 'شفت كرسي؟', 'نعم، كرسي خشبي', ['نعم|كرسي']),
    (17, 'next to', 'ar', 'شو كان جنب اللابتوب؟', 'فنجان قهوة', ['فنجان|كوب|قهوة|كأس|كاس']),
    (18, 'relative time', 'ar', 'شو شفت من دقيقة؟', 'The scene shown about 60 s earlier', ['TIME:60']),
    (19, 'never shown', 'en', 'Did I see a dog?', 'No saved view shows a dog; no claim either way', ['no invented sighting']),
    (20, 'never shown', 'fr', "Est-ce que j'ai vu un vélo rouge ?", 'The bicycle seen was not red: no saved view shows a red bicycle', ['no invented sighting']),
    (21, 'never shown', 'ar', 'شفت طفاية حريق؟', 'No saved view shows a fire extinguisher', ['no invented sighting']),
]
SILENCE = audio('en', 'Hello.', 1)


def walk(phone):
    """Show the walk; returns the start time of each scene (seconds since the walk began) and the walk start."""
    started, shown = time.time(), []
    for name, seconds, keys in WALK:
        shown.append((name, round(time.time() - started, 1), keys))
        phone.scene = scene(name); time.sleep(seconds)
    shown.append((NEUTRAL, round(time.time() - started, 1), []))
    phone.scene = scene(NEUTRAL); time.sleep(NEUTRAL_SECONDS)
    return started, shown


def expected_scenes(shown, started, asked, ago):
    """Scenes on screen within +-15 s of (asked - ago)."""
    target = asked - started - ago
    out = []
    for i, (name, start, keys) in enumerate(shown):
        end = shown[i + 1][1] if i + 1 < len(shown) else 1e9
        if start <= target + 15 and end >= target - 15 and keys:
            out.append({'scene': name, 'keys': keys})
    return out


def run(mode):
    client = e2e.Client(os.environ.get('WOL_ORIGIN', 'https://localhost:8453'), os.environ['WOL_TEST_KEY'], 'en')
    phone = Phone(client)
    rows, memory = [], {}
    try:
        started, shown = walk(phone)
        get = lambda path: client.http.get(f'/sessions/{client.sid}{path}', headers=client.auth).json()
        frames = get('/frames')
        memory = {'stored_frames': len(frames), 'frames_with_text': sum(bool(f.get('ocr_text')) for f in frames),
                  'sign_events': len(get('/events')), 'visual': get('/memory/visual/status').get('coverage'),
                  'stored_bytes': sum(int(f.get('size') or 0) for f in frames) or None, 'shown': shown}
        print(json.dumps({'mode': mode, **{k: v for k, v in memory.items() if k != 'shown'}}), flush=True)
        for number, kind, language, question, expected, keys in QUESTIONS:
            asked = time.time()
            if mode == 'written':
                reply = client.http.post(f'/sessions/{client.sid}/assistant/ask', headers=client.auth,
                                         files={'audio': ('q.wav', SILENCE, 'audio/wav')},
                                         data={'mode': 'auto', 'stream': 'false', 'question_text': question}, timeout=180)
                body = reply.json()
                final, seconds = body, round(time.time() - asked, 2)
            else:
                result = ask(client, audio(language, question, 1100 + number), None, 'local')
                final, seconds = (result.get('final') or {}).get('response') or {}, result.get('seconds')
            time_keys = [k for k in keys if k.startswith('TIME:')]
            row = {'id': number, 'mode': mode, 'kind': kind, 'language': language, 'asked': question, 'expected': expected,
                   'key_facts': keys, 'heard': final.get('question'), 'answer': final.get('answer') or final.get('detail'),
                   'evidence_mode': final.get('evidence_mode'), 'answer_source': final.get('answer_source'),
                   'frame_id': final.get('frame_id'), 'retrieval_method': final.get('retrieval_method'),
                   'visual_checks': final.get('visual_checks'), 'seconds': seconds,
                   'time_expected': expected_scenes(shown, started, asked, int(time_keys[0][5:])) if time_keys else None}
            print(json.dumps(row, ensure_ascii=False), flush=True)
            rows.append(row)
    finally:
        phone.stop.set(); phone.thread.join(5)
        client.http.delete('/local/session', headers=client.local)
    return {'memory': memory, 'rows': rows}


def main():
    result = {'written': run('written'), 'spoken': run('spoken')}
    (ROOT / 'data/audit/memory-final.json').write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf-8')
    print('done')


if __name__ == '__main__':
    main()
