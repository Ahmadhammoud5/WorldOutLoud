"""Focused stabilisation (2026-11-28 phone report): the user's speaking turn holds ordinary warnings at the source,
and historical questions understand spoken time, Lebanese/French forms, object-vs-sign routing and honest misses."""
import unittest

from backend.integration.awareness import AwarenessTracker
from backend.integration.intent import BRIEF, DESCRIBE_TEXT
from backend.integration.memory import (choose, explicit_text, historical_intent, object_place_question, text_question,
                                        rank_events, time_window, visual_query, _folded_question)
from tests.test_awareness import CHAIR, STEADY, W, H, det


def run(tracker, frames, turns, start=0.0, motion=None):
    out = []
    for i, (detections, turn) in enumerate(zip(frames, turns)):
        tracker.user_turn = turn
        out.append(tracker.update(detections, W, H, start + i * 0.5, forward=True, motion=motion))
    return out


class UserTurnHoldTests(unittest.TestCase):
    def test_ordinary_warning_is_held_during_the_turn_and_said_after_it_if_still_relevant(self):
        tracker = AwarenessTracker()
        results = run(tracker, [[CHAIR]] * 6, [True, True, True, True, False, False])
        texts = [[a['text'] for a in r['alerts']] for r in results]
        self.assertEqual(texts[:4], [[], [], [], []])                      # nothing while the user speaks
        self.assertIn('held_user_turn', [c.get('decision') for r in results[:4] for c in r['candidates']])
        self.assertEqual(texts[4], ["Careful, there's a chair directly ahead."])   # still in the way: said after the turn
        self.assertEqual(texts[5], [])                                     # once only

    def test_an_obstacle_gone_during_the_turn_is_never_said_afterwards(self):
        tracker = AwarenessTracker()
        results = run(tracker, [[CHAIR]] * 3 + [[]] * 4, [True, True, True, False, False, False, False])
        self.assertEqual([a for r in results for a in r['alerts']], [])

    def test_measured_approach_still_interrupts_the_turn(self):
        tracker = AwarenessTracker()
        near, closer = det('person', 0.42, 0.45, 0.56, 0.90), det('person', 0.36, 0.25, 0.62, 0.99)
        # announced before the user starts talking, then it grows (steady camera) while they speak
        results = run(tracker, [[near]] * 2 + [[closer]] * 3, [False, False, True, True, True], motion=STEADY)
        texts = [a['text'] for r in results for a in r['alerts']]
        self.assertEqual(texts, ["Careful, there's a person directly ahead.", "Careful, you're getting closer to the person."])


class HistoricalQuestionTests(unittest.TestCase):
    def test_past_questions_in_three_languages(self):
        for question in ('Did I pass a chair five minutes ago?', 'Have you seen a bicycle?', 'Did you see a red car earlier?',
                         'What did I see two minutes ago?', 'Where did I see the bottle?', 'What was next to the chair?',
                         "Est-ce que je suis passé devant une chaise il y a cinq minutes ?", 'Avez-vous vu une voiture rouge ?',
                         "Qu'est-ce que j'ai vu il y a deux minutes ?", "As-tu vu une porte ouverte ?",
                         'مرقت حد كرسي قبل خمس دقايق؟', 'شو كان رقم الغرفة اللي مرقت حدها؟', 'شو كان مكتوب عاللافتة من شوي؟',
                         'وين شفت القنينة؟', 'شفتي سيارة حمرا من قبل؟', 'شو شفت قبل دقيقتين؟'):
            self.assertTrue(historical_intent(question), question)
        for question in ('What is in front of me?', 'Can you see a chair?', 'شو في قدامي؟', "Qu'est-ce qu'il y a devant moi ?"):
            self.assertFalse(historical_intent(question), question)

    def test_spoken_relative_time(self):
        now = 10_000.0
        for question, minutes in (('Did I pass a chair five minutes ago?', 5), ('What did I see two minutes ago?', 2),
                                  ("Qu'est-ce que j'ai vu il y a deux minutes ?", 2), ('مرقت حد كرسي قبل خمس دقايق؟', 5),
                                  ('شو شفت قبل دقيقتين؟', 2)):
            start, end, _ = time_window(_folded_question(question), now)
            self.assertLessEqual(start, now - minutes * 60, question)
            self.assertGreaterEqual(end, now - minutes * 60, question)

    def test_the_description_for_image_search_never_contains_time_or_question_words(self):
        self.assertEqual(visual_query('Did I pass a chair five minutes ago?'), 'chair')
        self.assertEqual(visual_query('What did I see two minutes ago?'), '')          # a time lookup, not an image search
        self.assertEqual(visual_query("Qu'est-ce que j'ai vu il y a deux minutes ?"), '')
        self.assertEqual(visual_query('Avez-vous vu une voiture rouge ?'), 'une voiture rouge')
        self.assertEqual(visual_query('وين شفت القنينة؟'), 'الزجاجة')   # Lebanese word in MSA for CLIP (2026-11-29)
        self.assertEqual(visual_query('مرقت حد كرسي قبل خمس دقايق؟'), 'حد كرسي')
        self.assertEqual(visual_query('Did I pass a door 5 minutes ago?'), 'door')

    def test_object_questions_are_not_mistaken_for_sign_questions(self):
        for question in ('Where did I see the bottle?', "Où est-ce que j'ai vu la bouteille ?", 'وين شفت القنينة؟'):
            self.assertTrue(object_place_question(question), question)
        for question in ('What was written on the sign I saw earlier?', 'Where was room 204?', 'شو كان مكتوب عاللافتة من شوي؟',
                         'What was the room number on the previous door?'):
            self.assertTrue(text_question(question) and explicit_text(question), question)
            self.assertFalse(object_place_question(question), question)
        self.assertFalse(explicit_text('Did I pass a door 5 minutes ago?'))    # "5 minutes" is not a room number

    def test_spoken_minutes_select_the_view_from_then_not_the_newest(self):
        now = 10_000.0
        rows = [{'id': 1, 'captured_at': now - 300, 'objects': [{'label': 'chair'}], 'ocr_text': ''},
                {'id': 2, 'captured_at': now - 130, 'objects': [], 'ocr_text': ''},
                {'id': 3, 'captured_at': now - 20, 'objects': [{'label': 'chair'}], 'ocr_text': ''}]
        for question in ('Did I pass a chair five minutes ago?', "Est-ce que je suis passé devant une chaise il y a cinq minutes ?",
                         'مرقت حد كرسي قبل خمس دقايق؟'):
            self.assertEqual(choose(rows, question, now)['id'], 1, question)
        self.assertEqual(choose(rows, 'What did I see two minutes ago?', now)['id'], 2)
        self.assertEqual(choose(rows, 'شو شفت قبل دقيقتين؟', now)['id'], 2)
        # nothing stored at that time: no answer instead of the newest view
        self.assertIsNone(choose(rows, 'What did I see ten minutes ago?', now))


class MisheardQuestionTests(unittest.TestCase):
    """Real e2e run 2026-11-28: Whisper garbled synthetic Lebanese questions."""

    def test_a_relative_time_makes_a_question_historical_even_with_a_misheard_verb(self):
        self.assertTrue(historical_intent('مركة حدك كرسي قبل دقيقة تيني'))   # "مرقت حد كرسي قبل دقيقتين؟" misheard
        self.assertTrue(historical_intent('A chair, five minutes ago?'))
        start, end, _ = time_window(_folded_question('مرقت حد كرسي قبل دقيقة؟'), 1000.0)
        self.assertLessEqual(start, 940.0); self.assertGreaterEqual(end, 940.0)

    def test_a_number_question_prefers_text_with_digits_instead_of_listing_the_newest(self):
        now = 1000.0

        def sighting(i, text, ago):
            return {'id': i, 'first_seen': now - ago - 3, 'last_seen': now - ago, 'kind': 'sign', 'text': text,
                    'confidence': 0.9, 'details': {}, 'vector': None}
        events = [sighting(1, 'ROOM 204 COMPUTER LAB', 180), sighting(2, 'iBB FIO', 10),
                  sighting(3, 'GARD at base of fire', 60), sighting(4, 'GAMBRINUS SAN ANTONIO', 90)]
        for question in ('شو إن كان رقم العرفة اللي مريقة حدها', 'Quel était le numéro de la salle ?', 'What was the number?'):
            result = rank_events(events, question, now)
            self.assertEqual(result['choice']['text'], 'ROOM 204 COMPUTER LAB', question)
            self.assertFalse(result['ambiguous'], question)
        # no text with digits at all: nothing is invented, the usual list of what was read
        result = rank_events(events[1:], 'What was the number?', now)
        self.assertTrue(result['ambiguous'])
        self.assertNotIn('number_requested', result['reasons'])


class AnswerTextPolicyTests(unittest.TestCase):
    def test_signs_are_read_only_when_asked(self):
        for instruction in (BRIEF, DESCRIBE_TEXT):
            self.assertIn('Read written text aloud only when the question asks about text', instruction)


if __name__ == '__main__':
    unittest.main()
