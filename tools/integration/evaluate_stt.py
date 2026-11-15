"""Compare local Whisper models/settings on HUMAN speech (not synthetic TTS); Arabic by default.

Input: an ignored folder with ``manifest.json`` (file, reference) and WAV clips,
e.g. public CC-BY-4.0 Google FLEURS ar_eg test rows placed under
``data/audit/fleurs-ar`` (``--language`` selects the folder/hint). Only already-provisioned local models are loaded
(``local_files_only``); nothing is downloaded. Results go to ignored
``data/audit/<language>-stt-results.json``. FLEURS is read Modern Standard Arabic;
it does not measure dialect, room noise or microphone quality.
"""
import argparse
import json
from pathlib import Path
import re
import statistics
import time
import unicodedata

from faster_whisper import WhisperModel

from backend.speech.transcriber import decode_audio

ROOT = Path(__file__).resolve().parents[2]
DIACRITICS = re.compile('[ؐ-ًؚ-ٰٟۖ-ۭـ]')
PUNCT = re.compile(r'[^\w\s]|_')


def normalize_arabic(text):
    """Standard ASR scoring normalisation; also applied to the reference."""
    text = unicodedata.normalize('NFKC', text).casefold()
    text = DIACRITICS.sub('', text)
    text = re.sub('[آأإٱ]', 'ا', text)  # alef forms
    text = text.replace('ى', 'ي').replace('ة', 'ه')  # alef maqsura, ta marbuta
    text = PUNCT.sub(' ', text)
    return ' '.join(text.split())


def edits(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))
    for i, ref in enumerate(reference, 1):
        current = [i]
        for j, hyp in enumerate(hypothesis, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ref != hyp)))
        previous = current
    return previous[-1]


# Production = backend/speech/transcriber.py today (automatic language).
CONFIGS = {
    'production_auto_beam1': dict(language=None, beam_size=1, best_of=1, temperature=0.0),
    'hint_beam1': dict(language='ar', beam_size=1, best_of=1, temperature=0.0),
    'hint_beam5': dict(language='ar', beam_size=5, best_of=1, temperature=0.0),
    'hint_beam5_fallback': dict(language='ar', beam_size=5, best_of=5,
                                   temperature=(0.0, 0.2, 0.4, 0.6), compression_ratio_threshold=2.4,
                                   log_prob_threshold=-1.0, no_speech_threshold=0.6),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--language', choices=['ar', 'fr', 'en'], default='ar')
    parser.add_argument('--clips', default=None, help='default data/audit/fleurs-<language>')
    parser.add_argument('--model', action='append', default=[],
                        help='local CTranslate2 Whisper folder (repeatable); default models/whisper-base')
    parser.add_argument('--config', action='append', choices=sorted(CONFIGS), default=[])
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--threads', type=int, default=4, help='production uses 4 CPU threads')
    args = parser.parse_args()
    folder = Path(args.clips or ROOT / f'data/audit/fleurs-{args.language}')
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    items = manifest['items'][:args.limit or None]
    audio = {item['file']: decode_audio((folder / item['file']).read_bytes()) for item in items}
    destination = ROOT / f'data/audit/{"arabic" if args.language == "ar" else args.language}-stt-results.json'
    report = json.loads(destination.read_text(encoding='utf-8')) if destination.exists() else {}
    report.update({'material': {k: manifest[k] for k in ('source', 'license', 'speech')},
                   'clips': len(items), 'audio_seconds': round(sum(len(a) for a in audio.values()) / 16000, 1),
                   'normalisation': 'NFKC, no diacritics/tatweel, alef/ya/ta-marbuta unified, no punctuation'})
    report.setdefault('runs', {})
    for model_path in args.model or [str(ROOT / 'models/whisper-base')]:
        loaded = time.perf_counter()
        model = WhisperModel(model_path, device='cpu', compute_type='int8', cpu_threads=args.threads,
                             num_workers=1, local_files_only=True)
        load_seconds = round(time.perf_counter() - loaded, 2)
        for name in args.config or list(CONFIGS):
            word_edits = words = char_edits = chars = 0
            seconds, rtf, detected, samples = [], [], [], []
            for item in items:
                started = time.perf_counter()
                segments, info = model.transcribe(audio[item['file']], task='transcribe',
                                                  condition_on_previous_text=False, vad_filter=False,
                                                  **{**CONFIGS[name], **({'language': args.language} if CONFIGS[name]['language'] else {})})
                text = ' '.join(s.text.strip() for s in segments).strip()
                elapsed = time.perf_counter() - started
                seconds.append(elapsed); rtf.append(elapsed / item['seconds']); detected.append(info.language)
                ref, hyp = normalize_arabic(item['reference']), normalize_arabic(text)
                w = edits(ref.split(), hyp.split()); c = edits(ref.replace(' ', ''), hyp.replace(' ', ''))
                word_edits += w; words += len(ref.split()); char_edits += c; chars += len(ref.replace(' ', ''))
                if len(samples) < 4:
                    samples.append({'file': item['file'], 'reference': item['reference'], 'hypothesis': text,
                                    'wer': round(w / max(1, len(ref.split())), 3)})
            key = f'{Path(model_path).name}:{name}'
            report['runs'][key] = {
                'model': Path(model_path).name, 'settings': {k: str(v) for k, v in CONFIGS[name].items()},
                'cpu_threads': args.threads, 'load_seconds': load_seconds,
                'wer': round(word_edits / words, 3), 'cer': round(char_edits / chars, 3),
                'detected_arabic': f'{detected.count("ar")}/{len(detected)}',
                'median_seconds': round(statistics.median(seconds), 2),
                'median_real_time_factor': round(statistics.median(rtf), 3),
                'samples': samples}
            print(key, json.dumps({k: v for k, v in report['runs'][key].items() if k != 'samples'}), flush=True)
            destination.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding='utf-8')
        del model


if __name__ == '__main__':
    main()
