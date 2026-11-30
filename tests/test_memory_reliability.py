"""Historical memory fixes from the 2026-11-29 diagnosis of the 30-question evaluation (docs/evaluation/
MEMORY_DIAGNOSIS.md): object questions answered from the stored view, door evidence over stray text, one sighting per
product, Qwen checks of weak appearance candidates and no new frame for a repeated reading.

The questions here follow the brief's examples and are deliberately NOT the 30 evaluation questions. Mocked models only.
"""
import asyncio
import time
import unittest
from types import SimpleNamespace

from fastapi import HTTPException

from backend.integration import routes
from backend.integration.memory import (VISUAL_MISS, historical_intent, object_memory_question, rank_events, sightings,
                                        text_question, visual_candidates, visual_query)
from backend.integration.service import SessionWorker

NOW = 100_000.0


def event(id, text, age, kind, door='not_detected', carrier=None, confidence=0.95, span=3.0):
    seen = NOW - age
    return {'id': id, 'frame_id': 100 + id, 'first_seen': seen - span, 'last_seen': seen, 'kind': kind, 'text': text,
            'confidence': confidence, 'details': {'door': door, 'carrier': {'label': carrier} if carrier else None},
            'vector': None}


class HistoricalQuestionTests(unittest.TestCase):
    def test_past_french_forms_and_lebanese_contraction_are_historical(self):
        for question in ('Ai-je vu une voiture rouge ?', 'Où ai-je vu la chaise bleue ?', 'Suis-je passé devant un banc ?',
                         "Y avait-il une plante ?", "Qu'est-ce que tu étais en train de lire ?", 'شكان اسم المحل؟'):
            self.assertTrue(historical_intent(question), question)
        for question in ("Qu'est-ce qu'il y a devant moi ?", 'شو في قدامي؟', 'What is in front of me?',
                         'شو المكان هون؟'):   # "المكان" (the place) is not كان
            self.assertFalse(historical_intent(question), question)

    def test_whether_an_object_was_seen_is_a_question_about_the_view(self):
        for question in ('Did I see a bottle?', 'Have I seen a cup?', 'Was there a bottle on the table?',
                         'What was next to the bottle?', 'Ai-je vu une bouteille ?', 'Il y avait une tasse ?',
                         "Qu'est-ce qu'il y avait à côté de la bouteille ?", 'شفت قنينة؟', 'هل رأيت زجاجة؟',
                         'شو كان جنب القنينة؟'):
            self.assertTrue(object_memory_question(question), question)
        for question in ('What was written on the bottle?', 'What did the label say?', 'Which room did I pass?',
                         'What was the room number I passed?', 'شو كان مكتوب عالقنينة؟', 'What signs did we pass?',
                         "Qu'est-ce qui était écrit sur la bouteille ?"):
            self.assertFalse(object_memory_question(question), question)
        self.assertTrue(text_question('What was written on the bottle?'))
        # Post-test fixes (final memory test, 2026-11-29; not independently validated): a door is a seen object, and
        # Lebanese "شفتها" (I saw it) is past tense.
        self.assertTrue(object_memory_question("Est-ce que j'ai vu une porte ouverte ?"))
        self.assertTrue(historical_intent('شو لون السيارة اللي شفتها؟'))

    def test_in_front_of_me_is_not_an_appearance_description(self):
        self.assertEqual(visual_query('What was in front of me earlier?'), '')
        self.assertEqual(visual_query('شو كان قدامي من شوي؟'), '')
        self.assertEqual(visual_query('Did I see a red car?'), 'red car')


class DoorEvidenceTests(unittest.TestCase):
    PLATE = event(1, 'ROOM 412 CHEMISTRY LAB', 170, 'room_sign', door='text_on_door')
    STRAY = event(2, 'KX 7/B', 5, 'text')            # short text read on something else (a cover, a box) moments ago

    def test_a_sign_on_a_door_outranks_short_text_without_a_door(self):
        result = rank_events([self.PLATE, self.STRAY], 'What was written on the door I walked past?', NOW)
        self.assertEqual(result['choice']['id'], 1)
        self.assertFalse(result['ambiguous'])

    def test_several_door_signs_are_still_listed_and_order_words_still_follow_time(self):
        other = event(3, 'ROOM 414 OFFICE', 60, 'room_sign', door='text_on_door')
        listed = rank_events([self.PLATE, other, self.STRAY], 'What did the door say?', NOW)
        self.assertTrue(listed['ambiguous'])
        self.assertEqual({listed['choice']['id'], *(e['id'] for e in listed['alternatives'])}, {1, 3})
        self.assertEqual(rank_events([self.PLATE, self.STRAY], 'What did the last door say?', NOW)['choice']['id'], 2)


class OneProductTests(unittest.TestCase):
    def test_readings_of_one_label_held_in_view_are_one_sighting(self):
        long = event(1, 'Juice', 20, 'product_text', carrier='bottle', span=20)
        partial = event(2, 'Juic3 orange 1L', 30, 'product_text', carrier='bottle', confidence=0.9)
        self.assertEqual(len(sightings([long, partial])), 1)

    def test_two_products_read_in_turn_stay_apart(self):
        first = event(1, 'Juice', 20, 'product_text', carrier='bottle', span=20)
        second = event(2, 'MILK whole', 30, 'product_text', carrier='bottle')
        self.assertEqual(len(sightings([first, second])), 2)


class VisualCandidateTests(unittest.TestCase):
    ROWS = [{'id': 1, 'captured_at': NOW - 150, 'objects': []}, {'id': 2, 'captured_at': NOW - 148, 'objects': []},
            {'id': 3, 'captured_at': NOW - 90, 'objects': [{'label': 'chair'}]}, {'id': 4, 'captured_at': NOW - 30, 'objects': []}]
    VISUAL = {'query': 'a green chair', 'scores': {1: 0.25, 2: 0.249, 3: 0.20, 4: 0.23}, 'accept': 0.278}

    def test_labelled_views_first_then_appearance_one_per_scene(self):
        self.assertEqual(visual_candidates(self.ROWS, 'Did I pass a green chair?', NOW, self.VISUAL), [3, 1, 4])

    def test_no_candidates_for_a_time_or_written_text_question(self):
        self.assertEqual(visual_candidates(self.ROWS, 'Did I pass a green chair two minutes ago?', NOW, self.VISUAL), [])
        self.assertEqual(visual_candidates(self.ROWS, 'What was written on the green chair?', NOW, self.VISUAL), [])
        self.assertEqual(visual_candidates(self.ROWS, 'Did I pass a green chair?', NOW, None), [])


class Integration:
    def __init__(self):
        self.calls = []

    async def control(self, name, *args):
        self.calls.append((name, args))
        if name == 'image':
            return f'jpeg-{args[2]}'.encode()
        if name == 'select':
            return 'frame', args[3], 'sampled', {'source': 'stored'}
        raise AssertionError(name)


PENDING = {'verify': [7, 8, 9], 'visual': {'query': 'a green chair', 'encoder': 'multilingual', 'accept': 0.278,
                                         'coverage': {}, 'query_ms': 1.0, 'views_compared': 12,
                                         'scores': {7: 0.25, 8: 0.24, 9: 0.23}, 'ranks': {7: 1, 8: 2, 9: 3}}}


class VerificationTests(unittest.TestCase):
    def provider(self, answers):
        provider = routes.ScopedProvider(Integration(), 's', 't', 'auto', None)
        seen = []

        async def verify(image, what):
            seen.append((image, what))
            return answers.pop(0)
        provider.verify = verify
        return provider, seen

    def test_the_first_candidate_qwen_confirms_becomes_the_evidence(self):
        provider, seen = self.provider([False, True, True])
        frame, chosen, _, provenance = asyncio.run(provider.verify_candidates(PENDING))
        self.assertEqual(chosen, 8)
        self.assertEqual([image for image, _ in seen], [b'jpeg-7', b'jpeg-8'])   # stops at the confirmation
        self.assertTrue(provenance['visual']['confirmed_by_check'])
        self.assertEqual(provenance['visual']['rank'], 2)
        self.assertEqual([c['confirmed'] for c in provider.visual_checks], [False, True])

    def test_nothing_confirmed_or_no_checker_is_the_honest_miss(self):
        provider, _ = self.provider([False, False, False])
        with self.assertRaises(HTTPException) as caught:
            asyncio.run(provider.verify_candidates(PENDING))
        self.assertTrue(str(caught.exception.detail).startswith(VISUAL_MISS))
        bare = routes.ScopedProvider(Integration(), 's', 't', 'auto', None)
        with self.assertRaises(HTTPException):
            asyncio.run(bare.verify_candidates(PENDING))
        self.assertEqual(bare.visual_checks, [])

    def test_a_slow_check_stops_the_checks(self):
        provider = routes.ScopedProvider(Integration(), 's', 't', 'auto', None)

        async def slow(image, what):
            await asyncio.sleep(1)
            return True
        provider.verify = slow
        original = routes.VERIFY_TIMEOUT
        routes.VERIFY_TIMEOUT = 0.01
        try:
            with self.assertRaises(HTTPException):
                asyncio.run(provider.verify_candidates(PENDING))
        finally:
            routes.VERIFY_TIMEOUT = original
        self.assertEqual(provider.visual_checks, [{'frame_id': 7, 'confirmed': None, 'ms': provider.visual_checks[0]['ms']}])

    def test_the_yes_no_reply_is_parsed_strictly(self):
        for reply, expected in (('Yes.', True), ('oui', True), ('نعم', True), ('No.', False), ('I think so', False),
                                ('Not sure, maybe yes', False)):
            vision = routes.EvidenceVision(SimpleNamespace(model='m', answer=None), None)

            async def answer(image, prompt, max_tokens, reply=reply):
                self.assertLessEqual(max_tokens, 4)
                return reply
            vision.vision = SimpleNamespace(model='m', answer=answer)
            self.assertEqual(asyncio.run(vision.verify(b'x', 'a chair')), expected, reply)


class Connection:
    """Records SQL; returns the given recent events for the merge lookup."""

    def __init__(self, events):
        self.events, self.sql = events, []

    def execute(self, sql, params=()):
        self.sql.append(sql)
        rows = self.events if 'FROM wol_events' in sql and sql.lstrip().startswith('SELECT') else []
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: None)


class RepeatedReadingTests(unittest.TestCase):
    EVIDENCE = {'language': 'en', 'lines': [{'text': 'ROOM 412 CHEMISTRY LAB', 'confidence': 0.93,
                                              'coordinates': [[0, 0], [100, 0], [100, 30], [0, 30]]}]}

    def worker(self, confidence):
        stored = {'id': 5, 'text': 'ROOM 412 CHEMISTRY LAB', 'confidence': confidence, 'last_seen': NOW - 10,
                  'details': {'door': 'text_on_door'}}
        return SimpleNamespace(db=SimpleNamespace(connection=Connection([stored])),
                               merge_target=lambda sid, sign, captured: SessionWorker.merge_target(worker, sid, sign, captured))

    def test_a_reading_no_clearer_than_the_stored_one_is_a_repeat(self):
        global worker
        worker = self.worker(0.99)
        self.assertTrue(SessionWorker.repeated_reading(worker, 's', NOW, self.EVIDENCE))
        worker = self.worker(0.80)   # clearer than the stored reading: stored, and the event moves to the new frame
        self.assertFalse(SessionWorker.repeated_reading(worker, 's', NOW, self.EVIDENCE))
        worker = self.worker(0.99)
        self.assertFalse(SessionWorker.repeated_reading(worker, 's', NOW + 120, self.EVIDENCE))   # a later sighting

    def test_a_repeat_only_extends_the_event_and_never_creates_one(self):
        global worker
        worker = self.worker(0.99)
        self.assertEqual(SessionWorker.record_event(worker, 's', None, self.EVIDENCE, {}, captured=NOW), 5)
        updates = [sql for sql in worker.db.connection.sql if sql.startswith('UPDATE')]
        self.assertEqual(len(updates), 1)
        self.assertIn('last_seen=GREATEST', updates[0])
        self.assertNotIn('frame_id', updates[0])
        worker = SimpleNamespace(db=SimpleNamespace(connection=Connection([])), merge_target=lambda *a: None)
        self.assertIsNone(SessionWorker.record_event(worker, 's', None, self.EVIDENCE, {}, captured=NOW))
        self.assertFalse(any(sql.startswith('INSERT') for sql in worker.db.connection.sql))


class PresentObjectQuestionTests(unittest.TestCase):
    def test_a_present_question_naming_an_object_is_not_sent_to_label_memory(self):
        now = time.time()
        bottle_text = event(1, 'MINERAL WATER', 60, 'product_text', carrier='bottle')
        bottle_text = {**bottle_text, 'first_seen': now - 63, 'last_seen': now - 60}
        worker = SimpleNamespace(authorize=lambda sid, token: None, clock=lambda: now,
                                 current={'s': {'captured_at': now - 0.5, 'objects': [{'label': 'chair'}]}},
                                 events=lambda sid, token: [bottle_text])
        self.assertFalse(SessionWorker.memory_first(worker, 's', 't', 'Is there a bottle on the table?'))
        self.assertTrue(SessionWorker.memory_first(worker, 's', 't', 'What is written on the bottle?'))


if __name__ == '__main__':
    unittest.main()


class EarlierViewTests(unittest.TestCase):
    """'What was in front of me earlier?' is answered from an earlier scene, not the one still in front of the camera."""

    def test_which_questions_ask_for_an_earlier_scene(self):
        from backend.integration.memory import earlier_view_question
        for question in ('What was in front of me earlier?', "Qu'est-ce qu'il y avait devant moi tout à l'heure ?",
                         'شو كان قدامي من شوي؟', 'What did I see before?'):
            self.assertTrue(earlier_view_question(question), question)
        for question in ('What is in front of me?', 'Did I pass a chair?', 'What did I see two minutes ago?',
                         'What was written on the door?', 'What signs did we pass?'):
            self.assertFalse(earlier_view_question(question), question)

    @staticmethod
    def jpeg(pattern, shift=0):
        import cv2
        import numpy as np
        rng = np.random.default_rng(pattern)
        image = cv2.resize(rng.integers(0, 255, (12, 16, 3), dtype=np.uint8), (640, 480), interpolation=cv2.INTER_LINEAR)
        image = np.roll(image, shift, axis=1)
        return cv2.imencode('.jpg', image)[1].tobytes()

    def test_views_of_the_current_scene_are_skipped_newest_first(self):
        images = {1: self.jpeg(2), 2: self.jpeg(1), 3: self.jpeg(1, shift=4)}   # 3 and 2: the scene still in view
        worker = SimpleNamespace(clock=lambda: NOW, current={'s': {'captured_at': NOW - 0.5, 'image': self.jpeg(1, shift=2)}},
                                 db=SimpleNamespace(encoded=lambda sid, frame_id: images[frame_id]))
        rows = [{'id': 1, 'captured_at': NOW - 120}, {'id': 2, 'captured_at': NOW - 40}, {'id': 3, 'captured_at': NOW - 10}]
        self.assertEqual([r['id'] for r in SessionWorker.before_current_scene(worker, 's', rows)], [1])
        worker.current = {'s': {'captured_at': NOW - 30, 'image': self.jpeg(1)}}   # no fresh live view: nothing removed
        self.assertEqual(len(SessionWorker.before_current_scene(worker, 's', rows)), 3)


class ArabicSignReadingTests(unittest.IsolatedAsyncioTestCase):
    """A remembered sign with Arabic writing is read by Qwen from its stored image (PaddleOCR drops Arabic digits);
    English/French signs keep the exact OCR quote."""

    def provider(self, text, language):
        return SimpleNamespace(supplied=None, mode='historical', sampled_at='earlier', language=language, history=[],
                               provenance={'source': 'stored', 'age_seconds': 120,
                                           'perception': {'objects': [], 'ocr_text': text},
                                           'memory': {'event': {'id': 1, 'text': text, 'kind': 'room_sign', 'confidence': 0.9,
                                                                'last_seen': time.time() - 120, 'details': {'door': 'text_on_door'}},
                                                      'alternatives': [], 'ambiguous': False}})

    async def test_arabic_sign_is_read_from_the_stored_image(self):
        class Vision:
            model, prompts = 'fake', []

            async def answer(self, image, prompt, max_tokens=160):
                self.prompts.append(prompt)
                return 'قبل دقيقتين تقريبًا، كان مكتوبًا: «غرفة ٢٠٤».'
        fake = Vision()
        vision = routes.EvidenceVision(fake, self.provider('غرفة ٢٤', 'ar'))
        answer = await vision.answer(b'stored-jpeg', 'شو كان مكتوب عالباب؟')
        self.assertEqual(vision.answer_source, 'memory_sign_vlm')
        self.assertIn('٢٠٤', answer)
        self.assertIn('drops or changes Arabic digits', fake.prompts[0])
        self.assertIn('Never add a digit', fake.prompts[0])

    async def test_latin_sign_keeps_the_exact_ocr_quote(self):
        vision = routes.EvidenceVision(SimpleNamespace(model='fake'), self.provider('ROOM 204 COMPUTER LAB', 'en'))
        answer = await vision.answer(b'stored-jpeg', 'What was written on the door?')
        self.assertEqual(vision.answer_source, 'memory')
        self.assertIn('"ROOM 204 COMPUTER LAB"', answer)


class PostEvaluationFixTests(unittest.TestCase):
    """Corrections made after the fresh 30-question evaluation (2026-11-29); not independently validated."""

    def test_walking_past_is_a_past_question(self):
        for question in ('Which room did I walk past?', 'What did we go past?', 'Which shop have we walked past?'):
            self.assertTrue(historical_intent(question), question)
        self.assertFalse(historical_intent('Can I walk to the door?'))

    def test_a_clear_path_claim_always_carries_the_caveat(self):
        from backend.integration.intent import NO_OBSTACLE, guard
        for answer, language in (('لا، لا يوجد شيء يقطع الطريق.', 'ar'), ('Nothing is in your way.', 'en'),
                                 ('Le passage est libre.', 'fr')):
            replaced, changed = guard(answer, {'ar': 'فيني قطع الطريق؟', 'en': 'Is anything in my way?',
                                               'fr': 'Est-ce que le passage est bloqué ?'}[language], language)
            self.assertTrue(changed, answer)
            self.assertEqual(replaced, NO_OBSTACLE[language])
        kept, changed = guard(NO_OBSTACLE['en'], 'Is anything in my way?', 'en')
        self.assertFalse(changed)

    def test_present_object_question_needs_text_confirmed_on_that_object(self):
        now = time.time()
        unknown = {**event(1, 'GARD lokker OPEN', 60, 'text'), 'first_seen': now - 63, 'last_seen': now - 60}
        worker = SimpleNamespace(authorize=lambda sid, token: None, clock=lambda: now,
                                 current={'s': {'captured_at': now - 0.5, 'objects': []}},
                                 events=lambda sid, token: [unknown])
        self.assertFalse(SessionWorker.memory_first(worker, 's', 't', 'What is written on the paper on the table?'))


class FinalMemoryFixTests(unittest.TestCase):
    """2026-11-29 memory diagnosis of the fresh evaluation: door evidence tiers, distinct candidate scenes, prompt
    storage of new scenes."""

    def test_a_code_with_digits_is_not_a_rival_for_a_room_plate_on_a_door(self):
        plate = event(1, 'ROOM 409 CHEMISTRY LAB', 150, 'room_sign', door='text_on_door')
        code = event(2, 'NEX-4110', 20, 'room_sign')
        result = rank_events([plate, code], 'Which room did I walk past?', NOW)
        self.assertEqual((result['choice']['id'], result['ambiguous']), (1, False))

    def test_checked_candidates_show_different_scenes(self):
        import numpy as np
        wheel, wheel2, ferris = np.array([1, 0, 0], np.float32), np.array([0.99, 0.14, 0], np.float32), np.array([0, 1, 0], np.float32)
        worker = SimpleNamespace(visual_vectors=lambda sid: ([4956, 4960, 4951], np.stack([wheel, wheel2, ferris])))
        self.assertEqual(SessionWorker.distinct_scenes(worker, 's', [4956, 4960, 4951]), [4956, 4951])

    def test_a_new_kind_of_object_is_stored_without_waiting_20_seconds(self):
        import numpy as np
        from backend.mira.detectors import Detection
        image = np.tile(np.linspace(0, 255, 64, dtype=np.uint8), (48, 1))[:, :, None].repeat(3, axis=2)
        food = {'image': image, 'objects': [Detection('dining table', 0.7, [0, 0, 10, 10])]}
        plant = {'image': image, 'objects': [Detection('potted plant', 0.7, [0, 0, 10, 10])]}
        worker = SimpleNamespace(memory_stats={'s': {'last_keyframe': NOW, 'last_view': SessionWorker.view_signature(food)}})
        worker.view_signature = SessionWorker.view_signature
        worker.new_observation = lambda sid, candidate: SessionWorker.new_observation(worker, sid, candidate)
        due = lambda candidate, after: SessionWorker.keyframe_due(worker, 's', NOW + after, candidate)
        self.assertFalse(due(food, 8))      # same scene, same objects: waits for the 20 s interval
        self.assertTrue(due(plant, 8))      # a new kind of object: stored now
        self.assertFalse(due(plant, 3))     # but never closer than NEW_SCENE_GAP to the last view
        self.assertTrue(due(food, 21))
