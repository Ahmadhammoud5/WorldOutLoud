"""Natural-voice warnings/notices: urgent first, never blocking the frame worker, cached once (voice_cache.py)."""
import tempfile
import threading
import time
import unittest

from backend.integration import awareness
from backend.integration.voice_cache import NaturalPhrases, warning_phrases


class FakeVoice:
    def __init__(self, seconds=0.05):
        self.seconds, self.made, self.gate = seconds, [], threading.Event()
        self.gate.set()

    def __call__(self, text, language):
        self.gate.wait(5)
        time.sleep(self.seconds)
        self.made.append(text)
        return b'RIFF' + text.encode(), 'kokoro'


def cache(voice, idle=lambda: True):
    folder = tempfile.mkdtemp()
    return NaturalPhrases(voice, lambda language: 'kokoro-test' if language in ('en', 'fr') else None, idle, folder), folder


class NaturalPhrasesTests(unittest.TestCase):
    def test_a_new_warning_is_ready_as_soon_as_it_is_made_and_then_cached(self):
        voice = FakeVoice()
        phrases, folder = cache(voice)
        started = time.perf_counter()
        phrases.request("Careful, there's a chair directly ahead.", 'en')       # frame worker: returns at once
        self.assertLess(time.perf_counter() - started, 0.02)
        self.assertEqual(phrases.wait("Careful, there's a chair directly ahead.", 'en', 2), b"RIFFCareful, there's a chair directly ahead.")
        fresh, _ = cache(voice)
        fresh.cache_dir = phrases.cache_dir                                       # a later session / server start
        self.assertIsNotNone(fresh.get("Careful, there's a chair directly ahead.", 'en'))
        self.assertEqual(voice.made.count("Careful, there's a chair directly ahead."), 1)

    def test_urgent_warnings_go_before_background_pre_generation(self):
        voice = FakeVoice(0.02)
        voice.gate.clear()                                                        # hold the worker on its first job
        phrases, _ = cache(voice)
        for text in ('notice one', 'notice two', 'notice three'):
            phrases.request(text, 'en', urgent=False)
        phrases.request('Careful, something is very close ahead.', 'en', urgent=True)
        voice.gate.set()
        phrases.wait('Careful, something is very close ahead.', 'en', 2)
        self.assertLessEqual(voice.made.index('Careful, something is very close ahead.'), 1)   # at most behind the running job

    def test_background_work_waits_while_the_user_asks_or_listens(self):
        voice, busy = FakeVoice(0.01), [True]
        phrases, _ = cache(voice, idle=lambda: not busy[0])
        phrases.request('notice one', 'en', urgent=False)
        time.sleep(0.4)
        self.assertEqual(voice.made, [])
        busy[0] = False
        time.sleep(0.6)
        self.assertEqual(voice.made, ['notice one'])

    def test_languages_without_a_natural_voice_are_never_queued(self):
        phrases, _ = cache(FakeVoice())
        phrases.request('انتبه، يوجد كرسي أمامك مباشرة.', 'ar')
        self.assertIsNone(phrases.wait('انتبه، يوجد كرسي أمامك مباشرة.', 'ar', 0.2))

    def test_the_phrase_set_covers_every_warning_the_awareness_layer_can_say(self):
        for language in ('en', 'fr'):
            texts = set(warning_phrases(language))
            for label in awareness.LABELS:
                for where in ('center', 'left', 'right'):
                    self.assertIn(awareness.phrase(label, where, language, True), texts)
                self.assertIn(awareness.phrase(label, 'center', language, True, closer=True), texts)
            self.assertIn(awareness.NEAR_PHRASES[language][True], texts)
            self.assertIn(awareness.NOTICES['connection_lost'][language], texts)
            self.assertEqual(len(texts), len(warning_phrases(language)))          # no duplicates


class SpeechRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_a_natural_warning_is_served_from_the_phrase_cache(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from backend.integration import routes
        waited = []

        async def control(name, *args):
            if name == 'speech_plan':
                return {'text': "Careful, there's a door ahead.", 'language': 'en', 'cache': True, 'audio': None,
                        'voice': 'natural', 'key': ("Careful, there's a door ahead.", 'en', 'natural')}
            return args[2]['audio']                                    # speech_deliver returns the planned audio
        phrases = SimpleNamespace(wait=lambda text, language, timeout: waited.append(timeout) or b'RIFF-natural')
        integration = SimpleNamespace(control=control, worker=SimpleNamespace(natural_phrases=phrases))
        request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(integration=integration)))
        with patch.object(routes, 'service', lambda _: integration), \
                patch('backend.integration.kokoro.available', return_value={'en': 'kokoro-af_heart'}):
            response = await routes.speech(request, 's', routes.SpeechRequest(alert_id=3, voice='natural'), 't')
        self.assertEqual((response.body, response.headers['X-WOL-Speech-Voice']), (b'RIFF-natural', 'kokoro-af_heart'))
        self.assertEqual(waited, [routes.NATURAL_WAIT])


if __name__ == '__main__':
    unittest.main()
