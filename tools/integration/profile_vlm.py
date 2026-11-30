"""Where Qwen3-VL spends its time on a spoken question (real Ollama, production prompt).

For each case the exact production context is built by EvidenceVision (same system
prompt, evidence text and task guidance as a live question), then Ollama is called
with streaming so we can see:

* prefill: Ollama's prompt_eval_duration (image encoder + prompt tokens);
* first token / first complete phrase (what streamed speech could start on);
* full answer time and generated tokens;
* optional --sizes to compare image widths (the answer text is printed for review).

Public COCO val2017 photos (CC-BY 4.0) under ignored data/audit/coco. Results go to
ignored data/audit/vlm-profile-<label>.json. No audio, no private media.
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import statistics
import time

import cv2
import httpx
from ollama import AsyncClient

from backend.ai.ollama_client import KEEP_ALIVE, SYSTEM_PROMPT
from backend.integration.routes import EvidenceVision

ROOT = Path(__file__).resolve().parents[2]
CASES = [
    (139, 'en', 'What is in front of me?'),
    (139, 'fr', "Qu'y a-t-il devant moi ?"),
    (139, 'ar', 'ما الذي أمامي؟'),
    (4495, 'en', 'Is there a chair ahead?'),
    (4495, 'en', 'Describe what is around me.'),
    (1993, 'fr', 'La porte est-elle ouverte ?'),
    (13923, 'ar', 'صف المكان.'),
    (802, 'en', 'What colour is the refrigerator?'),
]
PHRASE_END = re.compile(r'[.!?؟。]\s|[.!?؟]$|[,;،:]\s')


class Capture:
    """Stands in for VisualAssistant: records the context EvidenceVision would send."""
    model = 'qwen3-vl:4b-instruct'

    def __init__(self):
        self.prompt = None
        self.max_tokens = None

    async def answer(self, image, question, max_tokens=160):
        self.prompt, self.max_tokens = question, max_tokens
        return 'captured'


class Provider:
    def __init__(self, language):
        self.supplied = None; self.mode = 'current'; self.sampled_at = 'now'; self.language = language
        self.provenance = {'source': 'live', 'age_seconds': 0.4, 'perception': None, 'live_objects': []}


def resized_jpeg(image, width):
    if width and image.shape[1] > width:
        scale = width / image.shape[1]
        image = cv2.resize(image, (width, round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    return cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


async def one(client, model, prompt, jpeg, max_tokens):
    started = time.perf_counter()
    first_token = first_phrase = None
    text, final = '', None
    stream = await client.chat(model=model, stream=True, keep_alive=KEEP_ALIVE,
                               messages=[{'role': 'system', 'content': SYSTEM_PROMPT},
                                         {'role': 'user', 'content': prompt, 'images': [jpeg]}],
                               options={'temperature': 0.2, 'num_predict': max_tokens, 'num_ctx': 4096})
    async for part in stream:
        piece = part.message.content or ''
        if piece and first_token is None:
            first_token = time.perf_counter() - started
        text += piece
        if first_phrase is None and PHRASE_END.search(text) and len(text.split()) >= 3:
            first_phrase = time.perf_counter() - started
        if part.done:
            final = part
    total = time.perf_counter() - started
    ns = 1e9
    return {'answer': text.strip(), 'total_s': round(total, 3), 'first_token_s': round(first_token or total, 3),
            'first_phrase_s': round(first_phrase or total, 3),
            'prompt_tokens': final.prompt_eval_count, 'prefill_s': round((final.prompt_eval_duration or 0) / ns, 3),
            'generated_tokens': final.eval_count, 'generation_s': round((final.eval_duration or 0) / ns, 3),
            'load_s': round((final.load_duration or 0) / ns, 3)}


async def main(label, sizes, repeats):
    results = []
    async with AsyncClient(host='http://127.0.0.1:11434', timeout=httpx.Timeout(180, connect=5), trust_env=False) as client:
        model = Capture.model
        warm = resized_jpeg(cv2.imread(str(ROOT / 'data/audit/coco/000000000139.jpg')), 640)
        await one(client, model, 'Warm-up. One word.', warm, 4)
        for image_id, language, question in CASES:
            image = cv2.imread(str(ROOT / f'data/audit/coco/{image_id:012d}.jpg'))
            # COCO photos are ~640 px; upscale to the live 1280 px width so token counts match the webcam path.
            live = cv2.resize(image, (1280, round(image.shape[0] * 1280 / image.shape[1])), interpolation=cv2.INTER_CUBIC)
            capture = Capture()
            await EvidenceVision(capture, Provider(language)).answer(b'', question)
            for width in sizes:
                jpeg = resized_jpeg(live, width)
                for _ in range(repeats):
                    item = await one(client, model, capture.prompt, jpeg, capture.max_tokens)
                    item.update({'image': image_id, 'language': language, 'question': question, 'width': width})
                    results.append(item)
                    print(json.dumps(item, ensure_ascii=False), flush=True)
    summary = {}
    for width in sizes:
        rows = [r for r in results if r['width'] == width]
        summary[str(width)] = {key: round(statistics.median(r[key] for r in rows), 3)
                               for key in ('total_s', 'first_token_s', 'first_phrase_s', 'prefill_s', 'generation_s', 'prompt_tokens', 'generated_tokens')}
    print(json.dumps({'label': label, 'median_by_width': summary}, indent=1))
    (ROOT / f'data/audit/vlm-profile-{label}.json').write_text(
        json.dumps({'summary': summary, 'results': results}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--label', default='current')
    parser.add_argument('--sizes', default='1280', help='comma-separated image widths, e.g. 1280,960,640')
    parser.add_argument('--repeats', type=int, default=1)
    args = parser.parse_args()
    asyncio.run(main(args.label, [int(v) for v in args.sizes.split(',')], args.repeats))
