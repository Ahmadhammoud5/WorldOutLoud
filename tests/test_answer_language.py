"""Arabic questions must get Arabic answers (2026-11-26 bug: "شو في قدامي؟" answered in English).

Root cause measured with Whisper Base in automatic mode: short Lebanese questions were detected as Latin, Spanish
or Portuguese; a language WorldOutLoud does not answer in disabled the language directive, the per-sentence check and
the correction, so Qwen's English answer was spoken. Fixtures only (no models).
"""
import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from backend.integration import routes
from backend.speech.transcriber import SpeechTranscriber, choose_language
from tests.test_ai_improvements import FakeVision, provider


class ChooseLanguageTests(unittest.TestCase):
    def test_arabic_letters_mean_arabic_whatever_whisper_guessed(self):
        self.assertEqual(choose_language('fa', {'fa': 0.6, 'ar': 0.2}, 'شو في قدامي'), 'ar')
        self.assertEqual(choose_language('ur', {'ur': 0.9}, 'شو هيدا؟'), 'ar')

    def test_only_supported_languages_and_the_selected_one_breaks_ties(self):
        # Measured: "شو في قدامي؟" -> Whisper 'la' 0.13 ("She offered pedami."), p(ar) 0.131 > p(fr) 0.073 > p(en) 0.061.
        self.assertEqual(choose_language('la', {'la': 0.13, 'ar': 0.131, 'en': 0.061, 'fr': 0.073}, 'She offered pedami.'), 'ar')
        # Measured: "وين الكرسي؟" -> 'es' 0.73, p(en) 0.083 > p(ar) 0.032. Whisper could not place it in English or French
        # (both < 0.2) and the text is neither: Arabic whatever language is selected (it was English before).
        probs = {'es': 0.73, 'en': 0.083, 'ar': 0.032, 'fr': 0.002}
        for prior in (None, 'en', 'fr', 'ar'):
            self.assertEqual(choose_language('es', probs, 'web en el corci.', prior=prior), 'ar')
        # A confidently detected other language still wins over the selected one.
        self.assertEqual(choose_language('en', {'en': 0.95, 'ar': 0.01}, 'What is in front of me?', prior='ar'), 'en')
        self.assertEqual(choose_language('fr', {'fr': 0.9, 'en': 0.05}, "Qu'y a-t-il devant moi ?", prior='ar'), 'fr')
        self.assertEqual(choose_language('de', {}, 'Was ist das?', prior='ar'), 'ar')

    def test_what_was_said_outranks_the_selected_language(self):
        # 2026-11-26 report: "Qu'est-ce qu'il y a devant moi ?" answered in English. With English selected, a moderately
        # confident French detection lost to the 3x prior (0.25 x 3 > 0.45); a clearly French transcript now decides.
        probs = {'fr': 0.45, 'en': 0.25, 'ar': 0.01}
        self.assertEqual(choose_language('fr', probs, "Qu'est-ce qu'il y a devant moi ?", prior='en'), 'fr')
        self.assertEqual(choose_language('fr', probs, 'Il y a quoi devant moi ?', prior='ar'), 'fr')
        # A confident detection is not overruled by the selected language either (text undecided: "Où est la chaise ?").
        self.assertEqual(choose_language('fr', {'fr': 0.6, 'en': 0.3}, 'Où chaise ?', prior='en'), 'fr')
        # And the same for English asked while French or Arabic is selected.
        self.assertEqual(choose_language('en', {'en': 0.4, 'fr': 0.2}, 'What is in front of me?', prior='fr'), 'en')

    def test_multilingual_session_lebanese_is_not_answered_in_the_selected_language(self):
        # 2026-11-26 phone report: "شو في قدامي؟" answered in English with "understand several languages" on and an
        # English session: la 0.13, ar 0.131, fr 0.073, en 0.061 x 3 (prior) = 0.183 made it English.
        probs = {'la': 0.133, 'it': 0.132, 'ar': 0.131, 'en': 0.061, 'fr': 0.073}
        for prior in ('en', 'fr', 'ar'):
            self.assertEqual(choose_language('la', probs, 'She offered pedami.', prior=prior), 'ar')

    def test_french_heard_as_another_romance_language_stays_french(self):
        # Measured on noisy French (SNR 5-10 dB): Whisper named Italian/Spanish/Hindi, French still above Arabic.
        self.assertEqual(choose_language('it', {'it': 0.33, 'es': 0.29, 'fr': 0.117, 'en': 0.087, 'ar': 0.004},
                                         "che s'è che ti fì sulla botteiga?", prior='en'), 'fr')
        self.assertEqual(choose_language('es', {'es': 0.16, 'fr': 0.103, 'ar': 0.098, 'en': 0.015}, '¿Y viaquelta?', prior='ar'), 'fr')
        # English or French with a real probability is still decided by the probabilities, not forced to Arabic.
        self.assertEqual(choose_language('it', {'it': 0.26, 'fr': 0.24, 'en': 0.08, 'ar': 0.002}, 'Diment!', prior='fr'), 'fr')

    def test_written_language_needs_clear_function_words(self):
        from backend.integration.language import written_language
        self.assertEqual(written_language("Qu'est-ce qu'il y a devant moi ?"), 'fr')
        self.assertEqual(written_language('Is there a chair in front of me?'), 'en')
        self.assertIsNone(written_language('Bonjour'))            # too little evidence: Whisper's probabilities decide
        self.assertIsNone(written_language('شو في قدامي؟'))


class ElisionTests(unittest.TestCase):
    """2026-11-28: apostrophes of French elisions were read as single quotation marks, so the words between them
    were removed and "Qu'est-ce que j'ai vu tout à l'heure ?" no longer read as French."""

    def test_french_questions_with_elisions_read_as_french(self):
        from backend.integration.language import written_language
        for question in ("Qu'est-ce que j'ai vu tout à l'heure ?", "Qu'est-ce qu'il y a devant moi ?",
                         "Est-ce que tu peux me dire ce que j'ai vu tout à l'heure ?", "Qu'est-ce qui est écrit sur l'étiquette ?"):
            self.assertEqual(written_language(question), 'fr', question)

    def test_an_uncertain_detection_no_longer_falls_back_to_the_session_language(self):
        # Whisper unsure between French and English (accented speech), English session: the words decide.
        for prior in ('en', 'fr', 'ar'):
            self.assertEqual(choose_language('en', {'en': 0.41, 'fr': 0.36, 'ar': 0.02}, "Qu'est-ce que j'ai vu tout à l'heure ?", prior), 'fr')
            self.assertEqual(choose_language('fr', {'fr': 0.40, 'en': 0.35}, "What's that? It's what I saw earlier.", prior), 'en')

    def test_real_quotations_are_still_ignored_in_answers(self):
        from backend.integration.language import matches, script_language
        self.assertEqual(script_language("Je vois un panneau 'EXIT THIS WAY' sur la porte."), 'fr')
        self.assertEqual(script_language("I can't see what's there, it's dark."), 'en')
        self.assertFalse(matches("I can't see what's there, it's dark.", 'fr'))
        self.assertFalse(matches("Je vois qu'il y a une chaise, c'est à droite.", 'en'))
        self.assertTrue(matches("على الباب مكتوب 'ROOM 204'.", 'ar'))


class FakeAutoWhisper:
    """Automatic mode returns a wrong language first; a forced language returns text in that language."""
    def __init__(self, path):
        self.path, self.calls = path, []
        self.model = SimpleNamespace(model_is_loaded=True, unload_model=lambda: None, load_model=lambda: None)

    def transcribe(self, audio, **options):
        language = options['language']
        self.calls.append(language)
        if language is None:
            info = SimpleNamespace(language='la', language_probability=0.13,
                                   all_language_probs=[('la', 0.13), ('ar', 0.131), ('fr', 0.073), ('en', 0.061)])
            return iter([SimpleNamespace(text='She offered pedami.')]), info
        text = {'ar': 'شو في قدامي؟', 'en': 'What is in front of me?'}.get(language, 'x')
        return iter([SimpleNamespace(text=text)]), SimpleNamespace(language=language, language_probability=1.0, all_language_probs=None)


class AutomaticTranscriptionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict('os.environ', {'WOL_WHISPER_DEVICE': 'cpu'}))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for name in ('model.bin', 'config.json', 'tokenizer.json', 'vocabulary.txt'):
            (root / name).write_bytes(b'x')
        self.enterContext(patch.object(SpeechTranscriber, '_load', staticmethod(FakeAutoWhisper)))
        self.enterContext(patch('backend.speech.transcriber.decode_audio', return_value=np.ones(16000, np.float32)))
        self.transcriber = SpeechTranscriber(root, 'faster-whisper-base')

    def test_a_wrong_automatic_language_is_corrected_and_transcribed_again(self):
        result = self.transcriber.transcribe(b'audio', allowed=('en', 'fr', 'ar'), prior='ar')
        self.assertEqual((result.language, result.text), ('ar', 'شو في قدامي؟'))
        self.assertEqual(self.transcriber._model.calls, [None, 'ar'])

    def test_the_detection_is_reported_for_diagnostics(self):
        result = self.transcriber.transcribe(b'audio', allowed=('en', 'fr', 'ar'), prior='en')
        self.assertEqual(result.detection, {'whisper': 'la', 'whisper_probability': 0.13,
                                            'supported': {'en': 0.061, 'fr': 0.073, 'ar': 0.131}, 'prior': 'en',
                                            'chosen': 'ar', 'redecoded': True})
        self.assertNotIn('detection', result.model_dump())                                # /transcribe shape unchanged
        self.assertIsNone(self.transcriber.transcribe(b'audio', language='fr').detection)  # a hint: nothing detected

    def test_legacy_automatic_mode_and_hints_are_unchanged(self):
        self.assertEqual(self.transcriber.transcribe(b'audio').language, 'la')            # /transcribe contract
        self.assertEqual(self.transcriber.transcribe(b'audio', language='ar').text, 'شو في قدامي؟')
        self.assertEqual(self.transcriber._model.calls, [None, 'ar'])                   # no second pass


class AnswerLanguageTests(unittest.TestCase):
    def run_answer(self, whisper_language, session_language, answer, rewrite=None, question='شو في قدامي؟'):
        fake = FakeVision(answer, rewrite)
        scoped = provider(whisper_language)
        scoped.session_language = session_language
        vision = routes.EvidenceVision(fake, scoped)
        released = []

        async def collect(text):
            released.append(text)
        vision.on_phrase = collect
        result = asyncio.run(vision.answer(b'jpeg', question))
        return result, released, vision, fake

    def test_unsupported_whisper_language_uses_the_selected_language_and_never_speaks_english(self):
        answer, released, vision, fake = self.run_answer('la', 'ar', 'There is a chair and a table in front of you.',
                                                         rewrite='في كرسي وطاولة قدامك.')
        self.assertEqual(vision.answer_language, 'ar')
        self.assertIn('reply only in Arabic', fake.prompts[0])          # the Arabic directive is in the prompt
        self.assertEqual(released, [])                                  # the English sentence never reached speech
        self.assertEqual(answer, 'في كرسي وطاولة قدامك.')               # corrected text-only (no new image inference)
        self.assertEqual(fake.rewrites[0][1], 'ar')
        self.assertEqual(vision.language_correction, 'rewritten')

    def test_streamed_arabic_sentences_are_released_and_an_english_one_stops_the_stream(self):
        answer, released, vision, _ = self.run_answer('ar', 'ar', 'في كرسي قدامك. وفي طاولة عاليمين. There is also a door.',
                                                      rewrite='في كرسي قدامك. وفي طاولة عاليمين. وفي باب كمان.')
        self.assertEqual(released, ['في كرسي قدامك.', 'وفي طاولة عاليمين.'])   # validated one by one, English held back
        self.assertEqual(answer, 'في كرسي قدامك. وفي طاولة عاليمين. وفي باب كمان.')

    def test_arabic_answer_quoting_english_bottle_text_is_kept(self):
        answer, released, _, fake = self.run_answer('ar', 'ar', 'مكتوب على القنينة «Spring Water 500 ml».')
        self.assertEqual(answer, 'مكتوب على القنينة «Spring Water 500 ml».')
        self.assertEqual(released, [answer])
        self.assertEqual(fake.rewrites, [])

    def test_english_and_french_sessions_are_unchanged(self):
        answer, released, vision, _ = self.run_answer('en', 'en', 'I can see a chair and a table.', question='What is in front of me?')
        self.assertEqual((answer, vision.answer_language, released), ('I can see a chair and a table.', 'en', [answer]))
        answer, _, vision, _ = self.run_answer(None, 'fr', 'Je vois une chaise et une table.', question="Qu'y a-t-il devant moi ?")
        self.assertEqual((answer, vision.answer_language), ('Je vois une chaise et une table.', 'fr'))

    def test_an_explicit_request_still_wins(self):
        _, _, vision, _ = self.run_answer('ar', 'ar', 'There is a chair.', question='جاوبني بالانجليزي، شو في قدامي؟')
        self.assertEqual(vision.answer_language, 'en')


if __name__ == '__main__':
    unittest.main()


class MixedLanguageAndWarningLanguageTests(unittest.TestCase):
    def test_lebanese_questions_with_borrowed_words_are_arabic(self):
        # 2026-11-27: "شو في on my right?" has more Latin letters than Arabic ones; it is still an Arabic question.
        for text, detected in (('شو في on my right?', 'en'), ('في chair قدامي؟', 'ar'), ('وين الـ door؟', 'en')):
            self.assertEqual(choose_language(detected, {'en': 0.5, 'ar': 0.3}, text, prior='en'), 'ar', text)
        self.assertEqual(choose_language('fr', {'fr': 0.6}, "Est-ce qu'il y a a chair devant moi?", prior='ar'), 'fr')
        self.assertEqual(choose_language('en', {'en': 0.9}, 'What is on my right?', prior='ar'), 'en')

    def test_warnings_follow_the_last_clear_question_in_automatic_mode(self):
        from types import SimpleNamespace
        from backend.integration.service import SessionWorker
        worker = SimpleNamespace(authorize=lambda sid, token: {'language': 'en'})
        row = {'language': 'en'}
        self.assertEqual(SessionWorker.spoken_language(worker, 's', row), 'en')        # before any question: the session
        SessionWorker.set_spoken_language(worker, 's', 't', 'ar')
        self.assertEqual(SessionWorker.spoken_language(worker, 's', row), 'ar')        # after a clear Arabic question
        SessionWorker.set_spoken_language(worker, 's', 't', 'es')                      # never an unsupported language
        self.assertEqual(SessionWorker.spoken_language(worker, 's', row), 'ar')
