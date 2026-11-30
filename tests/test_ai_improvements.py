"""Answer language, text on objects, close-range warnings and distance answers (2026-11-23).

Mocked models only. Real-model results: tools/integration/evaluate_arabic_consistency.py and
tools/integration/evaluate_close_hazards.py (data/audit/*.json, ignored).
"""
import asyncio
import json
import unittest
from types import SimpleNamespace

from backend.integration import routes
from backend.integration.awareness import AwarenessTracker
from backend.integration.events import carrier_of, classify, explain_date, label_facts
from backend.integration.language import matches, requested_language, script_language
from backend.integration.memory import clarify, historical_intent, memory_answer, rank_events, text_question
from backend.integration.spatial import proximity_level, spatial_answer, target_of


class LanguagePolicyTests(unittest.TestCase):
    def test_script_language_ignores_quotes_names_and_units(self):
        self.assertEqual(script_language('I can see a couch on the right.'), 'en')
        self.assertEqual(script_language('Je vois une chaise à gauche.'), 'fr')
        self.assertEqual(script_language('أرى كرسيًا على اليسار.'), 'ar')
        self.assertEqual(script_language('مكتوب على القنينة: «NATURAL MINERAL WATER 500 ml».'), 'ar')
        self.assertEqual(script_language('على القنينة مكتوب Coca-Cola.'), 'ar')       # unquoted brand: still Arabic
        self.assertTrue(matches('مكتوب على الباب: LABORATORY 204.', 'ar', ['LABORATORY 204']))
        self.assertFalse(matches('I can see a couch on the right.', 'ar'))
        self.assertFalse(matches('البottle مكتوب عليها', 'ar'))                    # broken half-translation

    def test_explicit_requests_change_the_answer_language_only_with_a_verb(self):
        self.assertEqual(requested_language('Answer in English, please.'), 'en')
        self.assertEqual(requested_language('جاوبني بالفرنسي'), 'fr')
        self.assertIsNone(requested_language('What is written in English on the sign?'))
        self.assertIsNone(requested_language('شو مكتوب بالانجليزي؟'))


class FakeVision:
    """Streams prepared text; records prompts; optional text-only rewrite."""
    model = 'fake'

    def __init__(self, answer, rewrite=None):
        self.answer_text, self.rewritten, self.prompts, self.rewrites = answer, rewrite, [], []

    async def answer(self, image, prompt, max_tokens=70, **_):
        self.prompts.append(prompt)
        return self.answer_text

    async def answer_stream(self, image, prompt, on_text, max_tokens=70, **_):
        self.prompts.append(prompt)
        for piece in self.answer_text.split(' '):
            await on_text(piece + ' ')
        return self.answer_text

    async def rewrite(self, text, language, keep=()):
        self.rewrites.append((text, language, tuple(keep)))
        if isinstance(self.rewritten, Exception):
            raise self.rewritten
        return self.rewritten


def provider(language='ar', history=None, ocr=None):
    perception = {'objects': [], 'ocr_text': ocr} if ocr else None
    return SimpleNamespace(supplied=None, mode='current', sampled_at='now', language=language, history=history or [],
                           provenance={'source': 'live', 'age_seconds': 0.3, 'perception': perception, 'live_objects': [], 'facing': 'unknown'})


def run(coroutine):
    return asyncio.run(coroutine)


class ArabicAnswerTests(unittest.TestCase):
    def test_english_turns_are_left_out_and_the_language_rule_precedes_the_spatial_rule(self):
        history = [{'question': 'What is this?', 'answer': 'I can see a couch on the right.', 'age_seconds': 20},
                   {'question': 'شو هيدا؟', 'answer': 'أرى كنبة على اليمين.', 'age_seconds': 10}]
        fake = FakeVision('أرى طاولة في الوسط.')
        vision = routes.EvidenceVision(fake, provider('ar', history))
        self.assertEqual(run(vision.answer(b'jpeg', 'شو في قدامي؟')), 'أرى طاولة في الوسط.')
        prompt = fake.prompts[0]
        self.assertNotIn('I can see a couch', prompt)                 # the English turn pulled answers into English
        self.assertIn('أرى كنبة على اليمين.', prompt)                  # same-language follow-up context is kept
        self.assertIn('reply only in Arabic', prompt)
        self.assertLess(prompt.index('reply only in Arabic'), prompt.index('Question:'))
        self.assertIsNone(vision.language_correction)

    def test_an_english_sentence_is_never_streamed_to_speech_and_the_answer_is_rewritten(self):
        spoken = []

        async def phrase(text):
            spoken.append(text)
        fake = FakeVision('I can see a couch on the right.', rewrite='أرى كنبة على اليمين.')
        vision = routes.EvidenceVision(fake, provider('ar'))
        vision.on_phrase = phrase
        answer = run(vision.answer(b'jpeg', 'شو في قدامي؟'))
        self.assertEqual(spoken, [])                                     # nothing English reached the voice
        self.assertEqual(answer, 'أرى كنبة على اليمين.')
        self.assertEqual(vision.language_correction, 'rewritten')
        self.assertEqual(fake.rewrites[0][1], 'ar')

    def test_a_failed_rewrite_gives_a_fixed_arabic_sentence_not_english(self):
        fake = FakeVision('I can see a couch.', rewrite=RuntimeError('ollama down'))
        vision = routes.EvidenceVision(fake, provider('ar'))
        answer = run(vision.answer(b'jpeg', 'شو في قدامي؟'))
        self.assertEqual(script_language(answer), 'ar')
        self.assertEqual(vision.language_correction, 'fallback')

    def test_quoted_english_text_is_accepted_and_an_explicit_request_switches_language(self):
        fake = FakeVision('مكتوب على القنينة: "NATURAL MINERAL WATER".')
        vision = routes.EvidenceVision(fake, provider('ar', ocr='NATURAL MINERAL WATER'))
        self.assertIn('NATURAL MINERAL WATER', run(vision.answer(b'jpeg', 'شو مكتوب عالقنينة؟')))
        self.assertIsNone(vision.language_correction)
        fake = FakeVision('It says NATURAL MINERAL WATER.')
        vision = routes.EvidenceVision(fake, provider('ar', ocr='NATURAL MINERAL WATER'))
        self.assertEqual(run(vision.answer(b'jpeg', 'شو مكتوب؟ جاوبني بالانجليزي')), 'It says NATURAL MINERAL WATER.')
        self.assertEqual(vision.answer_language, 'en')


def line(text, x1, y1, x2, y2, confidence=0.95):
    return {'text': text, 'confidence': confidence, 'coordinates': [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]}


class TextOnObjectsTests(unittest.TestCase):
    def test_the_smallest_detected_object_around_the_text_is_what_it_was_written_on(self):
        lines = [line('NATURAL MINERAL WATER', 540, 320, 740, 350), line('500 ml', 560, 420, 640, 450)]
        objects = [('wall', 0.6, (0, 0, 1280, 720), 'yoloe'), ('bottle', 0.7, (520, 80, 760, 660), 'yoloe'),
                   ('label', 0.5, (520, 300, 760, 470), 'yoloe'), ('chair', 0.9, (900, 300, 1200, 700), 'yolo26n')]
        carrier = carrier_of(lines, objects, (1280, 720))
        # The smallest container is the label; a detected label inside a bottle box is text on the bottle.
        self.assertEqual((carrier['label'], carrier['detector_class'], carrier['via']), ('bottle', 'bottle', 'label'))
        alone = carrier_of(lines, [objects[2]], (1280, 720))
        self.assertEqual(alone['label'], 'label')                       # a bare label: the product was not detected
        carrier = carrier_of(lines, objects[:2], (1280, 720))
        self.assertEqual((carrier['label'], carrier['detector_class']), ('bottle', 'bottle'))
        self.assertIsNone(carrier_of(lines, [('chair', 0.9, (900, 300, 1200, 700), 'yolo26n')], (1280, 720)))

    def test_printed_facts_are_quoted_and_only_unambiguous_dates_explained(self):
        self.assertEqual(label_facts('NATURAL MINERAL WATER 500 ml'), [{'type': 'quantity', 'text': '500 ml'}])
        self.assertEqual(label_facts('EXP 12/2027 LOT 44')[0], {'type': 'expiry', 'text': 'EXP 12/2027'})
        self.assertEqual(explain_date('12/2027', 'en'), 'December 2027')
        self.assertIsNone(explain_date('03.11.2026', 'en'))            # 3 November or 11 March: quoted, not interpreted

    def test_printed_quantities_and_dates_are_not_room_numbers(self):
        # Measured end to end: "500 ml" made a bottle label a room sign that then answered door questions.
        self.assertEqual(classify('MINERAL WATER 500 ml'), ('text', []))
        self.assertEqual(classify('EXP 12/2027'), ('text', []))
        self.assertEqual(classify('ROOM 641A')[0], 'room_sign')


def event(eid, text, seen, carrier=None, kind='text', facts=None):
    return {'id': eid, 'frame_id': eid, 'first_seen': seen, 'last_seen': seen, 'kind': kind, 'text': text, 'confidence': 0.95,
            'language': 'en', 'details': {'door': 'unknown', 'carrier': carrier and {'label': carrier}, 'facts': facts}, 'vector': None}


class ObjectMemoryTests(unittest.TestCase):
    NOW = 10_000.0

    def test_bottle_questions_choose_bottle_text_and_say_where_it_was(self):
        events = [event(1, 'LABORATORY 204', self.NOW - 400, 'door', 'room_sign'),
                  event(2, 'NATURAL MINERAL WATER 500 ml', self.NOW - 300, 'bottle', 'product_text')]
        ranked = rank_events(events, 'What was written on the bottle earlier?', self.NOW)
        self.assertEqual(ranked['choice']['id'], 2)
        answer = memory_answer(ranked['choice'], 'en', self.NOW)
        self.assertIn('on a bottle', answer)
        self.assertIn('"NATURAL MINERAL WATER 500 ml"', answer)
        self.assertIn('قنينة', memory_answer(ranked['choice'], 'ar', self.NOW))
        ranked = rank_events(events, 'شو كان مكتوب عالباب؟', self.NOW)
        self.assertEqual(ranked['choice']['id'], 1)

    def test_facts_are_answered_from_the_printed_text_only(self):
        events = [event(2, 'MINERAL WATER 500 ml EXP 12/2027', self.NOW - 200, 'bottle', 'product_text',
                        facts=[{'type': 'quantity', 'text': '500 ml'}, {'type': 'expiry', 'text': 'EXP 12/2027'}])]
        ranked = rank_events(events, 'What was the expiration date?', self.NOW)
        answer = memory_answer(ranked['choice'], 'en', self.NOW, fact=ranked['fact'])
        self.assertIn('"EXP 12/2027", that is December 2027', answer)
        ranked = rank_events(events, 'What was the capacity written on the bottle?', self.NOW)
        self.assertIn('"500 ml"', memory_answer(ranked['choice'], 'en', self.NOW, fact=ranked['fact']))
        no_date = [event(3, 'NATURAL MINERAL WATER', self.NOW - 100, 'bottle', 'product_text', facts=[])]
        self.assertIsNone(rank_events(no_date, 'What was the expiration date?', self.NOW)['choice'])   # never guessed

    def test_text_without_a_detected_object_is_offered_honestly_and_two_bottles_are_asked_about(self):
        unknown = [event(4, 'ORGANIC OLIVE OIL', self.NOW - 120)]
        ranked = rank_events(unknown, 'What did the bottle say?', self.NOW)
        self.assertTrue(ranked['carrier_unconfirmed'])
        self.assertIn("couldn't tell what it was written on", memory_answer(ranked['choice'], 'en', self.NOW, carrier_unconfirmed=True))
        self.assertIsNone(rank_events([event(5, 'EXIT', self.NOW - 60, 'sign', 'exit_sign')], 'What did the bottle say?', self.NOW)['choice'])
        two = [event(6, 'SPARKLING WATER', self.NOW - 200, 'bottle', 'product_text'), event(7, 'ORANGE JUICE', self.NOW - 100, 'bottle', 'product_text')]
        ranked = rank_events(two, 'What was written on the bottle?', self.NOW)
        self.assertTrue(ranked['ambiguous'])
        self.assertIn('Which one do you mean?', clarify([ranked['choice'], *ranked['alternatives']], 'en', self.NOW))
        self.assertIn('different texts', clarify([ranked['choice'], *ranked['alternatives']], 'en', self.NOW))

    def test_door_questions_ignore_product_text_and_bare_labels_may_be_the_bottle(self):
        # The end-to-end failure: a door plate, then a bottle label seen later in the same session.
        door = {**event(8, '641A', self.NOW - 300, 'door', 'room_sign'), 'details': {'door': 'text_on_door', 'carrier': {'label': 'door'}}}
        bottle = event(9, 'MINERAL WATER 500 ml', self.NOW - 250, 'bottle', 'product_text')
        for question in ('شو كان مكتوب عالباب قبل شوي؟', 'What was written on the door?'):
            ranked = rank_events([door, bottle], question, self.NOW)
            self.assertEqual(ranked['choice']['id'], 8, question)
            self.assertFalse(ranked['ambiguous'], question)
        # Seen 4 s apart (inside the sighting gap): the short plate is not merged into the bottle label.
        close = {**door, 'first_seen': self.NOW - 254, 'last_seen': self.NOW - 254}
        ranked = rank_events([close, bottle], 'شو كان مكتوب على الباب قبل شوي', self.NOW)
        self.assertEqual(ranked['choice']['text'], '641A')
        label = event(10, 'MINERAL WATER 500 ml', self.NOW - 250, 'label', 'product_text')
        ranked = rank_events([door, label], 'What was written on the bottle earlier?', self.NOW)
        self.assertEqual((ranked['choice']['id'], ranked['carrier_unconfirmed']), (10, True))

    def test_levantine_i_read_is_a_memory_question_but_near_is_not(self):
        for question in ('شو آخر شي قريته؟', 'شو آخر شي قريتي', 'شو قرأت على الباب؟'):
            self.assertTrue(text_question(question) and historical_intent(question), question)
        self.assertFalse(text_question('هل الكرسي قريب؟'))
        # Measured end to end: "describe the place" (المكان contains كان, "was") went to memory and failed.
        self.assertFalse(historical_intent('صف المكان بالتفصيل.'))
        self.assertTrue(historical_intent('شو كانت سعة القنينة؟'))


def expansion(scale, response=0.9, std=40.0, inspecting=False):
    return {'reliable': response >= 0.7, 'scale': scale, 'response': response, 'std': std, 'flat': std < 8, 'inspecting': inspecting}


class CloseRangeWarningTests(unittest.TestCase):
    def feed(self, tracker, frames, forward=True, usable=True, step=0.4, namer=None):
        alerts = []
        for i, item in enumerate(frames):
            t = 100.0 + i * step
            if usable:
                result = tracker.update([], 1280, 720, t, language='en', forward=forward, motion=None, expansion=item, namer=namer)
            else:
                result = tracker.unusable(t, 'blur', expansion=item, forward=forward, language='en')
            alerts += result['alerts']
        return alerts

    def test_a_wall_filling_the_view_is_warned_about_before_contact(self):
        alerts = self.feed(AwarenessTracker(), [expansion(1.0), expansion(1.12), expansion(1.2)], namer=lambda: 'wall')
        self.assertEqual([a['text'] for a in alerts], ["Careful, there's a wall ahead."])
        self.assertEqual(alerts[0]['kind'], 'looming')

    def test_blurred_close_frames_still_warn_but_never_name_without_a_direction(self):
        alerts = self.feed(AwarenessTracker(), [expansion(1.0), expansion(1.25), expansion(1.3)], forward=False, usable=False)
        self.assertEqual([a['text'] for a in alerts], ['Careful, something is close.'])

    def test_a_flat_view_right_after_measured_approach_warns_once(self):
        tracker = AwarenessTracker()
        alerts = self.feed(tracker, [expansion(1.0), expansion(1.06), expansion(1.0, 0.3, std=4.0), expansion(1.0, 0.3, std=3.0)], usable=False)
        self.assertEqual([a['text'] for a in alerts], ['Careful, something is close ahead.'])
        self.assertEqual(tracker.unusable(102.0, 'blur', expansion(1.0, 0.3, std=3.0), True)['reason'], 'close_surface')

    def test_holding_turning_shaking_and_reading_a_held_label_stay_quiet(self):
        self.assertEqual(self.feed(AwarenessTracker(), [expansion(1.0)] * 6), [])
        self.assertEqual(self.feed(AwarenessTracker(), [expansion(1.0, 0.4)] * 6), [])           # weak peaks: unknown, not approach
        self.assertEqual(self.feed(AwarenessTracker(), [expansion(1.0, std=3.0)] * 6, usable=False), [])   # flat without approach
        reading = [expansion(1.0, inspecting=True), expansion(1.3, inspecting=True), expansion(1.3, inspecting=True)]
        self.assertEqual(self.feed(AwarenessTracker(), reading), [])

    def test_the_summary_says_why_a_frame_was_silent(self):
        result = AwarenessTracker().update([], 1280, 720, 1.0, forward=False, expansion=expansion(1.0))
        self.assertEqual(result['hazard']['why_silent'], 'nothing_detected')


class DistanceAnswerTests(unittest.TestCase):
    def test_targets_and_shared_proximity_levels(self):
        self.assertEqual(target_of('How far is the door?'), 'door')
        self.assertEqual(target_of('قديش بعيد الحيط؟'), 'wall')
        self.assertEqual(target_of('Is the obstacle getting closer?'), 'obstacle')
        self.assertEqual(proximity_level((0.4, 0.5, 0.6, 0.95), True, 'chair'), ('near', 'floor_contact_low'))
        self.assertEqual(proximity_level((0.4, 0.5, 0.6, 0.95), False, 'chair'), ('unknown', 'direction_unknown'))
        self.assertEqual(proximity_level((0.4, 0.5, 0.6, 0.95), True, 'bottle'), ('unknown', 'not_on_floor'))
        self.assertEqual(proximity_level((0.05, 0.0, 0.95, 1.0), False, 'bottle'), ('very_close', 'fills_view'))

    def test_answers_are_relative_or_unknown_never_metres(self):
        near = {'status': 'ok', 'items': [{'label': 'door', 'box': (0.3, 0.1, 0.7, 0.95), 'level': 'near', 'basis': 'floor_contact_low',
                                           'approaching': True}], 'looming': {}}
        text = spatial_answer(near, 'door', 'en')
        self.assertEqual(text, "The door appears nearby. It seems to be getting closer. I can't measure the exact distance.")
        unknown = {'status': 'ok', 'items': [{'label': 'chair', 'box': (0.4, 0.5, 0.6, 0.8), 'level': 'unknown', 'basis': 'direction_unknown',
                                              'approaching': False}], 'looming': {}}
        self.assertEqual(spatial_answer(unknown, 'chair', 'en'), "I can see the chair, but I can't reliably tell how far away it is.")
        self.assertIsNone(spatial_answer({'status': 'ok', 'items': [], 'looming': {}}, 'door', 'en'))   # not detected: VLM + guard
        for language in ('en', 'fr', 'ar'):
            self.assertNotRegex(spatial_answer(near, 'door', language), r'\d')
        person = {'status': 'ok', 'items': [{**unknown['items'][0], 'label': 'person'}], 'looming': {}}
        self.assertEqual(spatial_answer(person, 'person', 'en'), "I can see the person, but I can't reliably tell how far away they are.")

    def test_an_undetected_object_never_gets_a_nearness_claim_from_the_image_impression(self):
        # Measured with Qwen: "The table is in front of you, close to your position." for an undetected table.
        from backend.integration.intent import guard
        cases = [("I can't tell how far away it is. The table is in front of you, close to your position.", 'Is the table close to me?', 'en',
                  "I can't tell how far away it is."),
                 ('Je ne peux pas dire à quelle distance elle est. Elle est très proche de vous.', 'À quelle distance est la porte ?', 'fr',
                  'Je ne peux pas dire à quelle distance elle est.'),
                 ('لا أستطيع معرفة المسافة. الطاولة قريبة منك.', 'كم تبعد الطاولة؟', 'ar', 'لا أستطيع معرفة المسافة.'),
                 ("I can't tell how far away it is. The door is near the window.", 'How far is the door?', 'en',
                  "I can't tell how far away it is. The door is near the window.")]   # relative to another object: kept
        for answer, question, language, expected in cases:
            self.assertEqual(guard(answer, question, language)[0], expected)

    def test_a_distance_question_uses_the_spatial_evidence_not_the_vlm(self):
        fake = FakeVision('It is about 2 metres away.')
        p = provider('en')

        async def spatial(target):
            return {'status': 'ok', 'items': [{'label': target, 'box': (0.3, 0.1, 0.7, 0.95), 'level': 'near', 'basis': 'floor_contact_low',
                                               'approaching': False}], 'looming': {}}
        p.spatial = spatial
        vision = routes.EvidenceVision(fake, p)
        self.assertEqual(run(vision.answer(b'jpeg', 'How far is the door?')), "The door appears nearby. I can't measure the exact distance.")
        self.assertEqual((vision.answer_source, fake.prompts), ('spatial', []))


if __name__ == '__main__':
    unittest.main()
