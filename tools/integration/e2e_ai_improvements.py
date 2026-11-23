"""End-to-end check of the 2026-11-23 improvements against a RUNNING backend, through the phone's HTTP API.

Real models (YOLO26n, YOLOE, privacy, motion, PaddleOCR, Whisper, Qwen3-VL, Piper). Questions are spoken:
Arabic/French audio is synthesized by the project's Piper voices, English by the local Windows voice
(WAV files given with --english-voice). Images are public (COCO, Wikimedia Commons; ignored data/audit)
or drawn, and one real COCO bottle with a printed test label. No private recordings.

Scenarios (the user's A-F): approaching a wall / a closed door (warnings in the upload acknowledgements),
Arabic answers after English history and across EN->AR, AR->FR->AR switches (Whisper text and language,
answer, streamed sentence language tags, Piper audio presence), bottle and door text remembered without being
asked and recalled after 1, 3, 5 and 10 minutes (Arabic and English), and "How far is the door?".
Needs a backend started with a throwaway operator key (WOL_TEST_KEY) and the local launcher origin.
Output: ignored data/audit/e2e-ai-improvements.json.
"""
import argparse
import json
import os
from pathlib import Path
import ssl
import threading
import time

import cv2
import httpx

from backend.integration.language import script_language
from backend.integration.local import launch_code

ROOT = Path(__file__).resolve().parents[2]
SPEECH = None


def piper(text, language):
    global SPEECH
    if SPEECH is None:
        from backend.integration.speech import LocalSpeech
        SPEECH = LocalSpeech()
    return SPEECH.synthesize(text, language)[0]


def jpeg(image):
    return cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


LONG_SIDE = 1280   # --long-side 960: what the phone sends since 2026-11-23 (full 1280 only when the laptop asks)


def fit(image):
    scale = LONG_SIDE / max(image.shape[:2])
    return cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else image


class Client:
    def __init__(self, origin, key, language='en'):
        self.http = httpx.Client(base_url=origin, verify=ssl.create_default_context(cafile=str(ROOT / 'data/tls/lan-ca.pem')),
                                 timeout=180, trust_env=False)
        headers = {'Origin': origin, 'X-WOL-Local': '1', 'Sec-Fetch-Site': 'same-origin'}
        csrf = self.http.post('/local/bootstrap', headers={**headers, 'Authorization': 'Bearer ' + launch_code(key, origin)}).json()['csrf']
        self.local = {**headers, 'X-WOL-CSRF': csrf}
        session = self.http.post('/local/session', headers=self.local, json={'consent': True, 'language': language}).json()
        self.sid, self.auth = session['id'], {'Authorization': 'Bearer ' + session['token']}
        self.sequence = self.http.get(f'/sessions/{self.sid}', headers=self.auth).json()['last_sequence'] + 1
        self.language = language
        self.lock = threading.Lock()
        self.view = None   # (image, facing) streamed while a question runs, as the phone does
        self.acks = []     # (sent s, acknowledged s, reason) of recent frames, kept for failed questions

    def frame(self, image, facing='unknown'):
        with self.lock:
            for attempt in (1, 2):   # one retry with a new sequence after a dropped connection, as the phone retries
                sampled = time.time()
                try:
                    reply = self.http.post(f'/sessions/{self.sid}/frames', headers=self.auth,
                                           files={'image': ('f.jpg', jpeg(image), 'image/jpeg')},
                                           data={'sequence': str(self.sequence), 'sampled_at': str(sampled), 'camera_facing': facing})
                    self.sequence += 1
                    self.acks = (self.acks + [(round(sampled % 1000, 2), round(time.time() % 1000, 2), reply.status_code,
                                               (reply.json() if reply.status_code < 300 else {}).get('reason'))])[-8:]
                    break
                except httpx.TransportError:
                    self.sequence += 1
                    if attempt == 2:
                        raise
        if reply.status_code == 429:
            return {'dropped': True, 'latency_ms': round((time.time() - sampled) * 1000)}
        reply.raise_for_status()
        return {**reply.json(), 'latency_ms': round((time.time() - sampled) * 1000)}

    def set_language(self, language):
        started = time.time()
        reply = self.http.post(f'/sessions/{self.sid}/language', headers=self.auth, json={'language': language}).json()
        self.language = language
        return {'language': reply.get('language'), 'seconds': round(time.time() - started, 1)}

    def ask(self, audio, hint):
        done = threading.Event()

        def stream():   # the phone keeps uploading the camera view (2.5 frames/s) while it waits for the answer
            while self.view is not None and not done.wait(0.4):
                self.frame(*self.view)
        sender = threading.Thread(target=stream, daemon=True)
        sender.start()
        try:
            return self._ask(audio, hint)
        finally:
            done.set()
            sender.join()

    def _ask(self, audio, hint):
        started = time.time()
        reply = self.http.post(f'/sessions/{self.sid}/assistant/ask', headers=self.auth,
                               files={'audio': ('q.wav', audio, 'audio/wav')},
                               data={'mode': 'auto', 'language_hint': hint, 'stream': 'true', 'speech': 'piper'})
        phrases, final, first = [], None, None
        for raw in reply.text.splitlines():
            if not raw.strip():
                continue
            event = json.loads(raw)
            if event.get('type') == 'phrase':
                first = first or round(time.time() - started, 2)
                phrases.append({'text': event['text'], 'tag': event.get('language'), 'piper_audio': 'audio' in event,
                                'detected': script_language(event['text'])})
            elif event.get('type') == 'answer':
                final = {**event['response'], 'complete': event.get('complete'), 'final_audio': 'audio' in event}
            elif event.get('type') == 'error' or reply.status_code >= 400:
                return {'error': event.get('detail') or reply.text[:200], 'status': reply.status_code,
                        'asked_at': round(started % 1000, 2), 'failed_at': round(time.time() % 1000, 2), 'frames': list(self.acks)}
        if final is None:
            return {'error': reply.text[:200], 'status': reply.status_code}
        return {'heard': final.get('question'), 'whisper_language': final.get('question_language'), 'hint': hint,
                'answer': final.get('answer'), 'answer_language': final.get('language'),
                'answer_script': script_language(final.get('answer') or '', quoted=[(final.get('memory') or {}).get('text') or '']),
                'source': final.get('answer_source'), 'correction': final.get('answer_language_correction'),
                'memory': (final.get('memory') or {}).get('text'), 'spatial': final.get('spatial_evidence'),
                'phrases': phrases, 'complete': final.get('complete'), 'final_piper_audio': final.get('final_audio'),
                'speech_model': final.get('speech_model'), 'seconds': round(time.time() - started, 2), 'first_sentence_s': first}


def main(origin, key, voices, out, retention_checks=True):
    from tools.integration.label_scenes import bottle_scene
    from tools.integration.evaluate_close_hazards import approach, plain_wall, closed_door
    report = {'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'scenarios': {}}
    english = {name: (Path(voices) / f'{name}.wav').read_bytes() for name in
               ('en_front', 'en_chairs', 'en_bottle', 'en_capacity', 'en_door', 'en_doorfar')}
    room = fit(cv2.imread(str(ROOT / 'data/audit/coco/000000000139.jpg')))
    door_sign = fit(cv2.imread(str(ROOT / 'data/audit/commons/images/023.jpg')))
    door_far = fit(cv2.imread(str(ROOT / 'data/audit/hazards/door/000000466339.jpg')))

    def current(client, image=room, facing='unknown'):
        client.view = (image, facing)
        for _ in range(2):
            client.frame(image, facing)
            time.sleep(0.4)

    client = Client(origin, key, 'en')
    # A/B: approaching a wall and a closed door at 2.5 frames/s (camera declared forward, as a phone's back camera).
    for name, scene in (('A_wall', plain_wall()), ('B_closed_door', closed_door())):
        rows = []
        for frame, ttc in approach(scene, 0.4):
            ack = client.frame(frame, 'forward')
            awareness = ack.get('awareness') or {}
            rows.append({'true_ttc': ttc, 'usable': (ack.get('quality') or {}).get('usable'), 'latency_ms': ack['latency_ms'],
                         'alerts': [a['text'] for a in awareness.get('alerts', [])], 'why_silent': (awareness.get('hazard') or {}).get('why_silent'),
                         'expansion': (awareness.get('hazard') or {}).get('expansion')})
            time.sleep(max(0.0, 0.4 - ack['latency_ms'] / 1000))
        first = next((r for r in rows if r['alerts']), None)
        report['scenarios'][name] = {'frames': rows, 'first_warning': first and {'text': first['alerts'], 'true_ttc': first['true_ttc'],
                                                                                 'capture_to_ack_ms': first['latency_ms']}}
        print(name, report['scenarios'][name]['first_warning'], flush=True)
        for _ in range(4):   # look away (a different, still view) so the next approach starts fresh
            client.frame(room); time.sleep(0.5)

    # D/E: text seen once, never "saved" by the user.
    for image in (door_sign, fit(bottle_scene())):
        for _ in range(3):
            client.frame(image); time.sleep(0.6)
        for _ in range(4):
            client.frame(room); time.sleep(0.6)
    deadline, events = time.time() + 60, []
    while time.time() < deadline:
        client.frame(room); time.sleep(1.0)
        events = client.http.get(f'/sessions/{client.sid}/events', headers=client.auth).json()
        if any('641' in e['text'] for e in events) and any('WATER' in e['text'].upper() for e in events):
            break
    seen_at = time.time()
    report['scenarios']['D_E_remembered'] = [{k: e[k] for k in ('text', 'kind', 'carrier', 'door', 'facts', 'confidence')} for e in events]
    print('remembered', report['scenarios']['D_E_remembered'], flush=True)

    # C: Arabic after English history, and across language switches.
    arabic = []
    current(client); arabic.append(('en', client.ask(english['en_front'], 'en')))
    current(client); arabic.append(('en', client.ask(english['en_chairs'], 'en')))
    report['switch_en_ar'] = client.set_language('ar')
    questions = ['شو في قدامي؟', 'كم كرسي في؟', 'وشو كمان في؟', 'ما لون الكراسي؟', 'صف المكان بالتفصيل.',
                 'شو كان مكتوب عالقنينة؟', 'قديش كانت سعة القنينة؟', 'شو كان مكتوب عالباب؟', 'شو آخر شي قريته؟']
    # Audio is synthesized BEFORE the camera view is refreshed: a phone never pauses its camera while the user
    # speaks (first Piper use of a voice took 3-4 s and aged the view past 3 s in earlier runs).
    for text in questions:
        audio = piper(text, 'ar'); current(client)
        arabic.append(('ar', {**client.ask(audio, 'ar'), 'asked': text}))
    report['switch_ar_fr'] = client.set_language('fr')
    audio = piper("Qu'y a-t-il devant moi ?", 'fr'); current(client)
    arabic.append(('fr', {**client.ask(audio, 'fr'), 'asked': "Qu'y a-t-il devant moi ?"}))
    report['switch_fr_ar'] = client.set_language('ar')
    for text in ('شو في قدامي؟', 'في طاولة؟', 'شو كان مكتوب عالقنينة؟'):
        audio = piper(text, 'ar'); current(client)
        arabic.append(('ar', {**client.ask(audio, 'ar'), 'asked': text}))
    # F: distance (the door photo held as the current view, camera forward).
    audio = piper('كم يبعد الباب؟', 'ar'); current(client, door_far, 'forward')
    arabic.append(('ar', {**client.ask(audio, 'ar'), 'asked': 'كم يبعد الباب؟', 'scenario': 'F'}))
    report['switch_ar_en'] = client.set_language('en')
    current(client, door_far, 'forward')
    report['scenarios']['F_distance_en'] = client.ask(english['en_doorfar'], 'en')
    report['scenarios']['C_answers'] = [{'mode': m, **r} for m, r in arabic]
    for m, r in arabic:
        print(m, r.get('asked') or r.get('heard'), '->', r.get('answer'), r.get('answer_script'), r.get('correction'), flush=True)

    client.view = None   # memory questions: no camera view needed (the user looks elsewhere)
    # Retention: 1, 3, 5 and 10 minutes after the text was seen (Arabic door/bottle, English bottle/capacity).
    retention = []
    for minutes in ((1, 3, 5, 10) if retention_checks else ()):
        while time.time() < seen_at + minutes * 60:
            client.frame(room); time.sleep(5)
        row = {'minutes': minutes}
        client.set_language('ar')
        door_audio, bottle_audio = piper('شو كان مكتوب عالباب قبل شوي؟', 'ar'), piper('شو كان مكتوب عالقنينة؟', 'ar')
        row['ar_door'] = client.ask(door_audio, 'ar')
        row['ar_bottle'] = client.ask(bottle_audio, 'ar')
        client.set_language('en')
        row['en_bottle'] = client.ask(english['en_bottle'], 'en')
        row['en_capacity'] = client.ask(english['en_capacity'], 'en')
        retention.append(row)
        print('retention', minutes, {k: (v.get('answer') if isinstance(v, dict) else v) for k, v in row.items()}, flush=True)
    report['scenarios']['retention'] = retention
    client.http.delete('/local/session', headers=client.local)
    Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print('written', out)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--english-voice', required=True)
    parser.add_argument('--out', default=str(ROOT / 'data/audit/e2e-ai-improvements.json'))
    parser.add_argument('--no-retention', action='store_true', help='skip the 1/3/5/10-minute recall checks')
    parser.add_argument('--long-side', type=int, default=1280, help='long side of uploaded frames (the phone: 960)')
    args = parser.parse_args()
    LONG_SIDE = args.long_side
    main(args.origin, os.environ['WOL_TEST_KEY'], args.english_voice, args.out, not args.no_retention)
