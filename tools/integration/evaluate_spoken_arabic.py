"""Arabic register check: are the spoken phrases understood when Piper says them? (SYNTHETIC proxy)

Each phrase is synthesised with the project's Piper Arabic voice (ar_JO-kareem, with its bundled
MSA diacritizer) and transcribed by the project's Whisper (the Arabic model the app uses), then
the character error rate against the written phrase is computed after Arabic normalisation.
Lower CER = the synthetic voice pronounced it in a way an Arabic speech model recognises.

This is NOT a human listening test and says nothing about dialect preference; it only checks
that the chosen wording is pronounced intelligibly by this voice. Results: ignored
data/audit/spoken-arabic.json. No audio is kept.
"""
import json
from pathlib import Path

from backend.integration.memory import normalized
from backend.integration.speech import LocalSpeech
from backend.speech.transcriber import SpeechTranscriber
from tools.integration.evaluate_stt import normalize_arabic

ROOT = Path(__file__).resolve().parents[2]
# Previous (Levantine colloquial) wording and the new simple Modern Standard Arabic wording.
PAIRS = [
    ('انتبه، في كرسي قدامك.', 'كرسي أمامك.'),
    ('انتبه، في كنبة قدامك عاليسار.', 'أريكة أمامك، على يسارك.'),
    ('انتبه، في تخت عيمين الصورة.', 'يوجد سرير على اليمين.'),
    ('انتبه، في بسكليت بنص الصورة.', 'يوجد دراجة في الوسط.'),
    ('انتبه، الطاولة عم تقرب على ما يبدو.', 'الطاولة تقترب.'),
    ('انتبه، في شي كتير قريب من الكاميرا.', 'يوجد شيء قريب جدًا.'),
    ('اللافتة اللي شفتها من حوالي تلات دقايق كان مكتوب عليها: غرفة مية وأربعة.',
     'قبل 3 دقائق تقريبًا، رأيت لافتة. كان مكتوبًا عليها: غرفة 104.'),
    ('ما عندي لافتة مسجلة بتطابق سؤالك. يمكن الكاميرا ما لقطتها بوضوح.', 'لا أتذكر أنني رأيت لافتة كهذه. ربما لم أرها بوضوح.'),
]


def cer(reference, hypothesis):
    # Number words and digits count as the same (Whisper writes either).
    a, b = (normalized(normalize_arabic(t)).replace(' ', '') for t in (reference, hypothesis))
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (x != y)))
        previous = current
    return previous[-1] / max(len(a), 1)


def main():
    speech, transcriber = LocalSpeech(), SpeechTranscriber()
    rows = []
    for old, new in PAIRS:
        row = {}
        for label, text in (('levantine', old), ('msa', new)):
            audio, _ = speech.synthesize(text, 'ar')
            heard = transcriber.transcribe(audio, language='ar').text
            row[label] = {'text': text, 'heard': heard, 'cer': round(cer(text, heard), 3)}
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    summary = {label: round(sum(r[label]['cer'] for r in rows) / len(rows), 3) for label in ('levantine', 'msa')}
    print(json.dumps({'mean_cer': summary, 'phrases': len(rows), 'note': 'synthetic Piper -> Whisper proxy'}))
    (ROOT / 'data/audit/spoken-arabic.json').write_text(json.dumps({'summary': summary, 'rows': rows}, ensure_ascii=False, indent=1),
                                                        encoding='utf-8')


if __name__ == '__main__':
    main()
