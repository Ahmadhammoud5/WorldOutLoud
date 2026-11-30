"""Kokoro natural voice: phoneme mapping, batching, and (only when provisioned) a real synthesis smoke test."""
import io
import unittest
import wave

from backend.integration import kokoro


class KokoroMappingTests(unittest.TestCase):
    def test_espeak_ipa_becomes_kokoro_symbols(self):
        # misaki EspeakFallback: diphthongs and affricates are single Kokoro symbols; English drops length marks.
        self.assertEqual(kokoro.to_kokoro('klˈoʊzd sˈaɪn', 'en'), 'klˈOzd sˈIn')
        self.assertEqual(kokoro.to_kokoro('tʃˈɛɹ dʒˈʌmp', 'en'), 'ʧˈɛɹ ʤˈʌmp')
        self.assertEqual(kokoro.to_kokoro('bˈɜːd', 'en'), 'bˈɜɹd')
        # French keeps its vowels (nasal tilde included); only the shared clusters are mapped.
        self.assertEqual(kokoro.to_kokoro('dəvˈɑ̃ vˈu', 'fr'), 'dəvˈɑ̃ vˈu')

    def test_long_text_is_split_at_sentence_marks_within_the_model_limit(self):
        vocab = {'.': 4, ' ': 16, 'a': 43}
        tokens = ([43] * 300 + [4, 16]) * 3
        batches = list(kokoro._batches(tokens, vocab))
        self.assertTrue(all(len(b) <= kokoro.MAX_PHONEMES for b in batches))
        self.assertEqual(sum(len(b) for b in batches), len(tokens))
        self.assertEqual(batches[0][-1], 4)                 # cut after a full stop


@unittest.skipUnless(kokoro.available(), 'Kokoro model files or the Piper espeak-ng bridge are not provisioned here')
class KokoroSmokeTests(unittest.TestCase):
    def test_english_and_french_speech_is_produced(self):
        voice = kokoro.KokoroVoice()
        for language, text in (('en', 'There is a chair on your left.'), ('fr', 'Il y a une chaise à gauche.')):
            data, name = voice.synthesize(text, language)
            with wave.open(io.BytesIO(data)) as audio:
                seconds = audio.getnframes() / audio.getframerate()
            self.assertTrue(name.startswith('kokoro-'))
            self.assertGreater(seconds, 0.8, language)


if __name__ == '__main__':
    unittest.main()
