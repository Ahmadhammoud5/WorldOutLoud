"""Pre-generate the natural voice (Kokoro) for every fixed warning and notice, and measure it.

The backend does this by itself in the background when a session starts (voice_cache.py); running it once by hand
fills the disk cache (ignored data/runtime/voice-cache) before the first walk, and reports per-phrase synthesis time
(new phrase) and the time to serve a cached one. Phrases are fixed templates (awareness.py), no user data.
"""
import json
import statistics
import time

from backend.integration import kokoro
from backend.integration.voice_cache import NaturalPhrases, warning_phrases


def main():
    voice = kokoro.KokoroVoice()
    lock_free = lambda text, language: voice.synthesize(text, language)
    phrases = NaturalPhrases(lock_free, lambda language: f'kokoro-{kokoro.VOICES[language][0]}-v1' if language in kokoro.VOICES else None)
    report = {}
    for language in kokoro.VOICES:
        texts = warning_phrases(language)
        made, cached = [], []
        for text in texts:
            started = time.perf_counter()
            fresh = phrases.get(text, language) is None
            phrases.wait(text, language, 30)
            (made if fresh else cached).append(time.perf_counter() - started)
        served = []
        for text in texts[:20]:
            phrases.memory.clear()
            started = time.perf_counter(); phrases.get(text, language); served.append(time.perf_counter() - started)
        summary = lambda values: values and {'median_ms': round(1000 * statistics.median(values)), 'max_ms': round(1000 * max(values)), 'n': len(values)}
        report[language] = {'phrases': len(texts), 'synthesized_now': summary(made), 'already_cached': summary(cached),
                            'served_from_disk': summary(served)}
        print(language, json.dumps(report[language]), flush=True)


if __name__ == '__main__':
    main()
