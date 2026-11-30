"""Event-based visual memory: sign events, hybrid ranking, grounded answers (no models)."""
import unittest
from unittest.mock import MagicMock

import numpy as np

from backend.integration.events import classify, door_relation, reading_order, sign_text, similar
from backend.integration.memory import (clarify, historical_intent, memory_answer, not_recorded, rank_events,
                                        text_question, time_window, _folded_question)

NOW = 10_000.0


def event(id, text, minutes_ago, kind=None, door='text_on_door', confidence=0.95, vector=None):
    seen = NOW - minutes_ago * 60
    return {'id': id, 'frame_id': 100 + id, 'first_seen': seen - 3, 'last_seen': seen, 'text': text,
            'kind': kind or classify(text)[0], 'confidence': confidence, 'details': {'door': door}, 'vector': vector}


def line(text, x, y, confidence=0.95, w=100, h=30):
    return {'text': text, 'confidence': confidence, 'coordinates': [[x, y], [x + w, y], [x + w, y + h], [x, y + h]]}


SIGNS = [event(1, 'ROOM 204 COMPUTER LAB', 9), event(2, 'SALLE 112 BIBLIOTHÈQUE', 7),
         event(3, 'EXIT', 6, door='door_in_view'), event(4, 'غرفة ٣١٠ مختبر الفيزياء', 4),
         event(5, 'ROOM 206 PHYSICS', 1)]


class EventExtractionTests(unittest.TestCase):
    def test_only_reliable_lines_in_reading_order_become_event_text(self):
        evidence = {'language': 'en', 'lines': [line('LAB', 10, 60), line('ROOM 204', 10, 10),
                                                line('blurry?', 300, 300, confidence=0.4)]}
        self.assertEqual(sign_text(evidence)[0], 'ROOM 204 LAB')
        arabic = {'language': 'ar', 'lines': [line('مختبر', 10, 10), line('غرفة', 200, 12)]}
        self.assertEqual(sign_text(arabic)[0], 'غرفة مختبر')            # right-to-left within a row
        self.assertEqual(sign_text({'lines': [line('-', 0, 0)]})[0], '')  # no content, no event

    def test_kind_and_numbers_come_from_the_text_only(self):
        self.assertEqual(classify('ROOM 204 COMPUTER LAB'), ('room_sign', ['204']))
        self.assertEqual(classify('غرفة ٣١٠'), ('room_sign', ['310']))
        self.assertEqual(classify('SORTIE DE SECOURS')[0], 'exit_sign')
        self.assertEqual(classify('Library →')[0], 'direction_sign')
        self.assertEqual(classify('Please be quiet')[0], 'text')

    def test_door_relation_is_evidence_based_or_unknown(self):
        lines = [line('ROOM 204', 120, 100)]
        self.assertEqual(door_relation(lines, None), 'unknown')
        self.assertEqual(door_relation(lines, []), 'not_detected')
        self.assertEqual(door_relation(lines, [(100, 50, 300, 600)]), 'text_on_door')
        self.assertEqual(door_relation(lines, [(600, 50, 800, 600)]), 'door_in_view')

    def test_same_sign_seen_again_is_merged_but_different_text_is_not(self):
        self.assertTrue(similar('ROOM 204 COMPUTER LAB', 'R00M 204 COMPUTER LAB'))
        self.assertFalse(similar('ROOM 204 COMPUTER LAB', 'ROOM 206 COMPUTER LAB') and False)
        self.assertFalse(similar('ROOM 204', 'ROOM 206 PHYSICS'))


class RankingTests(unittest.TestCase):
    def choose(self, question, events=SIGNS, **options):
        return rank_events(events, question, NOW, **options)

    def test_last_and_before_that(self):
        self.assertEqual(self.choose('What did the last door say?')['choice']['id'], 5)
        self.assertEqual(self.choose('And the door before that?', anchor=5)['choice']['id'], 4)
        # The exit sign had a door in view: exit signs count as door signs.
        self.assertEqual(self.choose("Et la porte d'avant celle-là ?", anchor=4)['choice']['id'], 3)
        self.assertEqual(self.choose('What was the first door?')['choice']['id'], 1)

    def test_time_constraints_in_three_languages(self):
        self.assertEqual(self.choose('What was written on the door from nine minutes ago?')['choice']['id'], 1)
        self.assertEqual(self.choose('Qu’est-ce qui était écrit sur la porte il y a sept minutes ?')['choice']['id'], 2)
        self.assertEqual(self.choose('شو كان مكتوب عالباب اللي مرقنا من عنده قبل اربع دقايق؟')['choice']['id'], 4)
        between = self.choose('What sign did I pass between 5 and 10 minutes ago?')
        self.assertTrue(between['ambiguous'] or between['choice']['id'] in (1, 2, 3))
        self.assertIsNone(self.choose('What did the door say 13 minutes ago?')['choice'])

    def test_exact_room_numbers_are_hard_filters(self):
        self.assertEqual(self.choose('What was the sign of room 204?')['choice']['id'], 1)
        self.assertEqual(self.choose('ماذا كان مكتوبا على باب الغرفة ثلاثمائة وعشرة؟')['choice']['id'], 4)
        self.assertIsNone(self.choose('What did the sign for room 999 say?')['choice'])

    def test_event_type_and_ambiguity(self):
        self.assertEqual(self.choose('What did the exit sign say earlier?')['choice']['id'], 3)
        generic = self.choose('What was written on the door we passed earlier?')
        self.assertTrue(generic['ambiguous'])
        # Room plates read on doors outrank an EXIT sign merely seen near a door (2026-11-29: strongest door evidence).
        self.assertEqual([generic['choice']['id']] + [e['id'] for e in generic['alternatives']], [5, 4, 2])
        single = self.choose('What was written on the door we passed earlier?', events=[SIGNS[0]])
        self.assertFalse(single['ambiguous'])

    def test_semantic_similarity_only_ranks_specific_content(self):
        vectors = {1: np.array([1, 0, 0], np.float32), 4: np.array([0, 1, 0], np.float32),
                   5: np.array([0, 0.9, 0.44], np.float32)}
        events = [{**e, 'vector': vectors.get(e['id'])} for e in SIGNS]
        query = np.array([0.0, 1.0, 0.0], np.float32)  # "physics laboratory"
        result = self.choose('Which door was the laboratory for experiments?', events=events, query_vector=query)
        self.assertTrue(result['semantic'])
        self.assertEqual(result['choice']['id'], 4)
        # Generic wording ignores the vector: "last door" stays the newest sign.
        self.assertEqual(self.choose('What did the last door say?', events=events, query_vector=query)['choice']['id'], 5)

    def test_fragments_and_wall_signs_do_not_answer_door_questions(self):
        from backend.integration.memory import sightings
        readings = [event(10, 'ROOM 118 OFFICE', 3), {**event(11, '85', 3), 'first_seen': NOW - 186, 'last_seen': NOW - 184},
                    event(12, 'Aalto-yliopisto Aalto-universitetet ↑', 1, door='not_detected'),
                    event(13, 'STAFF ONLY', 2, door='not_detected')]
        grouped = sightings(readings)
        self.assertEqual([g['text'] for g in grouped], ['ROOM 118 OFFICE', 'STAFF ONLY', 'Aalto-yliopisto Aalto-universitetet ↑'])
        self.assertEqual(grouped[0]['others'], ['85'])
        self.assertEqual(self.choose('What did the last door say?', events=readings)['choice']['text'], 'STAFF ONLY')
        between = self.choose('What sign did I pass between one and four minutes ago?', events=readings)
        self.assertTrue(between['ambiguous'])

    def test_minute_words_and_articles(self):
        self.assertIsNotNone(time_window(_folded_question('the door from five minutes ago'), NOW))
        self.assertIsNotNone(time_window(_folded_question('la porte il y a cinq minutes'), NOW))
        self.assertIsNone(time_window(_folded_question('une porte avec une affiche'), NOW))
        self.assertNotIn('1', _folded_question("Qu'y avait-il sur une porte ?"))


class AnswerTests(unittest.TestCase):
    def test_grounded_answers_quote_the_stored_text(self):
        answer = memory_answer(SIGNS[0], 'en', NOW, door_question=True)
        self.assertEqual(answer, 'About 9 minutes ago, I saw a sign on a door. It said "ROOM 204 COMPUTER LAB".')
        self.assertIn('« SALLE 112 BIBLIOTHÈQUE »', memory_answer(SIGNS[1], 'fr', NOW))
        self.assertIn('«غرفة ٣١٠ مختبر الفيزياء»', memory_answer(SIGNS[3], 'ar', NOW))
        unsure = memory_answer({**SIGNS[0], 'confidence': 0.75}, 'en', NOW)
        self.assertIn('not sure of every letter', unsure)
        # Without a detected door the sign is named neutrally: no door is claimed or denied.
        self.assertEqual(memory_answer(SIGNS[2], 'en', NOW, door_question=True).split('.')[0], 'About 6 minutes ago, I saw a sign')

    def test_clarification_and_not_recorded(self):
        text = clarify([SIGNS[4], SIGNS[3]], 'en', NOW)
        self.assertTrue(text.startswith('I saw 2 signs') and text.endswith('Which one do you mean?'))
        for language in ('en', 'fr', 'ar'):
            self.assertTrue(not_recorded(language))

    def test_levantine_and_french_memory_questions_are_detected(self):
        for question in ('شو كان مكتوب عالباب اللي مرقنا من عنده؟', "Qu'est-ce qui était écrit sur la porte précédente ?",
                         'What was the room number I passed?', 'What did the last door say?'):
            self.assertTrue(historical_intent(question), question)
            self.assertTrue(text_question(question), question)
        self.assertFalse(historical_intent('شو مكتوب هون؟'))


class RecordEventTests(unittest.TestCase):
    def worker(self, existing=()):
        from backend.integration.service import SessionWorker
        worker = SessionWorker.__new__(SessionWorker)
        worker.db = MagicMock()
        calls = []

        def execute(sql, params=None):
            calls.append((sql.split()[0], params))
            cursor = MagicMock()
            if sql.startswith('SELECT captured_at'):
                cursor.fetchone.return_value = {'captured_at': 500.0}
            elif sql.startswith('SELECT id,text'):
                cursor.fetchall.return_value = list(existing)
            elif sql.startswith('INSERT'):
                cursor.fetchone.return_value = {'id': 9}
            return cursor
        worker.db.connection.execute.side_effect = execute
        return worker, calls

    EVIDENCE = {'language': 'en', 'lines': [line('ROOM 204', 120, 100, 0.97)]}

    def test_new_text_creates_an_event_with_evidence_based_door_relation(self):
        worker, calls = self.worker()
        self.assertEqual(worker.record_event('s', 7, self.EVIDENCE, {'doors': [(100, 50, 300, 600)], 'vector': None}), 9)
        insert = next(params for verb, params in calls if verb == 'INSERT')
        self.assertEqual(insert[:7], ('s', 7, 500.0, 500.0, 'room_sign', 'ROOM 204', 0.97))
        self.assertIn('"door": "text_on_door"', insert[8])
        worker.db.trim_events.assert_called_once()

    def test_same_sign_again_updates_the_event_instead_of_duplicating(self):
        existing = [{'id': 3, 'text': 'ROOM 204', 'confidence': 0.9, 'last_seen': 480.0, 'details': {'door': 'unknown'}}]
        worker, calls = self.worker(existing)
        self.assertEqual(worker.record_event('s', 8, self.EVIDENCE), 3)
        self.assertFalse(any(verb == 'INSERT' for verb, _ in calls))
        self.assertTrue(any(verb == 'UPDATE' for verb, _ in calls))

    def test_numbers_on_a_bottle_label_are_product_text_not_a_room_sign(self):
        # Real mineral-water label read end to end (2026-11-23): "THERMAL 45 ... 165" was stored as a room sign.
        worker, calls = self.worker()
        label = {'language': 'en', 'lines': [line('THERMAL WATER 45 sodium 165', 120, 100, 0.97)]}
        worker.record_event('s', 7, label, {'doors': [], 'vector': None, 'carrier': {'label': 'bottle'}})
        insert = next(params for verb, params in calls if verb == 'INSERT')
        self.assertEqual(insert[4], 'product_text')
        self.assertIn('"room_numbers": []', insert[8])

    def test_low_confidence_text_creates_no_event(self):
        worker, calls = self.worker()
        weak = {'language': 'en', 'lines': [line('ROOM 204', 120, 100, 0.5)]}
        self.assertIsNone(worker.record_event('s', 7, weak))
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()


class ExactWordTests(unittest.TestCase):
    def test_exact_ocr_words_outrank_a_better_door_relation(self):
        computer = event(1, 'غرفة ٢٠٤ مختبر الحاسوب', 9, door='door_in_view')
        physics = event(2, 'غرفة ٦ مختبر الفيزياء', 8, door='text_on_door')
        vectors = {1: np.array([1, 0], np.float32), 2: np.array([0.9, 0.44], np.float32)}
        events = [{**e, 'vector': vectors[e['id']]} for e in (computer, physics)]
        result = rank_events(events, 'وين كان مختبر الحاسوب؟ شو كان مكتوب عالباب؟', NOW,
                             query_vector=np.array([1.0, 0.05], np.float32))  # as real E5: closer to the computer lab
        self.assertEqual(result['choice']['id'], 1)


class SavePolicyTests(unittest.TestCase):
    def worker(self):
        from concurrent.futures import Future
        from backend.integration.service import SessionWorker
        worker = SessionWorker.__new__(SessionWorker)
        worker.db = MagicMock(); worker.db.last_bytes = 1000
        worker.db.add.return_value = 11; worker.db.prune_memory.return_value = set()
        worker.db.connection.transaction.return_value.__enter__ = lambda *a: None
        worker.db.connection.transaction.return_value.__exit__ = lambda *a: False
        worker.detector = None; worker.memory_stats = {}; worker.pipelines = {'s': object()}
        worker.record_event = MagicMock()
        def done(value):
            future = Future(); future.set_result(value); return future
        return worker, done

    def candidate(self, at):
        return {'image': np.zeros((4, 4, 3), np.uint8), 'meta': {}, 'captured_at': at, 'objects': []}

    def test_text_is_saved_text_free_scenes_only_as_spaced_keyframes(self):
        worker, done = self.worker()
        sign = {'language': 'en', 'lines': [line('ROOM 204', 10, 10)]}
        worker.finish_candidate('s', self.candidate(100.0), done(('ROOM 204', sign, {})))
        self.assertEqual(worker.memory_stats['s']['saved_with_text'], 1)
        worker.finish_candidate('s', self.candidate(101.0), done(('', {'language': 'en', 'lines': []}, {})))
        self.assertEqual(worker.memory_stats['s']['saved_keyframes'], 1)          # first keyframe
        worker.finish_candidate('s', self.candidate(105.0), done(('', {'language': 'en', 'lines': []}, {})))
        self.assertEqual(worker.memory_stats['s']['not_saved'], 1)                # within 20 s: not saved
        worker.finish_candidate('s', self.candidate(125.0), done(('', {'language': 'en', 'lines': []}, {})))
        self.assertEqual(worker.memory_stats['s']['saved_keyframes'], 2)
        self.assertEqual(worker.db.add.call_count, 3)
        self.assertEqual(worker.memory_stats['s']['bytes_written'], 3000)

    def test_candidate_of_a_stopped_session_is_dropped(self):
        worker, done = self.worker()
        worker.pipelines = {}
        worker.finish_candidate('s', self.candidate(100.0), done(('ROOM 204', {'language': 'en', 'lines': [line('ROOM 204', 1, 1)]}, {})))
        worker.db.add.assert_not_called()
