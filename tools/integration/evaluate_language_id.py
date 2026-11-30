"""Spoken-language identification in automatic mode (no language hint): what does Whisper decide, and what does
the answer-language rule (backend/speech/transcriber.py ``choose_language``) decide from it?

Audio, local only: short Lebanese/Levantine questions spoken by the project's Piper Arabic voice, FLEURS Arabic
read speech already under ignored data/audit/fleurs-ar, and English (Windows voice) / French (Piper) questions from
the latency benchmark (ignored data/audit/latency/audio). Synthetic voices are not real people: real accents may
differ. Runs Whisper on the CPU (does not disturb a running backend). Output: ignored data/audit/language-id.json.
"""
import argparse
import json
from pathlib import Path
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
LEBANESE = ['شو في قدامي؟', 'في حدا قدامي؟', 'شو مكتوب عالباب؟', 'وين الكرسي؟', 'قديش في كراسي؟', 'شو لون الطاولة؟',
            'في شي عطريقي؟', 'خبرني شو في حواليي.', 'شو هيدا؟', 'فيك تقرالي شو مكتوب؟']
FRENCH = ["Qu'est-ce qu'il y a devant moi ?", 'Il y a quoi devant moi ?', "C'est quoi, ça ?", 'Où est la chaise ?',
          "Qu'est-ce qui est écrit sur la bouteille ?", 'Combien de chaises il y a ?', 'La porte est ouverte ?',
          "Décris ce qui m'entoure.", 'Il y a quelqu’un ?', 'Je peux passer ?']


def spoken(texts, language, kind, folder):
    from backend.integration.speech import LocalSpeech
    out = ROOT / 'data/audit/latency' / folder
    out.mkdir(parents=True, exist_ok=True)
    speech, files = None, []
    for index, text in enumerate(texts):
        path = out / f'{index:02d}.wav'
        if not path.is_file():
            speech = speech or LocalSpeech()
            path.write_bytes(speech.synthesize(text, language)[0])
        files.append((language, kind, path, text))
    return files


def lebanese_audio():
    return spoken(LEBANESE, 'ar', 'lebanese', 'lebanese')


def samples():
    files = lebanese_audio() + spoken(FRENCH, 'fr', 'french', 'french')
    files += [('ar', 'fleurs', path, None) for path in sorted((ROOT / 'data/audit/fleurs-ar').glob('*.wav'))]
    for path in sorted((ROOT / 'data/audit/latency/audio').glob('*.wav')):
        if path.name[:2] in ('en', 'fr'):
            files.append((path.name[:2], 'question', path, None))
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', default='whisper-base')
    parser.add_argument('--prior', default=None, help='session language used as the prior (e.g. ar)')
    args = parser.parse_args()
    from faster_whisper import WhisperModel
    from backend.speech.transcriber import choose_language, decode_audio
    model = WhisperModel(str(ROOT / 'models' / args.model), device='cpu', compute_type='int8')
    rows = []
    for expected, kind, path, text in samples():
        audio = decode_audio(path.read_bytes())
        segments, info = model.transcribe(audio, beam_size=1, temperature=0.0, condition_on_previous_text=False)
        heard = ' '.join(s.text.strip() for s in segments).strip()
        probs = dict(info.all_language_probs or [])
        chosen = choose_language(info.language, probs, heard, prior=args.prior)
        rows.append({'expected': expected, 'kind': kind, 'file': path.name, 'whisper': info.language,
                     'whisper_p': round(info.language_probability, 2), 'chosen': chosen, 'heard': heard[:80],
                     'p_ar': round(probs.get('ar', 0), 3), 'p_en': round(probs.get('en', 0), 3), 'p_fr': round(probs.get('fr', 0), 3)})
    summary = {}
    for kind in sorted({r['kind'] for r in rows}):
        for expected in ('ar', 'en', 'fr'):
            group = [r for r in rows if r['kind'] == kind and r['expected'] == expected]
            if group:
                summary[f'{kind}/{expected}'] = {'n': len(group), 'whisper_correct': sum(r['whisper'] == expected for r in group),
                                                 'chosen_correct': sum(r['chosen'] == expected for r in group),
                                                 'whisper_said': sorted({r['whisper'] for r in group})}
    out = ROOT / 'data/audit/language-id.json'
    out.write_text(json.dumps({'model': args.model, 'prior': args.prior, 'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1),
                   encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for r in rows:
        if r['whisper'] != r['expected'] or r['chosen'] != r['expected']:
            print(r['kind'], r['file'], 'expected', r['expected'], 'whisper', r['whisper'], r['whisper_p'], '-> chosen', r['chosen'],
                  'p(ar/en/fr)', r['p_ar'], r['p_en'], r['p_fr'], '|', r['heard'])


if __name__ == '__main__':
    main()
