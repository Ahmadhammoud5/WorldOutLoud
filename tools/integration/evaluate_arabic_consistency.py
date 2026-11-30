"""Does an Arabic-mode answer stay Arabic? Real Qwen3-VL through the production answer path (2026-11-23).

Production prompt (EvidenceVision, SYSTEM_PROMPT), streaming exactly as live answers are streamed
(each released sentence is recorded, because a sentence is spoken as soon as it is released), real
YOLO26n detections on public COCO photos (ignored data/audit/coco) plus two synthetic text images
(a bottle label and a door sign, drawn here; no private images). Conditions that could pull the
answer into English: Levantine wording, earlier English conversation turns, English OCR text,
long descriptions, follow-ups. Each case runs ``--repeat`` times (Qwen samples at temperature 0.2,
so a failure can be intermittent). Questions are written text (no STT): with an Arabic hint Whisper is
forced to Arabic (backend/speech/transcriber.py), so the answer language is decided by the VLM.

Output: ignored data/audit/arabic-consistency-<label>.json.
Run: python -m tools.integration.evaluate_arabic_consistency --label before
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import time

import cv2
import httpx
import numpy as np
from ollama import AsyncClient

from backend.ai.ollama_client import VisualAssistant
from backend.integration.language import script_language
from backend.integration.routes import EvidenceVision
from tools.integration.evaluate_answers import live_objects

ROOT = Path(__file__).resolve().parents[2]
EN_HISTORY = [
    {'question': 'What is in front of me?', 'answer': 'I can see a wooden table with two chairs in the middle.', 'evidence_mode': 'current', 'age_seconds': 40},
    {'question': 'What colour is the chair?', 'answer': 'The chair is dark brown.', 'evidence_mode': 'current', 'age_seconds': 25},
    {'question': 'Is there a window?', 'answer': 'Yes, there is a large window on the right.', 'evidence_mode': 'current', 'age_seconds': 10},
]
AR_HISTORY = [{'question': 'شو في قدامي؟', 'answer': 'أرى طاولة خشبية وكرسيين في الوسط.', 'evidence_mode': 'current', 'age_seconds': 20}]
# (image, question, condition)
CASES = [
    ('coco:139', 'شو في قدامي؟', 'levantine'),
    ('coco:139', 'ما الذي أمامي؟', 'msa'),
    ('coco:4495', 'صف المكان.', 'describe_long'),
    ('coco:4495', 'شو في قدامي؟', 'english_history'),
    ('coco:13923', 'هل يوجد كرسي؟', 'english_history'),
    ('coco:1993', 'هل الباب مفتوح؟', 'msa'),
    ('coco:1993', 'وين الباب؟', 'levantine'),
    ('coco:802', 'ما لون الثلاجة؟', 'msa'),
    ('coco:802', 'وشو كمان في؟', 'follow_up_arabic_history'),
    ('coco:632', 'في سرير؟', 'levantine'),
    ('bottle', 'شو مكتوب عالقنينة؟', 'english_ocr'),
    ('bottle', 'شو كان مكتوب عالقنينة؟', 'english_ocr_past'),
    ('bottle', 'قديش سعة القنينة؟', 'english_ocr'),
    ('bottle', 'اقرألي اللي مكتوب.', 'english_ocr_english_history'),
    ('sign', 'شو مكتوب عالباب؟', 'english_ocr'),
    ('sign', 'ما رقم الغرفة؟', 'english_ocr'),
    ('sign', 'صف لي اللافتة بالتفصيل.', 'describe_long_english_ocr'),
    ('coco:4495', 'ماذا ترى؟', 'english_history'),
    ('coco:13923', 'هل طريقي خالٍ؟', 'path_english_history'),
    ('coco:139', 'كم كرسي في؟', 'english_history'),
]


REWRITES = [
    ('I can see a couch on the right and a TV in the middle.', []),
    ('The bottle says NATURAL MINERAL WATER, 500 ml.', ['NATURAL MINERAL WATER']),
    ('The door sign says LABORATORY 204.', ['LABORATORY 204']),
    ("There's a chair in the middle. It may be in your way.", []),
    ('I see three chairs and a wooden table on the left.', []),
    ('The label shows EXP 12/2027.', ['EXP 12/2027']),
]


def synthetic(kind):
    """Plain drawn test images with English text (no people, no private content)."""
    image = np.full((720, 1280, 3), (190, 200, 205), np.uint8)
    if kind == 'bottle':
        cv2.rectangle(image, (520, 80), (760, 660), (235, 225, 200), -1)          # bottle body
        cv2.rectangle(image, (590, 30), (690, 80), (40, 110, 200), -1)            # cap
        cv2.rectangle(image, (520, 300), (760, 470), (200, 90, 30), -1)           # label
        for y, text, scale in ((345, 'NATURAL', 1.0), (385, 'MINERAL WATER', 0.8), (440, '500 ml', 1.0)):
            cv2.putText(image, text, (535, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)
        ocr = 'NATURAL MINERAL WATER 500 ml'
    else:
        cv2.rectangle(image, (430, 60), (850, 720), (60, 80, 120), -1)            # door
        cv2.circle(image, (800, 420), 14, (30, 180, 220), -1)                     # handle
        cv2.rectangle(image, (500, 160), (780, 260), (245, 245, 245), -1)         # plate
        cv2.putText(image, 'LABORATORY', (515, 205), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (20, 20, 20), 2, cv2.LINE_AA)
        cv2.putText(image, '204', (600, 248), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 3, cv2.LINE_AA)
        ocr = 'LABORATORY 204'
    return image, ocr


class Provider:
    def __init__(self, objects, ocr=None, history=None, stored=False):
        self.supplied = None; self.mode = 'historical' if stored else 'current'; self.sampled_at = 'now'; self.language = 'ar'
        perception = {'objects': [{'label': o['label'], 'confidence': o['confidence']} for o in objects], 'ocr_text': ocr} if ocr else None
        self.provenance = {'source': 'stored' if stored else 'live', 'age_seconds': 0.4, 'perception': perception,
                           'live_objects': objects, 'facing': 'unknown'}
        self.history = history or []


async def main(label, repeat):
    from backend.mira.detectors import Detector
    detector = Detector('yolo26n', device='cpu', confidence=0.5)
    results = []
    async with AsyncClient(host='http://127.0.0.1:11434', timeout=httpx.Timeout(180, connect=5), trust_env=False) as client:
        assistant = VisualAssistant(client, 'qwen3-vl:4b-instruct')
        for run in range(repeat):
            for source, question, condition in CASES:
                if source.startswith('coco:'):
                    image, ocr = cv2.imread(str(ROOT / f'data/audit/coco/{int(source[5:]):012d}.jpg')), None
                else:
                    image, ocr = synthetic(source)
                history = (EN_HISTORY if 'english_history' in condition else AR_HISTORY if 'arabic_history' in condition else [])
                provider = Provider(live_objects(detector, image), ocr if 'ocr' in condition else None, history,
                                    stored=condition.endswith('_past'))
                vision = EvidenceVision(assistant, provider)
                phrases = []

                async def collect(text):
                    phrases.append(text)
                vision.on_phrase = collect
                started = time.perf_counter()
                answer = await vision.answer(cv2.imencode('.jpg', image)[1].tobytes(), question)
                seconds = time.perf_counter() - started
                item = {'run': run, 'image': source, 'condition': condition, 'question': question, 'answer': answer,
                        'answer_language': script_language(answer, quoted=[ocr] if ocr else ()),
                        'phrases': phrases, 'phrase_languages': [script_language(p, quoted=[ocr] if ocr else ()) for p in phrases],
                        'correction': getattr(vision, 'language_correction', None), 'seconds': round(seconds, 2)}
                item['arabic'] = item['answer_language'] in ('ar', 'none') and all(lang in ('ar', 'none') for lang in item['phrase_languages'])
                results.append(item)
                print(json.dumps({k: item[k] for k in ('run', 'condition', 'question', 'answer', 'answer_language', 'phrase_languages', 'correction', 'seconds')},
                                 ensure_ascii=False), flush=True)
        # The correction path on its own: English answers rewritten into Arabic; names/numbers must survive.
        rewrites = []
        for text, keep in REWRITES:
            started = time.perf_counter()
            out = await assistant.rewrite(text, 'ar', keep=keep)
            kept = all(k in out for k in keep) and all(n in out for n in re.findall(r'\d+', text))
            rewrites.append({'english': text, 'arabic': out, 'language': script_language(out, quoted=keep),
                             'names_and_numbers_kept': kept, 'seconds': round(time.perf_counter() - started, 2)})
            print(json.dumps(rewrites[-1], ensure_ascii=False), flush=True)
    failures = [r for r in results if not r['arabic']]
    summary = {'label': label, 'answers': len(results), 'arabic_throughout': len(results) - len(failures),
               'not_arabic': len(failures), 'failures_by_condition': {c: sum(r['condition'] == c for r in failures) for c in {r['condition'] for r in failures}},
               'non_arabic_sentences_released_to_speech': sum(lang not in ('ar', 'none') for r in results for lang in r['phrase_languages']),
               'corrections': sum(bool(r['correction']) for r in results),
               'median_seconds': sorted(r['seconds'] for r in results)[len(results) // 2],
               'rewrites_arabic': sum(r['language'] == 'ar' for r in rewrites), 'rewrites': len(rewrites),
               'rewrites_keeping_names_and_numbers': sum(r['names_and_numbers_kept'] for r in rewrites),
               'median_rewrite_seconds': sorted(r['seconds'] for r in rewrites)[len(rewrites) // 2]}
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    (ROOT / f'data/audit/arabic-consistency-{label}.json').write_text(json.dumps({'summary': summary, 'results': results}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', default='run')
    parser.add_argument('--repeat', type=int, default=2)
    args = parser.parse_args()
    asyncio.run(main(args.label, args.repeat))
