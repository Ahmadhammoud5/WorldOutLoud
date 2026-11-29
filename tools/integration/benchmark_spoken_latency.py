"""Spoken-question latency as the native iPhone app produces it, against a RUNNING backend (real models).

The phone's timeline is replayed in real time, with the exact requests the app sends:
* camera frames every 0.4 s (alerts on), 960 px on the long side, a new scene before each question
  (the follow-up keeps its scene), and uploads continue while the question is answered;
* ``POST /prepare`` when speech starts;
* ``POST /prefetch`` at pauses inside the question (``--pause-policy first``: only the first pause, the
  native app before 2026-11-26; ``every``: each pause after renewed speech, at most one per second, as the
  web detector and the fixed native detector do);
* the end of the question after ``--end-silence`` s of silence plus the monitor tick, then the streamed
  ``POST /assistant/ask`` (``speech=local``: the phone speaks with its own iOS voice).

Questions are spoken by local voices only: Piper (French, Arabic) and the Windows voice (English), with
real silences between phrases. Images are public COCO val2017 photos (ignored data/audit/coco). No private
media; results (timings, heard text, answers) go to ignored data/audit/latency/.

Needs a backend started with a throwaway operator key in WOL_TEST_KEY (see docs/evaluation/PERFORMANCE.md §10).
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import threading
import time
import wave

import cv2
import numpy as np

from tools.integration import e2e_ai_improvements as e2e

ROOT = Path(__file__).resolve().parents[2]
AUDIO = ROOT / 'data/audit/latency/audio'
SCENES = [139, 632, 802, 1503, 1993, 2153, 4495, 13923, 3501, 5193]
# (language, phrases separated by a pause of the given seconds, follow-up keeps the previous scene)
QUESTIONS = [
    ('en', ['What is in front of me?'], [], False),
    ('en', ['Hey,', 'can you tell me what is in front of me right now?'], [0.7], False),
    ('en', ['What colour is it?'], [], True),
    ('en', ['Okay, so', 'is there a chair', 'somewhere near me?'], [0.6, 0.5], False),
    ('en', ['Describe what is around me.'], [], False),
    ('fr', ["Qu'y a-t-il devant moi ?"], [], False),
    ('fr', ['Dis-moi,', "qu'est-ce qu'il y a devant moi maintenant ?"], [0.7], False),
    ('fr', ["Décris ce qui m'entoure."], [], False),
    ('ar', ['شو في قدامي؟'], [], False),
    ('ar', ['لو سمحت،', 'شو في قدامي هلق؟'], [0.7], False),
    ('ar', ['صف المكان.'], [], False),
]


def windows_voice(text, path):
    """English phrase by the installed Windows voice (offline SAPI), 16 kHz mono WAV."""
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.SelectVoice('Microsoft Zira Desktop'); $f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "
              "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono); "
              f"$s.SetOutputToWaveFile('{path}', $f); $s.Speak($env:WOL_PHRASE); $s.Dispose()")
    subprocess.run(['powershell', '-NoProfile', '-Command', script], check=True, env={**os.environ, 'WOL_PHRASE': text},
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def phrase_audio(text, language, index):
    """(int16 samples, sample rate) of one phrase, cached under ignored data/audit/latency/audio."""
    AUDIO.mkdir(parents=True, exist_ok=True)
    import hashlib
    path = AUDIO / f'{language}-{index}-{hashlib.sha1(text.encode()).hexdigest()[:10]}.wav'
    if not path.is_file():
        if language == 'en':
            windows_voice(text, path)
        else:
            path.write_bytes(e2e.piper(text, language))
    with wave.open(str(path)) as source:
        rate, data = source.getframerate(), source.readframes(source.getnframes())
    samples = np.frombuffer(data, np.int16)
    # Trim the voices' own leading/trailing silence so the pauses below are the only ones.
    loud = np.flatnonzero(np.abs(samples) > 500)
    return (samples[loud[0]:loud[-1] + 1] if len(loud) else samples), rate


def question_audio(language, phrases, gaps, index):
    """WAV bytes as the phone records them (lead-in, phrases with pauses, the end silence) and the timeline:
    seconds from speech start to the end of each phrase."""
    parts, ends, rate, t = [], [], None, 0.0
    for number, text in enumerate(phrases):
        samples, rate = phrase_audio(text, language, f'{index}-{number}')
        parts.append(samples); t += len(samples) / rate; ends.append(t)
        if number < len(gaps):
            parts.append(np.zeros(int(gaps[number] * rate), np.int16)); t += gaps[number]
    body = np.concatenate([np.zeros(int(0.3 * rate), np.int16), *parts, np.zeros(int(1.0 * rate), np.int16)])
    from io import BytesIO
    output = BytesIO()
    with wave.open(output, 'wb') as target:
        target.setnchannels(1); target.setsampwidth(2); target.setframerate(rate); target.writeframes(body.tobytes())
    return output.getvalue(), ends


class Phone:
    """Frame uploads at the app's cadence on a background thread; questions on the caller's thread."""

    def __init__(self, client, interval=0.4, pool=(), period=0.0):
        self.client, self.interval, self.scene, self.stop = client, interval, None, threading.Event()
        self.acks = []
        # --scene-period: the camera also turns to a new scene every `period` s (a demanding walk: many new
        # views are selected for memory, so OCR and storage keep working while questions are answered).
        self.pool, self.period, self.frames = list(pool), period, []
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    @staticmethod
    def camera(scene, rng):
        """A real camera never sends the same pixels twice: sensor noise and a small hand shake per frame
        (identical bytes would let Ollama's image cache hide the real encoding cost)."""
        dx, dy = rng.integers(-6, 7, 2)
        moved = cv2.warpAffine(scene, np.float32([[1, 0, dx], [0, 1, dy]]), (scene.shape[1], scene.shape[0]),
                               borderMode=cv2.BORDER_REFLECT)
        return np.clip(moved.astype(np.int16) + rng.normal(0, 3, moved.shape).astype(np.int16), 0, 255).astype(np.uint8)

    def run(self):
        rng = np.random.default_rng(7)
        switched, turn = time.time(), 0
        while not self.stop.is_set():
            started = time.time()
            if self.period and self.pool and self.scene is not None and started - switched >= self.period:
                turn += 1; switched = started; self.scene = self.pool[turn % len(self.pool)]
            if self.scene is not None:
                try:
                    ack = self.client.frame(self.camera(self.scene, rng), 'unknown')
                    self.acks = (self.acks + [ack.get('latency_ms')])[-200:]
                    if len(self.frames) < 20000:
                        self.frames.append({'at': round(started, 2), 'rtt_ms': ack.get('latency_ms'),
                                            'server_ms': (ack.get('timings_ms') or {}).get('total'),
                                            'dropped': bool(ack.get('dropped')), 'stored': ack.get('stored'),
                                            'alerts': len((ack.get('awareness') or {}).get('alerts') or []),
                                            # stage breakdown of slow frames only (where did the time go?)
                                            'stages': ack.get('timings_ms') if ((ack.get('timings_ms') or {}).get('total') or 0) > 1000 else None})
                except Exception:  # a dropped sample: the next one uses new pixels, as on the phone
                    pass
            self.stop.wait(max(0.05, self.interval - (time.time() - started)))

    def post(self, path):
        def send():
            try:
                self.client.http.post(f'/sessions/{self.client.sid}/{path}', headers=self.client.auth, timeout=10)
            except Exception:
                pass
        threading.Thread(target=send, daemon=True).start()


def ask(phone, language, phrases, gaps, index, policy, end_silence, tick):
    audio, ends = question_audio(language, phrases, gaps, index)
    client = phone.client
    speech_start = time.time()
    phone.post('prepare')
    # Pause events: 0.2 s into every silence (inner gaps and the final silence) of a real question.
    pauses = [end + 0.2 for end in ends]
    sent, last = [], -10.0
    for at in pauses:
        if policy == 'first' and sent:
            break
        if at - last < 1.0:
            continue
        time.sleep(max(0.0, speech_start + at - time.time()))
        phone.post('prefetch'); sent.append(round(at, 2)); last = at
    speech_end = speech_start + ends[-1]
    time.sleep(max(0.0, speech_end + end_silence + tick - time.time()))
    asked = time.time()
    reply = client.http.post(f'/sessions/{client.sid}/assistant/ask', headers=client.auth,
                             files={'audio': ('q.wav', audio, 'audio/wav')},
                             data={'mode': 'auto', 'language_hint': language, 'stream': 'true', 'speech': 'local'}, timeout=180)
    first, final, phrases_out = None, None, []
    for raw in reply.text.splitlines():
        if not raw.strip():
            continue
        event = json.loads(raw)
        if event.get('type') == 'phrase':
            phrases_out.append(event['text'])
        elif event.get('type') == 'answer':
            final = event
        elif event.get('type') == 'error':
            return {'error': event.get('detail'), 'status': event.get('status')}
    if reply.status_code >= 400 or final is None:
        return {'error': reply.text[:300], 'status': reply.status_code}
    response = final['response']
    vision = response.get('vision_breakdown') or {}
    first = final.get('first_phrase_seconds')
    server_first = first if first is not None else response.get('total_seconds')
    return {
        'language': language, 'asked': ' / '.join(phrases), 'heard': response.get('question'), 'answer': response.get('answer'),
        'answer_source': response.get('answer_source'), 'prefetch_at_s': sent, 'speech_s': round(ends[-1], 2),
        'evidence_prepared': response.get('evidence_prepared'), 'evidence_age_s': response.get('evidence_age_seconds'),
        'evidence_pin': response.get('evidence_pin'), 'speech_breakdown': response.get('speech_breakdown'),
        'speech_model_note': response.get('speech_model_note'),
        'whisper_s': response.get('transcription_seconds'), 'speech_device': response.get('speech_device'),
        'speech_model': response.get('speech_model'),
        'qwen_prefill_s': vision.get('prefill_s'), 'qwen_first_token_s': vision.get('first_token_s'),
        'qwen_total_s': vision.get('wall_s'), 'qwen_tokens': vision.get('generated_tokens'),
        'qwen_gpu_fraction': response.get('vision_gpu_fraction'),
        'server_total_s': response.get('total_seconds'), 'server_first_sentence_s': server_first,
        # End of the user's speech -> first sentence on the phone (iOS speech then starts in ~0.1-0.3 s, not measured here).
        'speech_end_to_first_sentence_s': round(asked - speech_end + server_first, 3),
        'speech_end_to_complete_s': round(time.time() - speech_end, 3),
        'sentences': len(phrases_out), 'streamed_complete': final.get('complete'),
    }


def summary(rows):
    def stats(key):
        values = sorted(r[key] for r in rows if isinstance(r.get(key), (int, float)))
        if not values:
            return None
        p90 = values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))]
        return {'median': round(statistics.median(values), 3), 'p90': round(p90, 3), 'max': round(values[-1], 3), 'n': len(values)}
    keys = ('whisper_s', 'qwen_prefill_s', 'qwen_first_token_s', 'qwen_total_s', 'server_first_sentence_s', 'server_total_s',
            'speech_end_to_first_sentence_s', 'speech_end_to_complete_s')
    result = {key: stats(key) for key in keys}
    result['prepared'] = f"{sum(bool(r.get('evidence_prepared')) for r in rows)}/{len(rows)}"
    by_language = {}
    for language in ('en', 'fr', 'ar'):
        subset = [r for r in rows if r.get('language') == language]
        if subset:
            values = sorted(r['speech_end_to_first_sentence_s'] for r in subset)
            by_language[language] = {'median': round(statistics.median(values), 3), 'max': values[-1], 'n': len(values)}
    result['speech_end_to_first_sentence_by_language'] = by_language
    return result


def switch_test(args):
    """Language switch, then a question 0.5 s later: is a Whisper model (Base <-> Arabic Small) loaded on the
    question's path, and what does it cost?"""
    e2e.LONG_SIDE = 960
    images = [e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in SCENES]
    plan = [('ar', 8), ('en', 0)]
    for language, index in plan:
        question_audio(language, *QUESTIONS[index][1:3], index)
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    phone, rows = Phone(client), []
    try:
        for n in range(args.switch_test):
            for language, index in plan:
                phone.scene = images[(2 * n + index) % len(images)]; time.sleep(2.5)
                switch = client.set_language(language)
                time.sleep(0.5)
                row = ask(phone, language, QUESTIONS[index][1], QUESTIONS[index][2], index, 'every', args.end_silence, 0.02)
                row.update(switch=switch, round=n)
                rows.append(row)
                print(json.dumps({k: row.get(k) for k in ('language', 'switch', 'whisper_s', 'speech_model', 'speech_device',
                                                          'speech_breakdown', 'qwen_prefill_s', 'qwen_gpu_fraction',
                                                          'speech_end_to_first_sentence_s', 'error')}, ensure_ascii=False), flush=True)
                time.sleep(1.5)
    finally:
        phone.stop.set(); phone.thread.join(5)
        runtime = client.http.get(f'/sessions/{client.sid}/runtime', headers=client.auth).json()
        client.http.delete('/local/session', headers=client.local)
    out = ROOT / f'data/audit/latency/{args.label}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({'rows': rows, 'runtime': runtime}, ensure_ascii=False, indent=1), encoding='utf-8')
    print('written', out)


def frame_stats(frames):
    """Live frame path during the run: round trip and server time per analysed frame, drops, stored views."""
    def spread(values):
        values = sorted(v for v in values if v is not None)
        if not values:
            return None
        pick = lambda q: values[min(len(values) - 1, int(q * len(values)))]
        return {'n': len(values), 'median': statistics.median(values), 'p95': pick(0.95), 'p99': pick(0.99), 'max': values[-1]}
    analysed = [f for f in frames if not f['dropped']]
    span = (frames[-1]['at'] - frames[0]['at']) if len(frames) > 1 else 0
    return {'sent': len(frames), 'dropped_busy': sum(f['dropped'] for f in frames),
            'analysed_per_s': round(len(analysed) / span, 2) if span else None,
            'stored': sum(1 for f in frames if f['stored']),
            'rtt_ms': spread(f['rtt_ms'] for f in analysed), 'server_ms': spread(f['server_ms'] for f in analysed)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='https://localhost:8453')
    parser.add_argument('--rounds', type=int, default=2)
    parser.add_argument('--pause-policy', choices=('first', 'every'), default='first')
    parser.add_argument('--end-silence', type=float, default=1.0, help='native VAD end-of-speech silence (s)')
    parser.add_argument('--tick', type=float, default=0.1, help='average wait for the next 200 ms monitor tick (s)')
    parser.add_argument('--label', default='run')
    parser.add_argument('--scene-period', type=float, default=0.0,
                        help='also turn the camera to a new COCO/hazard scene every N s (demanding memory load)')
    parser.add_argument('--switch-test', type=int, default=0, metavar='N',
                        help='instead: N times switch en<->ar and ask 0.5 s after the switch (worst case for model loading)')
    args = parser.parse_args()
    if args.switch_test:
        return switch_test(args)
    e2e.LONG_SIDE = 960   # what the phone sends (1280 only while the laptop asks for text detail)
    images = {n: e2e.fit(cv2.imread(str(ROOT / f'data/audit/coco/{n:012d}.jpg'))) for n in SCENES}
    for index, (language, phrases, gaps, _) in enumerate(QUESTIONS):   # synthesize before timing anything
        question_audio(language, phrases, gaps, index)
    client = e2e.Client(args.origin, os.environ['WOL_TEST_KEY'], 'en')
    pool = []
    if args.scene_period:
        for path in sorted((ROOT / 'data/audit/coco').glob('*.jpg')) + sorted((ROOT / 'data/audit/hazards').glob('*/*.jpg')):
            image = cv2.imread(str(path))
            if image is not None:
                pool.append(e2e.fit(image))
    phone = Phone(client, pool=pool, period=args.scene_period)
    rows, scene, language = [], 0, 'en'
    try:
        phone.scene = images[SCENES[0]]; time.sleep(3)
        for round_number in range(args.rounds):
            for index, (lang, phrases, gaps, follow_up) in enumerate(QUESTIONS):
                if lang != language:
                    switch = client.set_language(lang); language = lang
                    print('language', switch, flush=True)
                if not follow_up:
                    scene += 1; phone.scene = images[SCENES[scene % len(SCENES)]]
                time.sleep(2.5)   # the user looks at the new scene, then starts talking
                row = ask(phone, lang, phrases, gaps, index, args.pause_policy, args.end_silence, args.tick)
                row['round'] = round_number
                rows.append(row)
                print(json.dumps({k: row.get(k) for k in ('language', 'asked', 'heard', 'evidence_prepared', 'prefetch_at_s',
                                                          'whisper_s', 'qwen_prefill_s', 'qwen_first_token_s', 'qwen_total_s',
                                                          'speech_end_to_first_sentence_s', 'error')}, ensure_ascii=False), flush=True)
                time.sleep(1.5)   # the answer is spoken; the microphone reopens
    finally:
        phone.stop.set(); phone.thread.join(5)
        runtime = client.http.get(f'/sessions/{client.sid}/runtime', headers=client.auth).json()
        visual = client.http.get(f'/sessions/{client.sid}/memory/visual/status', headers=client.auth)
        runtime['image_embeddings'] = visual.json() if visual.status_code == 200 else None   # older servers: absent
        client.http.delete('/local/session', headers=client.local)
    frame_ms = sorted(v for v in phone.acks if v is not None)
    report = {'label': args.label, 'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'pause_policy': args.pause_policy,
              'end_silence': args.end_silence, 'summary': summary([r for r in rows if 'error' not in r]),
              'errors': [r for r in rows if 'error' in r], 'frame_round_trip_ms_median': frame_ms and statistics.median(frame_ms),
              'frames': frame_stats(phone.frames), 'scene_period': args.scene_period,
              'runtime': runtime, 'rows': rows, 'frame_log': phone.frames}
    out = ROOT / f'data/audit/latency/{args.label}.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=False, indent=1))
    print('written', out)


if __name__ == '__main__':
    main()
