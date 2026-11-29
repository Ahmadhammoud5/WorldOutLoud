"""Automatic mode on the GPU: Base on the CPU detects the language, Whisper Small on the GPU writes the question.

No model files are loaded; fixture models only. Measurements: docs/evaluation/STT_COMPARISON.md (2026-11-29)."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from backend.speech import transcriber as t
from backend.speech.transcriber import SpeechTranscriber


class Detector:
    def __init__(self, language, probabilities):
        self.result, self.calls = (language, max(probabilities.values()), list(probabilities.items())), 0

    def detect_language(self, audio):
        self.calls += 1
        return self.result


class Small:
    def __init__(self, texts):
        self.texts, self.calls = texts, []

    def transcribe(self, audio, **options):
        self.calls.append((options['language'], options['beam_size']))
        return iter([type('Segment', (), {'text': self.texts.get(options['language'], '')})()]), None


class SplitTests(unittest.TestCase):
    def setUp(self):
        self.transcriber = SpeechTranscriber(Path('base'), arabic=(Path('small'), 'faster-whisper-small'))
        os.environ.pop('WOL_SPLIT_WHISPER', None)

    def split(self, detector, small, prior='en'):
        detection = {}
        text, language, model = self.transcriber._split_transcribe(
            np.zeros(16000, np.float32), (detector, small, 'faster-whisper-small'), ('en', 'fr', 'ar'), prior, detection)
        return text, language, model, detection

    def test_small_writes_in_the_detected_language_with_beam_5(self):
        small = Small({'fr': "Qu'est-ce qui était écrit sur la porte ?"})
        text, language, model, detection = self.split(Detector('fr', {'fr': 0.9, 'en': 0.05}), small)
        self.assertEqual((text, language, model), ("Qu'est-ce qui était écrit sur la porte ?", 'fr', 'faster-whisper-small'))
        # Small first wrote speculatively in the session language (English), then in the detected French.
        self.assertEqual(small.calls, [('en', 5), ('fr', 5)])
        self.assertEqual((detection['detector'], detection['chosen'], detection['redecoded'], detection['speculative']),
                         ('base-cpu', 'fr', False, False))

    def test_a_right_guess_is_written_once(self):
        small = Small({'fr': "Qu'est-ce qu'il y a à gauche ?"})
        text, language, _, detection = self.split(Detector('fr', {'fr': 0.9}), small, prior='fr')
        self.assertEqual((language, small.calls, detection['speculative']), ('fr', [('fr', 5)], True))

    def test_lebanese_detected_as_another_language_follows_the_same_rules(self):
        # Base names Latin with no real English/French probability: the rules choose Arabic (choose_language rule 3).
        small = Small({'ar': 'شو كان قدامي من شوي'})
        text, language, _, detection = self.split(Detector('la', {'la': 0.2, 'ar': 0.12, 'fr': 0.05, 'en': 0.04}), small)
        self.assertEqual((text, language), ('شو كان قدامي من شوي', 'ar'))
        self.assertEqual(small.calls[-1], ('ar', 5))

    def test_the_transcript_can_overrule_a_weak_first_choice(self):
        # Weak detection picks English first; Small's text reads clearly as French, so it is written again in French.
        small = Small({'en': "Qu'est-ce qu'il y a devant moi ?", 'fr': "Qu'est-ce qu'il y a devant moi ?"})
        _, language, _, detection = self.split(Detector('en', {'en': 0.4, 'fr': 0.35}), small, prior='en')
        self.assertEqual(language, 'fr')
        self.assertTrue(detection['redecoded'])
        self.assertEqual([c[0] for c in small.calls], ['en', 'fr'])

    def test_split_mode_is_opt_in_and_needs_cuda_and_small(self):
        with patch.object(t, 'whisper_device', lambda: ('cuda', 'int8_float16')):
            self.assertIsNone(self.transcriber._split_models())          # default off (fresh evaluation, 2026-11-29)
        with patch.dict(os.environ, {'WOL_SPLIT_WHISPER': '1'}):
            with patch.object(t, 'whisper_device', lambda: ('cpu', 'int8')):   # e.g. a Mac: Base alone, as before
                self.assertIsNone(self.transcriber._split_models())
            with patch.object(t, 'whisper_device', lambda: ('cuda', 'int8_float16')):
                with patch.object(self.transcriber, '_get_arabic_model', lambda: (object(), 'faster-whisper-base',
                                                                                   'arabic_model_skipped_low_memory')):
                    self.assertIsNone(self.transcriber._split_models())
                    self.assertEqual(self.transcriber._split_note, 'arabic_model_skipped_low_memory')
                self.transcriber.arabic = None
                self.assertIsNone(self.transcriber._split_models())

    def test_a_failing_split_falls_back_to_base_alone(self):
        class Broken:
            def detect_language(self, audio):
                raise RuntimeError('fixture GPU failure')

        class Base:
            def transcribe(self, audio, **options):
                info = type('Info', (), {'language': 'en', 'language_probability': 0.9, 'all_language_probs': [('en', 0.9)]})()
                return iter([type('Segment', (), {'text': 'What is on my left?'})()]), info
        transcriber = self.transcriber
        with patch.object(transcriber, '_split_models', lambda: (Broken(), None, 'faster-whisper-small')), \
                patch.object(transcriber, '_get_model', lambda: Base()), \
                patch.object(t, 'decode_audio', lambda data: np.ones(16000, np.float32)):
            result = transcriber.transcribe(b'audio', allowed=('en', 'fr', 'ar'))
        self.assertEqual((result.text, result.language, result.model), ('What is on my left?', 'en', 'faster-whisper-base'))
        self.assertEqual(result.detection['split_failed'], 'RuntimeError')


if __name__ == '__main__':
    unittest.main()
