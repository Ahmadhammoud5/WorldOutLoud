"""Arabic answers and the natural voice, end to end through a RUNNING backend (real Whisper, Qwen, Piper, Kokoro).

Scenarios (one session, as the phone/web app sends them): an English question with the natural laptop voice and with
the device voice (latency compared); Lebanese questions in AUTOMATIC mode (no language hint: the 2026-11-26 bug) and
with Arabic selected; a multi-sentence Arabic description; an Arabic question about an English bottle label, then the
same label remembered after switching EN -> AR -> EN -> AR. For every answer the text, each streamed sentence and the
returned audio are checked: the audio is transcribed back by Whisper on the CPU and must be in the answer language.
Questions are spoken by local voices (Piper Arabic, Windows English); images are public COCO photos and a drawn
bottle. Output: ignored data/audit/language-voice-e2e.json. Needs WOL_TEST_KEY (docs/evaluation/PERFORMANCE.md §10).
"""
import argparse
import base64
import json
import os
from pathlib import Path
import time

import cv2

from backend.integration.language import script_language
from tools.integration import e2e_ai_improvements as e2e
from tools.integration.benchmark_spoken_latency import Phone, question_audio

ROOT = Path(__file__).resolve().parents[2]


def piper_question(text, language='ar'):
    from io import BytesIO
    import wave
    import numpy as np
    data = e2e.piper(text, language)
    with wave.open(BytesIO(data)) as source:
        rate, samples = source.getframerate(), np.frombuffer(source.readframes(source.getnframes()), np.int16)
    body = np.concatenate([np.zeros(int(0.3 * rate), np.int16), samples, np.zeros(int(1.0 * rate), np.int16)])
    out = BytesIO()
    with wave.open(out, 'wb') as target:
        target.setnchannels(1); target.setsampwidth(2); target.setframerate(rate); target.writeframes(body.tobytes())
    return out.getvalue()


class Checker:
    def __init__(self):
        from faster_whisper import WhisperModel
        self.whisper = WhisperModel(str(ROOT / 'models/whisper-small'), device='cpu', compute_type='int8')

    def heard(self, wav):
        from backend.speech.transcriber import decode_audio
        segments, info = self.whisper.transcribe(decode_audio(wav), beam_size=1, temperature=0.0)
        return ' '.join(s.text.strip() for s in segments), info.language


def ask(client, audio, hint, speech):
    started = time.time()
    data = {'mode': 'auto', 'stream': 'true', 'speech': speech}
    if hint:
        data['language_hint'] = hint
    reply = client.http.post(f'/sessions/{client.sid}/assistant/ask', headers=client.auth,
                             files={'audio': ('q.wav', audio, 'audio/wav')}, data=data, timeout=180)
    phrases, final, first = [], None, None
    for raw in reply.text.splitlines():
        if not raw.strip():
            continue
        event = json.loads(raw)
        if event.get('type') == 'phrase':
            first = first if first is not None else event
            phrases.append(event)
        elif event.get('type') == 'answer':
            final = event
        elif event.get('type') == 'error':
            return {'error': event.get('detail'), 'status': event.get('status')}
    if final is None:
        return {'error': reply.text[:300], 'status': reply.status_code}
    return {'phrases': phrases, 'final': final, 'seconds': round(time.time() - started, 2)}


def check(checker, name, result, expected, quoted=()):
    if 'error' in result:
        row = {'scenario': name, 'ok': False, 'error': result}
        print(json.dumps(row, ensure_ascii=False), flush=True)
        return row
    response = result['final']['response']
    answer = response['answer']
    audios = [p['audio'] for p in result['phrases'] if p.get('audio')] + ([result['final']['audio']] if result['final'].get('audio') else [])
    audio_checks = []
    for audio in audios:
        text, language = checker.heard(base64.b64decode(audio))
        audio_checks.append({'whisper_language': language, 'heard': text[:120]})
    phrase_scripts = [script_language(p['text'], quoted) for p in result['phrases']]
    row = {'scenario': name, 'expected': expected, 'heard_question': response.get('question'),
           'question_language': response.get('question_language'), 'answer_language': response.get('language'),
           'answer': answer, 'answer_script': script_language(answer, quoted), 'phrases': [p['text'] for p in result['phrases']],
           'phrase_scripts': phrase_scripts, 'phrase_tags': [p.get('language') for p in result['phrases']],
           'correction': response.get('answer_language_correction'), 'speech_model': response.get('speech_model'),
           'audio': audio_checks, 'first_phrase_s': result['final'].get('first_phrase_seconds'), 'total_s': result['seconds']}
    ok_text = row['answer_language'] == expected and row['answer_script'] in (expected, 'none') + (('latin',) if expected != 'ar' else ())
    ok_phrases = all(s in (expected, 'none') + (('latin',) if expected != 'ar' else ()) for s in phrase_scripts)
    ok_audio = all(a['whisper_language'] == expected for a in audio_checks)
    row['ok'] = ok_text and ok_phrases and ok_audio
    print(json.dumps({k: row[k] for k in ('scenario', 'ok', 'heard_question', 'answer_language', 'answer', 'phrase_scripts', 'audio',
                                          'correction', 'first_phrase_s', 'total_s')}, ensure_ascii=False), flush=True)
    return row


def french(args):
    """French questions -> French answers: selected French and automatic mode (English session: the reported case),
    after English questions, EN -> FR -> AR -> FR, an English bottle label, a multi-sentence description."""
    from tools.integration.label_scenes import bottle_scene
    e2e.LONG_SIDE = 960
    scenes = {n: e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in (139, 4495, 802, 632)}
    bottle = e2e.fit(bottle_scene())
    english_front, _ = question_audio('en', ['What is in front of me?'], [], 0)
    english_describe, _ = question_audio('en', ['Describe what is around me.'], [], 4)
    fr = {text: piper_question(text, 'fr') for text in ("Qu'est-ce qu'il y a devant moi ?", 'Il y a quoi devant moi ?',
                                                       "Décris ce qui m'entoure en détail.", "Qu'est-ce qui est écrit sur la bouteille ?",
                                                       'Où est la chaise ?')}
    arabic = piper_question('شو في قدامي؟')
    checker = Checker()
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    phone, rows = Phone(client), []
    label = ['NATURAL MINERAL WATER', 'MINERAL WATER', 'Water']

    def view(image, wait=2.5):
        phone.scene = image; time.sleep(wait)
    try:
        # The reported case: English session, automatic detection (no hint), several English questions first.
        view(scenes[139]); rows.append(check(checker, 'en (English session)', ask(client, english_front, None, 'natural'), 'en'))
        view(scenes[4495]); rows.append(check(checker, 'en description', ask(client, english_describe, None, 'natural'), 'en'))
        view(scenes[139]); rows.append(check(checker, 'fr question, English session, automatic', ask(client, fr["Qu'est-ce qu'il y a devant moi ?"], None, 'natural'), 'fr'))
        view(scenes[802]); rows.append(check(checker, 'fr again, automatic', ask(client, fr['Il y a quoi devant moi ?'], None, 'natural'), 'fr'))
        # French selected in Settings (hint), multiple questions, a multi-sentence streamed description.
        print('switch', client.set_language('fr'), flush=True)
        view(scenes[632]); rows.append(check(checker, 'fr selected', ask(client, fr["Qu'est-ce qu'il y a devant moi ?"], 'fr', 'natural'), 'fr'))
        view(scenes[4495]); rows.append(check(checker, 'fr selected: description', ask(client, fr["Décris ce qui m'entoure en détail."], 'fr', 'natural'), 'fr'))
        view(scenes[802]); rows.append(check(checker, 'fr selected: where', ask(client, fr['Où est la chaise ?'], 'fr', 'natural'), 'fr'))
        # English bottle label, French question.
        for _ in range(3):
            view(bottle, 0.8)
        rows.append(check(checker, 'fr about an English bottle label', ask(client, fr["Qu'est-ce qui est écrit sur la bouteille ?"], 'fr', 'natural'), 'fr', quoted=label))
        # FR -> AR -> FR.
        print('switch', client.set_language('ar'), flush=True)
        view(scenes[139]); rows.append(check(checker, 'ar after French', ask(client, arabic, 'ar', 'piper'), 'ar'))
        print('switch', client.set_language('fr'), flush=True)
        view(scenes[632]); rows.append(check(checker, 'fr after Arabic, automatic', ask(client, fr["Qu'est-ce qu'il y a devant moi ?"], None, 'natural'), 'fr'))
    finally:
        phone.stop.set(); phone.thread.join(5)
        client.http.delete('/local/session', headers=client.local)
    summary = {'answers': len(rows), 'all_checks_ok': sum(r['ok'] for r in rows), 'failed': [r['scenario'] for r in rows if not r['ok']]}
    (ROOT / 'data/audit/language-voice-e2e-french.json').write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1),
                                                                    encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def mixed(args):
    """Several languages in ONE session without touching Settings (the phone's "understand several languages": no hint,
    English session): AR -> EN -> AR, FR -> EN -> AR, EN -> FR -> AR -> FR, then four Lebanese questions in a row."""
    e2e.LONG_SIDE = 960
    scenes = [e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in (139, 4495, 802, 632)]
    # The user's own sequences (2026-11-27), one automatic session, no hint and no Settings change between questions.
    plan = [('Your 5 questions', [('en', "What's in front of me?"), ('ar', 'شو في قدامي؟'), ('fr', "Qu'est-ce qu'il y a devant moi ?"),
                                  ('en', 'What is on my right?'), ('ar', 'في شي بطريقي؟')]),
            ('EN>AR>FR>EN', [('en', 'Is there a chair?'), ('ar', 'شو هيدا؟'), ('fr', 'Où est la chaise ?'), ('en', 'Describe what is around me.')]),
            ('AR>EN>AR>FR', [('ar', 'وين الباب؟'), ('en', "What's in front of me?"), ('ar', 'شو عم تشوف؟'), ('fr', 'Il y a quoi devant moi ?')]),
            ('FR>AR>FR>EN', [('fr', "Qu'est-ce qu'il y a devant moi ?"), ('ar', 'في كرسي قدامي؟'), ('fr', 'Où est la chaise ?'), ('en', 'What is on my right?')]),
            ('Lebanese x4', [('ar', 'شو في عاليمين؟'), ('ar', 'خبرني شو موجود هون.'), ('ar', 'شو في قدامي؟'), ('ar', 'في شي بطريقي؟')]),
            ('French x3', [('fr', 'Il y a quoi devant moi ?'), ('fr', "Qu'est-ce qu'il y a devant moi ?"), ('fr', 'Où est la chaise ?')])]
    texts = {(language, text) for _, questions in plan for language, text in questions}
    english = {text: question_audio('en', [text], [], index)[0] for index, (language, text) in enumerate(sorted(texts)) if language == 'en'}
    french_q = {text: piper_question(text, 'fr') for language, text in texts if language == 'fr'}
    lebanese = {text: piper_question(text) for language, text in texts if language == 'ar'}
    audio = {'en': english, 'fr': french_q, 'ar': lebanese}
    checker = Checker()
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    phone, rows = Phone(client), []
    try:
        step = 0
        for name, questions in plan:
            for language, text in questions:
                phone.scene = scenes[step % len(scenes)]; time.sleep(2.5); step += 1
                rows.append(check(checker, f'{name}: {text}', ask(client, audio[language][text], None, 'natural'), language))
    finally:
        phone.stop.set(); phone.thread.join(5)
        client.http.delete('/local/session', headers=client.local)
    summary = {'answers': len(rows), 'all_checks_ok': sum(r['ok'] for r in rows), 'failed': [r['scenario'] for r in rows if not r['ok']],
               'by_sequence': {name: sum(r['ok'] for r in rows if r['scenario'].startswith(name + ':')) for name, _ in plan}}
    (ROOT / 'data/audit/language-voice-e2e-mixed.json').write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1),
                                                                   encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))


SEQUENCES = {   # 2026-11-28 report: the language must follow each new question, whatever came before
    'EN>FR>AR>EN': [('en', 'What is in front of me?'), ('fr', "Qu'est-ce que j'ai vu tout à l'heure ?"),
                    ('ar', 'شو كان مكتوب عالباب؟'), ('en', 'What did I see earlier?')],
    'AR>EN>FR>AR': [('ar', 'شو في قدامي؟'), ('en', 'What did I see earlier?'), ('fr', "Qu'est-ce qu'il y a devant moi ?"),
                    ('ar', 'شو شفت من شوي؟')],
    'FR>AR>EN>FR': [('fr', "Qu'est-ce qu'il y a devant moi ?"), ('ar', 'شو كان مكتوب عالباب؟'), ('en', 'What is in front of me?'),
                    ('fr', "Qu'est-ce que j'ai vu tout à l'heure ?")],
}
LONG = {   # the same sequences with longer questions
    'EN>FR>AR>EN long': [('en', 'Can you please describe everything that is in front of me right now?'),
                         ('fr', "Est-ce que tu peux me dire ce que j'ai vu tout à l'heure en marchant ?"),
                         ('ar', 'لو سمحت، شو كان مكتوب عالباب اللي مرقت حدو من شوي؟'),
                         ('en', 'What did I see a little while ago when I was walking?')],
    'AR>EN>FR>AR long': [('ar', 'لو سمحت، فيك تخبرني شو في قدامي هلق؟'), ('en', 'Can you tell me what I saw earlier?'),
                         ('fr', "Est-ce que tu peux me décrire ce qu'il y a devant moi maintenant ?"),
                         ('ar', 'خبرني شو شفت من شوي وأنا ماشي.')],
    'FR>AR>EN>FR long': [('fr', "Dis-moi, qu'est-ce qu'il y a devant moi en ce moment ?"),
                         ('ar', 'شو كانت الكتابة اللي عالباب اللي مرقت حدو؟'),
                         ('en', 'Could you tell me what is in front of me at the moment?'),
                         ('fr', "Qu'est-ce que j'ai vu tout à l'heure, juste avant ?")],
}


def sequences(args):
    """The reported problem: consecutive questions in different languages in ONE automatic session (no hint, no Settings
    change, no reset), current-view and memory questions. Per question: expected language, Whisper's own detection, the
    transcription, the selected answer language, the answer text's language and the language of the returned voice
    audio (transcribed back). Run with the session (interface) language English, French and Arabic in turn."""
    from tools.integration.evaluate_arabic_ocr import render
    from tools.integration.evaluate_memory import photo, with_sign
    from tools.integration.check_visual_memory_e2e import load
    e2e.LONG_SIDE = 960
    sign = 'ROOM 204 COMPUTER LAB'
    door, chair = e2e.fit(with_sign(photo('014'), render([sign])[0])), load('red_chair/6334752.jpg')
    scenes = [e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in (139, 4495, 802, 632)]
    sessions = [(ui, dict(SEQUENCES, **(LONG if ui == 'en' else {}))) for ui in args.ui]
    clips = {}

    def clip(language, text):
        if (language, text) not in clips:
            clips[language, text] = (question_audio('en', [text], [], 900 + len(clips))[0] if language == 'en'
                                     else piper_question(text, language))
        return clips[language, text]
    checker, rows = Checker(), []
    for ui, plan in sessions:
        client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], ui)
        phone = Phone(client)
        try:
            for image, seconds in ((door, 8.0), (chair, 4.0), (scenes[0], 6.0)):   # something to remember first
                phone.scene = image; time.sleep(seconds)
            step = 0
            for name, questions in plan.items():
                for language, text in questions:
                    phone.scene = scenes[step % len(scenes)]; time.sleep(2.5); step += 1
                    result = ask(client, clip(language, text), None, 'natural')
                    row = check(checker, f'ui={ui} {name}: {text}', result, language, quoted=(sign,))
                    response = (result.get('final') or {}).get('response') or {}
                    row.update(ui=ui, sequence=name, asked=text, detection=response.get('speech_language_detection'),
                               evidence_mode=response.get('evidence_mode'), answer_source=response.get('answer_source'))
                    rows.append(row)
        finally:
            phone.stop.set(); phone.thread.join(5)
            client.http.delete('/local/session', headers=client.local)
    summary = {'answers': len(rows), 'all_checks_ok': sum(r['ok'] for r in rows), 'failed': [r['scenario'] for r in rows if not r['ok']],
               'by_session': {ui: f"{sum(r['ok'] for r in rows if r.get('ui') == ui)}/{sum(r.get('ui') == ui for r in rows)}" for ui, _ in sessions}}
    out = ROOT / f'data/audit/language-sequences{args.label}.json'
    out.write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--sequences', action='store_true', help='EN/FR/AR sequences, current and memory questions, one session per --ui')
    parser.add_argument('--ui', nargs='+', default=['en', 'fr', 'ar'], help='session (interface) languages for --sequences')
    parser.add_argument('--label', default='', help='suffix of the --sequences result file')
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--french', action='store_true', help='the French scenarios (2026-11-26 report) instead')
    parser.add_argument('--mixed', action='store_true', help='AR/EN/FR switching in one automatic session instead')
    args = parser.parse_args()
    if args.sequences:
        return sequences(args)
    if args.french:
        return french(args)
    if args.mixed:
        return mixed(args)
    from tools.integration.label_scenes import bottle_scene
    e2e.LONG_SIDE = 960
    scenes = {n: e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in (139, 4495, 802, 632)}
    bottle = e2e.fit(bottle_scene())
    english_front, _ = question_audio('en', ['What is in front of me?'], [], 0)
    english_describe, _ = question_audio('en', ['Describe what is around me.'], [], 4)
    lebanese = {text: piper_question(text) for text in ('شو في قدامي؟', 'في حدا قدامي؟', 'وين الكرسي؟', 'خبرني شو في حواليي بالتفصيل.',
                                                        'شو مكتوب عالقنينة؟', 'شو كان مكتوب عالقنينة؟')}
    checker = Checker()
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    phone, rows = Phone(client), []

    def view(image, wait=2.5):
        phone.scene = image; time.sleep(wait)
    try:
        # English: natural laptop voice vs the device voice (first-sentence latency), same view.
        view(scenes[139])
        rows.append(check(checker, 'en natural voice', ask(client, english_front, 'en', 'natural'), 'en'))
        view(scenes[4495])
        rows.append(check(checker, 'en natural voice, description', ask(client, english_describe, 'en', 'natural'), 'en'))
        view(scenes[139])
        rows.append(check(checker, 'en device voice (local)', ask(client, english_front, 'en', 'local'), 'en'))
        # Arabic selected, AUTOMATIC language mode (no hint): the bug.
        print('switch', client.set_language('ar'), flush=True)
        for index, text in enumerate(('شو في قدامي؟', 'في حدا قدامي؟', 'وين الكرسي؟')):
            view(scenes[(139, 632, 802)[index]])
            rows.append(check(checker, f'ar automatic mode: {text}', ask(client, lebanese[text], None, 'piper'), 'ar'))
        # Arabic selected (hint), multi-sentence description.
        view(scenes[4495])
        rows.append(check(checker, 'ar hint: description', ask(client, lebanese['خبرني شو في حواليي بالتفصيل.'], 'ar', 'piper'), 'ar'))
        # English bottle label seen, Arabic question.
        for _ in range(3):
            view(bottle, 0.8)
        rows.append(check(checker, 'ar about an English bottle label', ask(client, lebanese['شو مكتوب عالقنينة؟'], 'ar', 'piper'), 'ar',
                          quoted=['NATURAL MINERAL WATER', 'Spring Water', 'Water']))
        # AR -> EN -> AR, then the remembered label.
        print('switch', client.set_language('en'), flush=True)
        view(scenes[802])
        rows.append(check(checker, 'en after Arabic', ask(client, english_front, 'en', 'natural'), 'en'))
        print('switch', client.set_language('ar'), flush=True)
        view(scenes[632])
        rows.append(check(checker, 'ar remembered label after EN', ask(client, lebanese['شو كان مكتوب عالقنينة؟'], None, 'piper'), 'ar',
                          quoted=['NATURAL MINERAL WATER', 'Spring Water', 'Water']))
        view(scenes[139])
        rows.append(check(checker, 'ar automatic mode after EN', ask(client, lebanese['شو في قدامي؟'], None, 'piper'), 'ar'))
    finally:
        phone.stop.set(); phone.thread.join(5)
        client.http.delete('/local/session', headers=client.local)
    summary = {'answers': len(rows), 'all_checks_ok': sum(r['ok'] for r in rows),
               'failed': [r['scenario'] for r in rows if not r['ok']]}
    (ROOT / 'data/audit/language-voice-e2e.json').write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1),
                                                             encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
