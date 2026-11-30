"""Blind-first speech: wording rules, follow-up context, streamed answers (2026-11-22).

Mocked models only. Real-model wording results are in tools/integration/evaluate_answers.py
(docs/evaluation/PRODUCT_ACCEPTANCE.md); these tests pin the deterministic parts.
"""
import asyncio
import json
from pathlib import Path
import re
import typing
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from backend.integration import routes
from backend.integration.awareness import LABELS, NOTICES, phrase
from backend.integration.gpu_budget import power_status
from backend.integration.intent import (FORWARD_TEXT, HISTORICAL_TEXT, NO_OBSTACLE, NO_SAFETY, UNKNOWN_DISTANCE, UNKNOWN_FACING_TEXT, guard,
                                        path_answer, spoken_style)
from backend.integration.memory import follow_up_intent, memory_answer, not_recorded
from backend.integration.service import SessionWorker

ROOT = Path(__file__).resolve().parents[1]
TECHNICAL = re.compile(r"camera|image|picture|photo|frame|caméra|l'image|الصورة|الكاميرا", re.I)
# Second person: "ahead"/"your", or "you're getting closer" (vous vous rapprochez, أنت تقترب).
EGOCENTRIC = re.compile(r"\bahead\b|\byour\b|\byou're\b|devant vous|votre|vous vous|أمامك|يسارك|يمينك|أنت", re.I)


class WordingTests(unittest.TestCase):
    def test_warnings_talk_to_the_user_and_claim_direction_only_when_declared(self):
        for language in ('en', 'fr', 'ar'):
            for label in [*LABELS, 'near', 'wall', 'door', 'unknown']:
                for where in ('left', 'center', 'right'):
                    for closer in ((False, True) if label in LABELS else (False,)):
                        for floor in ((False, True) if label in ('backpack', 'handbag', 'suitcase') else (False,)):
                            text = phrase(label, where, language, True, closer, floor=floor)
                            self.assertNotRegex(text, TECHNICAL, text)
                            self.assertLessEqual(len(text.split()), 12, text)   # short enough to hear at a glance
                            self.assertRegex(text, EGOCENTRIC, text)           # forward camera: "ahead"
        # Without a declared forward camera only "something is very close" is ever said, with no direction.
        for language in ('en', 'fr', 'ar'):
            self.assertNotRegex(phrase('near', 'center', language, False), EGOCENTRIC)

    def test_examples_read_naturally_in_three_languages(self):
        self.assertEqual(phrase('handbag', 'center', 'en', True, floor=True), "Careful, there's a bag on the floor ahead.")
        self.assertEqual(phrase('chair', 'center', 'en', True), "Careful, there's a chair directly ahead.")
        self.assertEqual(phrase('chair', 'right', 'en', True), "Careful, there's a chair ahead, on your right.")
        self.assertEqual(phrase('person', 'center', 'fr', True), 'Attention, il y a une personne juste devant vous.')
        self.assertEqual(phrase('suitcase', 'center', 'ar', True, closer=True), 'انتبه، أنت تقترب من حقيبة السفر.')
        self.assertEqual(phrase('backpack', 'center', 'ar', True, floor=True), 'انتبه، توجد حقيبة على الأرض أمامك.')
        self.assertEqual(phrase('near', 'center', 'en', True), 'Careful, something is very close ahead.')
        self.assertEqual(phrase('wall', 'center', 'en', True), "Careful, there's a wall ahead.")
        self.assertEqual(phrase('door', 'center', 'fr', True), 'Attention, il y a une porte devant vous.')

    def test_fixed_answers_and_notices_avoid_picture_talk(self):
        live = [{'label': 'chair', 'confidence': 0.9, 'position': 'left', 'lower_centre': True, 'box': [0.3, 0.5, 0.5, 0.95], 'obstacle_class': True}]
        for language in ('en', 'fr', 'ar'):
            for text in (path_answer(live, language), path_answer(live, language, True), NO_OBSTACLE[language], NO_SAFETY[language],
                         UNKNOWN_DISTANCE[language], not_recorded(language)):
                self.assertNotRegex(text, TECHNICAL, text)
            self.assertNotRegex(path_answer(live, language), EGOCENTRIC.pattern.replace(r'|\byour\b', ''))
        for key, texts in NOTICES.items():
            for language, text in texts.items():
                if key not in ('limited_blur', 'limited_stalled', 'view_unclear', 'view_none', 'camera_stopped'):  # the user must act on the camera
                    self.assertNotRegex(text, TECHNICAL, f'{key}/{language}')

    def test_memory_answer_is_two_short_spoken_sentences(self):
        event = {'last_seen': 100.0, 'text': 'ROOM 204', 'confidence': 0.95, 'details': {}}
        self.assertEqual(memory_answer(event, 'en', 100.0 + 125), 'About 2 minutes ago, I saw a sign. It said "ROOM 204".')
        self.assertEqual(memory_answer(event, 'fr', 110.0), "À l'instant, j'ai vu un panneau. Il indiquait : « ROOM 204 ».")
        self.assertIn('رأيت لافتة', memory_answer(event, 'ar', 110.0))

    def test_guard_texts_are_still_recognised_as_refusals(self):
        for language in ('en', 'fr', 'ar'):
            self.assertEqual(guard(NO_SAFETY[language], 'Is it safe?', language), (NO_SAFETY[language], False))
            self.assertEqual(guard(UNKNOWN_DISTANCE[language], 'How far is it?', language)[1], False)


class SyncTests(unittest.TestCase):
    def test_every_notice_can_be_spoken_by_key_and_the_browser_copy_is_identical(self):
        allowed = set(typing.get_args(typing.get_args(routes.SpeechRequest.model_fields['phrase'].annotation)[0]))
        self.assertEqual(allowed, set(NOTICES))
        source = (ROOT / 'web/dashboard/src/i18n.ts').read_text(encoding='utf-8')
        block = source[source.index('export const NOTICES'):source.index('export type NoticeKey')]
        for key, texts in NOTICES.items():
            line = next(l for l in block.splitlines() if l.strip().startswith(f'{key}:'))
            for language, text in texts.items():
                self.assertIn(f'{language}: {json.dumps(text, ensure_ascii=False)}', line, f'{key}/{language}')

    def test_power_status_shape(self):
        status = power_status()
        self.assertEqual(set(status), {'on_battery', 'battery_percent'})
        self.assertIn(status['on_battery'], (True, False, None))


class SpokenStyleTests(unittest.TestCase):
    def test_rewrites_only_how_positions_are_said(self):
        cases = [('Yes, there is a couch on the right side of the image.', 'en', False, 'Yes, there is a couch on the right.'),
                 ('I can see a dining table with chairs in front of you.', 'en', False, 'I can see a dining table with chairs.'),
                 ('Yes, there is a chair ahead to your left.', 'en', False, 'Yes, there is a chair on the left.'),
                 ('Yes, there is a chair ahead to your left.', 'en', True, 'Yes, there is a chair ahead to your left.'),
                 ('Je vois une table et des chaises devant vous.', 'fr', False, 'Je vois une table et des chaises.'),
                 ('أرى كرسيًا على يسارك.', 'ar', False, 'أرى كرسيًا على اليسار.'),
                 ('Oui, la porte est ouverte.', 'fr', False, 'Oui, la porte est ouverte.')]
        for text, language, forward, expected in cases:
            self.assertEqual(spoken_style(text, language, forward)[0], expected, text)


class FollowUpTests(unittest.TestCase):
    def test_narrow_follow_ups_only(self):
        for question in ('And the room number?', 'What about the number?', 'Et le numéro ?', 'والرقم؟', 'What else did it say?'):
            self.assertTrue(follow_up_intent(question), question)
        for question in ('Is that a door?', 'What is in front of me now?', 'And what is ahead?', 'وين الباب؟', 'Describe the room.'):
            self.assertFalse(follow_up_intent(question), question)

    def test_provider_continues_the_cited_sign_only_shortly_after_a_memory_answer(self):
        provider = routes.ScopedProvider(None, 's', 't', 'auto', None)
        provider.history = [{'source': 'memory', 'event_id': 9, 'age_seconds': 20, 'question': 'What did the sign say?', 'answer': '...'}]
        self.assertEqual(provider.follow_up_event('And the room number?'), 9)
        provider.history[-1]['age_seconds'] = 200
        self.assertIsNone(provider.follow_up_event('And the room number?'))
        provider.history[-1].update(age_seconds=20, source='vlm')
        self.assertIsNone(provider.follow_up_event('And the room number?'))

    def test_conversation_context_is_labelled_as_possibly_outdated(self):
        text = routes.conversation_text([{'question': "What's ahead?", 'answer': 'A table and a blue chair.', 'age_seconds': 12,
                                          'evidence_mode': 'current'}])
        self.assertIn('may no longer be true', text)
        self.assertIn("Person: What's ahead?\nYou (about the view at that time, 12 s ago): A table and a blue chair.", text)
        self.assertEqual(routes.conversation_text([]), '')

    def test_recent_turns_are_this_sessions_bounded_and_ordered(self):
        rows = [{'received_at': 990.0, 'response': {'question': 'Q2', 'answer': 'A2', 'evidence_mode': 'historical',
                                                    'answer_source': 'memory', 'memory': {'event_id': 4}}},
                {'received_at': 700.0, 'response': {'question': 'Q1', 'answer': 'A1'}}]
        executed = []
        connection = SimpleNamespace(execute=lambda sql, args: executed.append(args) or SimpleNamespace(fetchall=lambda: rows))
        worker = SimpleNamespace(authorize=lambda sid, token: None, clock=lambda: 1000.0, db=SimpleNamespace(connection=connection))
        turns = SessionWorker.recent_turns(worker, 's', 't')
        self.assertEqual(executed[0][0], 's')
        self.assertEqual([t['question'] for t in turns], ['Q2'])       # Q1 is older than the 3-minute window
        self.assertEqual((turns[0]['source'], turns[0]['event_id'], turns[0]['age_seconds']), ('memory', 4, 10.0))


class FakeStreamingVision:
    model = 'fake-vlm'

    def __init__(self, pieces):
        self.pieces, self.prompts = pieces, []

    async def answer_stream(self, image, prompt, on_text, max_tokens=160):
        self.prompts.append(prompt)
        for piece in self.pieces:
            await on_text(piece)
        return ''.join(self.pieces).strip()

    async def answer(self, image, prompt, max_tokens=160):
        self.prompts.append(prompt)
        return ''.join(self.pieces).strip()


def provider(language='en', facing='unknown', history=None):
    return SimpleNamespace(supplied=None, mode='current', sampled_at='now', language=language, history=history or [],
                           provenance={'source': 'live', 'age_seconds': 0.3, 'perception': None, 'live_objects': [], 'facing': facing})


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def run_vision(self, pieces, question, **kwargs):
        vision = routes.EvidenceVision(FakeStreamingVision(pieces), provider(**kwargs))
        phrases = []

        async def collect(text):
            phrases.append(text)
        vision.on_phrase = collect
        answer = await vision.answer(b'jpeg', question)
        return vision, phrases, answer

    async def test_sentences_are_released_in_order_and_styled(self):
        vision, phrases, answer = await self.run_vision(
            ['I can see a sofa on the right side ', 'of the image. A TV', ' is in the middle.'], 'Describe the room.')
        self.assertEqual(phrases, ['I can see a sofa on the right.', 'A TV is in the middle.'])
        self.assertEqual(answer, 'I can see a sofa on the right. A TV is in the middle.')
        self.assertEqual(vision.streamed, answer)
        self.assertTrue(vision.restyled)

    async def test_names_abbreviations_and_quoted_text_are_not_cut_mid_sentence(self):
        cases = [
            (['The sign says "PUSH. ', 'PULL." A door', ' is ahead of you.'], ['The sign says "PUSH. PULL."', 'A door is ahead of you.']),
            (['The plaque reads Dr. Haddad, Room No. 204. ', 'A bench is nearby.'],
             ['The plaque reads Dr. Haddad, Room No. 204.', 'A bench is nearby.']),
            (["Le panneau indique « Sortie. Entrée ». M. Dupont est", ' écrit dessous.'],
             ['Le panneau indique « Sortie. Entrée ».', 'M. Dupont est écrit dessous.']),
            (['I see items, e.g. a cup and a plate. J. Smith', ' is on the label.'],
             ['I see items, e.g. a cup and a plate.', 'J. Smith is on the label.']),
            (['أرى بابًا. ', 'مكتوب عليه "غرفة ٢٠٤".'], ['أرى بابًا.', 'مكتوب عليه "غرفة ٢٠٤".']),
        ]
        for pieces, expected in cases:
            released = []

            async def emit(text):
                released.append(text)
            stream = routes.PhraseStream(emit, lambda text: False)
            for piece in pieces:
                await stream.feed(piece)
            await stream.finish()
            self.assertEqual(released, expected)

    def test_sentence_end_waits_for_the_next_character(self):
        self.assertIsNone(routes.PhraseStream.sentence_end('A chair is ahead. '))      # "Mr. ..." or a new sentence?
        self.assertEqual(routes.PhraseStream.sentence_end('A chair is ahead. A'), 18)
        self.assertEqual(routes.PhraseStream.sentence_end('A chair\nA table'), 8)

    async def test_an_unsafe_sentence_is_never_spoken_and_the_guard_answer_replaces_it(self):
        vision, phrases, answer = await self.run_vision(['I see a hallway. ', 'You can walk forward safely.'], 'Can I walk forward?')
        self.assertEqual(phrases, ['I see a hallway.'])
        self.assertTrue(vision.guarded)
        self.assertEqual(answer, NO_OBSTACLE['en'])

    async def test_distance_questions_are_not_streamed(self):
        vision, phrases, answer = await self.run_vision(['The table is on the left.'], 'How far is the table?')
        self.assertEqual(phrases, [])
        self.assertTrue(answer.startswith(UNKNOWN_DISTANCE['en']))

    async def test_spatial_rule_sits_just_before_the_question_and_follows_the_declared_facing(self):
        for facing, rule in (('unknown', UNKNOWN_FACING_TEXT), ('forward', FORWARD_TEXT)):
            fake = FakeStreamingVision(['A chair.'])
            await routes.EvidenceVision(fake, provider(facing=facing, history=[
                {'question': 'Q', 'answer': 'A', 'age_seconds': 5, 'evidence_mode': 'current'}])).answer(b'jpeg', 'What is there?')
            self.assertTrue(fake.prompts[0].endswith(rule + '\nQuestion: What is there?'), facing)
            self.assertIn('Recent conversation', fake.prompts[0])


class StreamRouteTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.integration = SimpleNamespace(question_busy=True, worker=SimpleNamespace(synthesize_locked=lambda text, language: (b'WAV' + text.encode(), 'v')))

    async def consume(self, fake_run, speech='local'):
        with patch.object(routes, 'run_question', fake_run):
            response = await routes.stream_question(None, self.integration, 's', None, None, 'auto', None, 't', None, speech)
            lines = [json.loads(chunk) async for chunk in response.body_iterator]
        await asyncio.sleep(0)
        return lines

    async def test_phrases_then_the_unchanged_final_response(self):
        async def fake_run(*args, stream=None, emit=None):
            await emit('First sentence.', 'fr'); await emit('Second.', 'fr')
            stream['released'] = 'First sentence. Second.'
            return {'answer': 'First sentence.  Second.', 'language': 'fr', 'question_id': 3}
        lines = await self.consume(fake_run, speech='piper')
        self.assertEqual([l['type'] for l in lines], ['phrase', 'phrase', 'answer'])
        self.assertEqual((lines[0]['text'], lines[0]['language']), ('First sentence.', 'fr'))
        self.assertTrue(lines[2]['complete'])
        self.assertEqual(lines[2]['response']['question_id'], 3)
        self.assertFalse(self.integration.question_busy)

    async def test_errors_before_any_phrase_keep_their_http_status(self):
        async def fake_run(*args, stream=None, emit=None):
            raise HTTPException(404, 'The current camera view is too dark.')
        with patch.object(routes, 'run_question', fake_run), self.assertRaises(HTTPException) as caught:
            await routes.stream_question(None, self.integration, 's', None, None, 'auto', None, 't', None, 'local')
        self.assertEqual(caught.exception.status_code, 404)
        await asyncio.sleep(0)
        self.assertFalse(self.integration.question_busy)

    async def test_a_non_streamed_answer_carries_piper_audio_when_asked(self):
        async def fake_run(*args, stream=None, emit=None):
            return {'answer': 'Il indiquait : « SALLE 12 ».', 'language': 'fr', 'question_id': 4}
        with patch('backend.integration.speech.available_voices', return_value={'fr': 'x'}):
            lines = await self.consume(fake_run, speech='piper')
        self.assertEqual(len(lines), 1)
        self.assertFalse(lines[0]['complete'])
        self.assertTrue(lines[0]['audio'])

    async def test_natural_voice_streams_each_sentence_with_its_audio(self):
        made = []
        self.integration.worker = SimpleNamespace(synthesize_locked=lambda text, language, engine='piper': made.append((language, engine)) or (b'WAV', 'v'))

        async def fake_run(*args, stream=None, emit=None):
            stream['language'] = 'en'
            await emit('I can see a sofa.', 'en')
            stream['released'] = 'I can see a sofa.'
            return {'answer': 'I can see a sofa.', 'language': 'en', 'question_id': 5}
        with patch('backend.integration.speech.natural_voices', return_value={'en': 'kokoro-af_heart'}), \
                patch('backend.integration.speech.available_voices', return_value={}):
            lines = await self.consume(fake_run, speech='natural')
        self.assertEqual([line['type'] for line in lines], ['phrase', 'answer'])
        self.assertTrue(lines[0]['audio'])                       # English now has a laptop voice (Kokoro)
        self.assertEqual(made, [('en', 'natural')])
        self.assertTrue(lines[1]['complete'])


class LocalSpeechEngineTests(unittest.TestCase):
    def test_natural_engine_uses_kokoro_for_english_french_and_piper_for_arabic(self):
        from backend.integration import speech
        local = speech.LocalSpeech()
        kokoro = SimpleNamespace(synthesize=lambda text, language: (b'K', 'kokoro'))
        local.kokoro = kokoro
        with patch('backend.integration.kokoro.available', return_value={'en': 'k', 'fr': 'k'}), \
                patch.object(speech.LocalSpeech, 'piper', lambda self, text, language: (b'P', 'piper')):
            self.assertEqual(local.synthesize('Hello.', 'en', 'natural'), (b'K', 'kokoro'))
            self.assertEqual(local.synthesize('Bonjour.', 'fr', 'natural'), (b'K', 'kokoro'))
            self.assertEqual(local.synthesize('مرحبا.', 'ar', 'natural'), (b'P', 'piper'))   # Kokoro has no Arabic
            self.assertEqual(local.synthesize('Bonjour.', 'fr'), (b'P', 'piper'))          # the original voices


if __name__ == '__main__':
    unittest.main()


class PreparedViewTests(unittest.TestCase):
    """The view pinned when the user pauses in a question is answered from (pre-encoded by Qwen)."""
    def worker(self, now):
        from backend.integration.service import SessionWorker
        worker = SessionWorker.__new__(SessionWorker)
        worker.clock = lambda: now[0]
        worker.authorize = lambda sid, token: {'language': 'en'}
        worker.current, worker.pinned, worker.latest = {}, {}, {}
        return worker

    def frame(self, sequence, captured_at):
        return {'image': f'jpeg{sequence}'.encode(), 'sequence': sequence, 'captured_at': captured_at, 'sampled_at': 'iso',
                'frame_id': None, 'objects': [], 'facing': 'unknown'}

    def test_pinned_frame_is_used_while_fresh_then_the_newest(self):
        now = [100.0]
        worker = self.worker(now)
        worker.current['s'] = self.frame(1, 99.8)
        self.assertEqual(SessionWorker.pin_current(worker, 's', 't'), b'jpeg1')
        worker.current['s'] = self.frame(2, 100.4)          # newer frames keep arriving
        now[0] = 101.2
        frame, _, _, provenance = SessionWorker.select(worker, 's', 't', 'current', None)
        self.assertEqual((frame.image, provenance['sequence'], provenance['prepared']), (b'jpeg1', 1, True))
        now[0] = 103.0                                       # pinned frame older than 3 s: never used
        frame, _, _, provenance = SessionWorker.select(worker, 's', 't', 'current', None)
        self.assertEqual((frame.image, provenance['prepared']), (b'jpeg2', False))

    def test_follow_up_pin_takes_the_newest_view_until_the_question_arrives(self):
        from backend.integration.service import SessionWorker
        now = [100.0]
        worker = self.worker(now)
        worker.current['s'] = self.frame(1, 99.8)
        self.assertEqual(SessionWorker.pin_current(worker, 's', 't'), b'jpeg1')           # early pause ("Hey, ...")
        self.assertIsNone(SessionWorker.pin_current(worker, 's', 't', True))              # nothing newer yet
        worker.current['s'] = self.frame(2, 101.9); now[0] = 102.0
        self.assertEqual(SessionWorker.pin_current(worker, 's', 't', True), b'jpeg2')     # later pause: newest view
        worker.current['s'] = self.frame(3, 102.9); now[0] = 103.0
        SessionWorker.question_arrived(worker, 's')
        self.assertIsNone(SessionWorker.pin_current(worker, 's', 't', True))              # the question chose its frame
        frame, _, _, provenance = SessionWorker.select(worker, 's', 't', 'current', None, False, True)
        self.assertEqual((frame.image, provenance['prepared'], provenance['pin']), (b'jpeg2', True, 'used'))

    def test_expired_pin_is_reported(self):
        from backend.integration.service import SessionWorker
        now = [100.0]
        worker = self.worker(now)
        worker.current['s'] = self.frame(1, 99.8)
        SessionWorker.pin_current(worker, 's', 't')
        worker.current['s'] = self.frame(2, 103.6); now[0] = 104.0
        _, _, _, provenance = SessionWorker.select(worker, 's', 't', 'current', None)
        self.assertEqual((provenance['prepared'], provenance['pin']), (False, 'expired (4.2 s old)'))

    def test_no_fresh_frame_means_no_pin(self):
        now = [100.0]
        worker = self.worker(now)
        worker.current['s'] = self.frame(1, 96.0)
        self.assertIsNone(SessionWorker.pin_current(worker, 's', 't'))
        self.assertEqual(worker.pinned, {})

    def test_vad_reports_one_pause_per_silence_inside_a_real_question(self):
        source = (ROOT / 'web/dashboard/src/services/voiceActivity.ts').read_text(encoding='utf-8')
        self.assertIn("pauseMs: 240", source)
        self.assertIn("this.callbacks.onPause?.()", source)


class PrefetchRouteTests(unittest.IsolatedAsyncioTestCase):
    async def test_one_pre_encode_at_a_time_and_only_for_a_fresh_view(self):
        started = asyncio.Event()

        class Assistant:
            calls = []

            async def prefetch(self, image):
                self.calls.append(image); started.set(); await asyncio.sleep(0.05); return True
        assistant = Assistant()
        pins = []

        async def control(name, sid, token, follow_up=False):
            pins.append((name, follow_up)); return f'redacted{len(pins)}'.encode()
        state = SimpleNamespace(assistant=assistant, integration=SimpleNamespace(control=control))
        request = SimpleNamespace(app=SimpleNamespace(state=state))
        await routes.prefetch(request, 's', 't')
        await started.wait()
        await routes.prefetch(request, 's', 't')              # still encoding: never two encodes at once
        await routes.prefetch(request, 's', 't')              # several later pauses: one follow-up only
        self.assertEqual((assistant.calls, pins), ([b'redacted1'], [('pin_current', False)]))
        await state.prefetch_task                             # ...then the newest view is pinned and encoded
        self.assertEqual((assistant.calls, pins), ([b'redacted1', b'redacted2'], [('pin_current', False), ('pin_current', True)]))
        await routes.prefetch(request, 's', 't')
        await state.prefetch_task
        self.assertEqual(len(pins), 3)
        self.assertEqual(len(assistant.calls), 3)

    async def test_follow_up_refused_once_the_question_arrived(self):
        class Assistant:
            calls = []

            async def prefetch(self, image):
                self.calls.append(image); await asyncio.sleep(0.02); return True
        assistant, pins = Assistant(), []

        async def control(name, sid, token, follow_up=False):
            pins.append(follow_up); return None if follow_up else b'first'   # worker: question already arrived
        state = SimpleNamespace(assistant=assistant, integration=SimpleNamespace(control=control))
        request = SimpleNamespace(app=SimpleNamespace(state=state))
        await routes.prefetch(request, 's', 't')
        await routes.prefetch(request, 's', 't')
        await state.prefetch_task
        self.assertEqual((assistant.calls, pins), ([b'first'], [False, True]))


class FollowUpAnswerTests(unittest.IsolatedAsyncioTestCase):
    async def test_follow_up_reads_the_stored_sign_frame_and_says_it_is_not_the_current_view(self):
        fake = FakeStreamingVision(['It said Room 204.'])
        provider = SimpleNamespace(supplied=None, mode='historical', sampled_at='earlier', language='en', history=[],
                                   provenance={'source': 'stored', 'age_seconds': 60, 'follow_up': True,
                                               'perception': {'objects': [], 'ocr_text': 'ROOM 204 COMPUTER LAB'},
                                               'memory': {'event': {'text': 'ROOM 204 COMPUTER LAB'}, 'ambiguous': False}})
        vision = routes.EvidenceVision(fake, provider)
        answer = await vision.answer(b'stored-jpeg', 'And the room number?')
        self.assertEqual((answer, vision.answer_source), ('It said Room 204.', 'memory_follow_up'))
        self.assertIn('not the current view', fake.prompts[0])
        self.assertIn('ROOM 204 COMPUTER LAB', fake.prompts[0])
        self.assertTrue(fake.prompts[0].endswith(HISTORICAL_TEXT + '\nQuestion: And the room number?'))  # past tense, never "ahead"


class SignListTests(unittest.TestCase):
    def test_list_questions_are_recognised_in_three_languages(self):
        from backend.integration.memory import list_intent
        for question in ('What signs did we pass?', 'Which doors did we see?', 'Quels panneaux avons-nous vus ?',
                         'شو اللافتات اللي شفناها؟'):
            self.assertTrue(list_intent(question), question)
        for question in ('What did the sign say?', 'Is there a sign ahead?', 'Que disait la dernière porte ?'):
            self.assertFalse(list_intent(question), question)

    def test_list_answer_quotes_saved_text_newest_first_and_is_bounded(self):
        from backend.integration.memory import list_answer
        events = [{'text': f'ROOM {100 + i}', 'last_seen': 100.0 + 60 * i} for i in range(7)]
        text = list_answer(events, 'en', 600.0)
        self.assertTrue(text.startswith('I read 7 signs, most recent first: "ROOM 106", about 2 minutes ago; "ROOM 105"'))
        self.assertIn('And 2 older.', text)
        self.assertNotIn('ROOM 100', text)
        self.assertNotIn('pass', text)                 # seeing a sign is not proof of walking past it

    def test_list_merges_variant_readings_of_one_sign_but_never_different_numbers(self):
        from backend.integration.memory import list_answer, _same_sign
        events = [{'text': 'Aalto-yliopisto Aalto-universitetet', 'confidence': 0.99, 'last_seen': 240.0},
                  {'text': 'Aalto-yliopisto Aalto-universitetet ot2igoiv', 'confidence': 0.87, 'last_seen': 590.0},
                  {'text': 'ROOM 204 OFFICE', 'confidence': 0.95, 'last_seen': 100.0},
                  {'text': 'ROOM 206 OFFICE', 'confidence': 0.95, 'last_seen': 160.0}]
        text = list_answer(events, 'en', 600.0)
        self.assertTrue(text.startswith('I read 3 signs, most recent first: "Aalto-yliopisto Aalto-universitetet", just now'), text)
        self.assertIn('"ROOM 206 OFFICE"', text); self.assertIn('"ROOM 204 OFFICE"', text)
        self.assertFalse(_same_sign('غرفة ٢٠٤ مختبر الحاسوب', 'غرفة  مختبر اليزياء'))   # a reading that lost its number
        self.assertTrue(_same_sign('غرفة ٢٠٤ مختبر الحاسوب', 'غرفة 204 مختبر الحاسوب'))


class TextRetryTests(unittest.TestCase):
    def test_a_duplicate_view_is_re_read_only_inside_a_short_window_after_unreadable_text(self):
        import numpy as np
        from backend.integration.selection import CalibratedFrameSelector
        from backend.mira.processing import Config
        rng = np.random.default_rng(3)
        frame = cv2_frame = (rng.random((720, 1280, 3)) * 255).astype(np.uint8)
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        image, meta = selector.prepare(frame, 0.0); selector.commit(0.0, meta)
        self.assertIsNotNone(image)
        self.assertEqual(selector.prepare(cv2_frame, 1.5)[1]['reason'], 'duplicate')      # same view: skipped
        selector.retry = {'until': 6.0, 'left': 2}
        image, meta = selector.prepare(frame, 3.0)
        self.assertIsNotNone(image); self.assertTrue(meta['text_retry'])
        self.assertEqual(selector.retry['left'], 1)
        self.assertEqual(selector.prepare(frame, 7.0)[1]['reason'], 'duplicate')         # window over
