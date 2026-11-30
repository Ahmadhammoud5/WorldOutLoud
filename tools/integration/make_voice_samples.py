"""Playable voice samples (English, French, Arabic) for every voice the laptop can make, plus a listening page.

Engines: Kokoro-82M (natural engine, English/French), Piper (the original voices, French/Arabic), and the Windows
voice the web app used for English (Microsoft Zira, SAPI). Apple's iPhone voices cannot be recorded on Windows: they
are listened to on the phone (Settings › Accessibility › Spoken Content › Voices). Each sample's synthesis time is
measured, and the audio is transcribed back by Whisper Small on the CPU as a rough intelligibility check (word error
rate; not a naturalness score). Output (ignored): data/audit/voice-samples/index.html and the WAV files.
"""
import html
import io
import json
import os
from pathlib import Path
import re
import subprocess
import time
import wave

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'data/audit/voice-samples'
SENTENCES = {
    'en': ['I can see a closed door in front of you, with a sign that says "Room 204".',
           "There's a chair on your left and a wooden table in the middle. Careful, the chair may be in your way.",
           'The bottle says "Natural Mineral Water", 500 millilitres.'],
    'fr': ['Je vois une porte fermée devant vous, avec un panneau « Salle 204 ».',
           "Il y a une chaise à votre gauche et une table en bois au milieu. Attention, la chaise peut gêner votre passage.",
           'La bouteille indique « Eau minérale naturelle », 500 millilitres.'],
    'ar': ['في باب مسكّر قدامك، ومكتوب عليه "غرفة 204".',
           'في كرسي عَ شمالك وطاولة خشب بالنص. انتبه، الكرسي ممكن يكون بطريقك.',
           'مكتوب على القنينة "Natural Mineral Water"، خمسمية مل.'],
}


def windows_voice(text):
    """English via the installed Windows SAPI voice (what the web app used before), 22 kHz WAV bytes."""
    path = OUT / '_sapi.wav'
    script = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              "$s.SelectVoice('Microsoft Zira Desktop'); $s.SetOutputToWaveFile($env:WOL_OUT); $s.Speak($env:WOL_PHRASE); $s.Dispose()")
    subprocess.run(['powershell', '-NoProfile', '-Command', script], check=True,
                   env={**os.environ, 'WOL_PHRASE': text, 'WOL_OUT': str(path)}, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    data = path.read_bytes(); path.unlink()
    return data


def seconds(data):
    with wave.open(io.BytesIO(data)) as audio:
        return audio.getnframes() / audio.getframerate()


def wer(reference, hypothesis):
    norm = lambda text: re.sub(r"[^\w\s']", ' ', text.lower()).split()
    r, h = norm(reference), norm(hypothesis)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        previous, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            previous, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, previous + (r[i - 1] != h[j - 1]))
    return d[len(h)] / max(1, len(r))


def main():
    from backend.integration.kokoro import KokoroVoice
    from backend.integration.speech import LocalSpeech
    from backend.speech.transcriber import decode_audio
    from faster_whisper import WhisperModel
    OUT.mkdir(parents=True, exist_ok=True)
    kokoro, piper = KokoroVoice(), LocalSpeech()
    engines = {'en': [('Kokoro af_heart (new, natural)', lambda t: kokoro.synthesize(t, 'en')[0]),
                      ('Windows Zira (old web English)', windows_voice)],
               'fr': [('Kokoro ff_siwis (new, natural)', lambda t: kokoro.synthesize(t, 'fr')[0]),
                      ('Piper siwis (old)', lambda t: piper.synthesize(t, 'fr')[0])],
               'ar': [('Piper kareem (kept: no free natural Arabic voice fits)', lambda t: piper.synthesize(t, 'ar')[0])]}
    whisper = WhisperModel(str(ROOT / 'models/whisper-small'), device='cpu', compute_type='int8')
    rows = []
    for language, voices in engines.items():
        for name, make in voices:
            make(SENTENCES[language][0])                     # warm-up (first use loads the voice)
            for index, text in enumerate(SENTENCES[language]):
                started = time.perf_counter(); data = make(text); made = time.perf_counter() - started
                slug = re.sub(r'[^a-z0-9]+', '-', name.split('(')[0].lower()).strip('-')
                file = f'{language}-{slug}-{index}.wav'
                (OUT / file).write_bytes(data)
                segments, _ = whisper.transcribe(decode_audio(data), language=language, beam_size=1, temperature=0.0)
                heard = ' '.join(s.text.strip() for s in segments)
                rows.append({'language': language, 'voice': name, 'file': file, 'text': text, 'synthesis_s': round(made, 2),
                             'audio_s': round(seconds(data), 2), 'whisper_heard': heard, 'wer': round(wer(text, heard), 2)})
                print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
    (OUT / 'samples.json').write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding='utf-8')
    cells = []
    for language, title in (('en', 'English'), ('fr', 'Français'), ('ar', 'العربية')):
        cells.append(f'<h2>{title}</h2>')
        for index, text in enumerate(SENTENCES[language]):
            direction = ' dir="rtl"' if language == 'ar' else ''
            cells.append(f'<p class="text"{direction}>{html.escape(text)}</p><ul>')
            for row in (r for r in rows if r['language'] == language and r['text'] == text):
                cells.append(f'<li><span>{html.escape(row["voice"])}</span><audio controls preload="none" src="{row["file"]}"></audio>'
                             f'<small>made in {row["synthesis_s"]} s · {row["audio_s"]} s of speech · Whisper word error {row["wer"]:.0%}</small></li>')
            cells.append('</ul>')
    page = ('<!doctype html><meta charset="utf-8"><title>WorldOutLoud voices</title><style>body{font:16px system-ui;max-width:860px;'
            'margin:24px auto;padding:0 16px}li{list-style:none;margin:6px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}'
            'span{min-width:300px;font-weight:600}.text{margin:18px 0 4px;color:#444}small{color:#666}</style>'
            '<h1>WorldOutLoud voice samples</h1><p>Made on this laptop, offline. Apple Enhanced/Premium voices are heard on the '
            'iPhone (Settings › Accessibility › Spoken Content › Voices).</p>' + ''.join(cells))
    (OUT / 'index.html').write_text(page, encoding='utf-8')
    print('written', OUT / 'index.html')


if __name__ == '__main__':
    main()
