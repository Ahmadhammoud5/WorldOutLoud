"""Obstacle awareness, task-aware answers and the deterministic answer guard.

Synthetic detections only (no model inference); real-image results are in
tools/integration/evaluate_answers.py and verify_local --awareness.
"""
import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException

from backend.integration.awareness import AwarenessTracker, STALE_GAP, WARNING_GAP, in_path, phrase
from backend.integration.intent import guard, instructions, path_answer, question_intents
from backend.integration.service import SessionWorker
from backend.mira.detectors import Detection

W, H = 1280, 720


def det(label, x1, y1, x2, y2, confidence=0.8):
    return Detection(label, confidence, [x1 * W, y1 * H, x2 * W, y2 * H])


CHAIR = det('chair', 0.40, 0.45, 0.62, 0.95)


class ForwardTracker(AwarenessTracker):
    """Most mechanics tests (confirmation, repetition, re-identification, pans) use a camera the user declared
    forward-facing: since 2026-11-22 named warnings are only spoken then (direction-unknown tests pass forward=False)."""
    def update(self, *args, forward=True, **options):
        return super().update(*args, forward=forward, **options)
STEADY = {'reliable': True, 'shift': 0.0, 'dx': 0.0, 'dy': 0.0, 'scale': 1.0, 'rotation_deg': 0.0}


class TrackerTests(unittest.TestCase):
    def feed(self, tracker, frames, start=0.0, step=0.5, **options):
        return [tracker.update(detections, W, H, start + i * step, **options) for i, detections in enumerate(frames)]

    def test_needs_confirmation_then_warns_once(self):
        tracker = ForwardTracker()
        results = self.feed(tracker, [[CHAIR]] * 4)
        self.assertEqual([len(r['alerts']) for r in results], [0, 1, 0, 0])
        self.assertEqual(results[1]['alerts'][0]['text'], "Careful, there's a chair directly ahead.")
        self.assertEqual([r['candidates'][0]['decision'] for r in results],
                         ['confirming 1/2', 'alert', 'already_announced', 'already_announced'])

    def test_every_rejection_is_explained(self):
        frames = [[det('tv', 0.4, 0.5, 0.6, 0.9), det('chair', 0.02, 0.05, 0.15, 0.3), det('chair', 0.4, 0.5, 0.6, 0.9, 0.22)]]
        decisions = {(c['label'], c['decision']) for c in self.feed(ForwardTracker(), frames)[0]['candidates']}
        self.assertEqual(decisions, {('tv', 'not_obstacle_class'), ('chair', 'outside_forward_area'), ('chair', 'low_confidence')})

    def test_real_webcam_confidence_range_is_accepted(self):
        # Real webcam chairs often score 0.3-0.5; the old 0.5 floor silently dropped them.
        results = self.feed(ForwardTracker(), [[det('chair', 0.40, 0.45, 0.62, 0.95, 0.34)]] * 2)
        self.assertEqual(len(results[1]['alerts']), 1)

    def test_single_frame_flicker_never_warns(self):
        results = self.feed(ForwardTracker(), [[CHAIR], [], [], [CHAIR], [], []])
        self.assertFalse(any(r['alerts'] for r in results))

    def test_background_classes_and_out_of_area_objects_are_ignored(self):
        frames = [[det('tv', 0.4, 0.5, 0.6, 0.9), det('chair', 0.02, 0.05, 0.15, 0.3), det('cup', 0.45, 0.7, 0.5, 0.8)]] * 4
        self.assertFalse(any(r['alerts'] or r['obstacles'] for r in self.feed(ForwardTracker(), frames)))
        self.assertFalse(in_path((0.85, 0.1, 0.98, 0.35)))
        self.assertTrue(in_path((0.46, 0.51, 0.55, 0.74)))  # narrower central object now counts

    def test_direction_and_wording_in_three_languages(self):
        left = det('couch', 0.10, 0.5, 0.48, 0.98)
        cases = (('en', "Careful, there's a couch ahead, on your left."),
                 ('fr', 'Attention, il y a un canapé devant vous, à gauche.'),
                 ('ar', 'انتبه، توجد أريكة أمامك، على يسارك.'))
        for language, expected in cases:
            alert = self.feed(ForwardTracker(), [[left]] * 2, language=language, forward=True)[1]['alerts'][0]
            self.assertEqual((alert['text'], alert['direction'], alert['facing']), (expected, 'left', 'forward'))
        # Direction not declared: the same near couch is not announced (the path is unknown).
        quiet = self.feed(ForwardTracker(), [[left]] * 3, forward=False)
        self.assertEqual([r['alerts'] for r in quiet], [[], [], []])
        self.assertEqual(quiet[-1]['candidates'][0]['risk_reason'], 'direction_unknown')
        self.assertEqual(phrase('chair', 'center', 'fr', True), 'Attention, il y a une chaise juste devant vous.')
        self.assertEqual(phrase('chair', 'center', 'ar', True), 'انتبه، يوجد كرسي أمامك مباشرة.')

    def test_a_new_object_of_the_same_class_is_not_suppressed(self):
        first = det('chair', 0.28, 0.5, 0.45, 0.95)
        second = det('chair', 0.56, 0.5, 0.72, 0.95)
        # (the second waits WARNING_GAP after the first warning: no bursts, but it is not dropped)
        alerts = [a['text'] for r in self.feed(ForwardTracker(), [[first]] * 3 + [[first, second]] * 8) for a in r['alerts']]
        self.assertEqual(alerts, ["Careful, there's a chair ahead, on your left.",
                                  "Careful, there's a chair ahead, on your right."])

    def test_same_object_briefly_lost_is_not_announced_again(self):
        frames = [[CHAIR]] * 2 + [[]] * 6 + [[CHAIR]] * 3   # 3 s occlusion: longer than track TTL, within re-identification
        self.assertEqual(sum(len(r['alerts']) for r in self.feed(ForwardTracker(), frames)), 1)

    def test_stale_gap_discards_old_tracks(self):
        tracker = ForwardTracker()
        self.assertEqual(len(self.feed(tracker, [[CHAIR]] * 2)[1]['alerts']), 1)
        later = STALE_GAP + 1.5
        first_after_gap = tracker.update([CHAIR], W, H, later)
        self.assertEqual((first_after_gap['obstacles'], first_after_gap['alerts']), ([], []))  # fresh confirmation needed
        # 2026-11-27: the same chair, same place, after a short stall is not announced again (it was just said)...
        again = tracker.update([CHAIR], W, H, later + 0.5)
        self.assertEqual((again['alerts'], again['candidates'][0]['decision']), ([], 'same_warning_said_recently'))
        # ...but it is after NAMED_REANNOUNCE (a new situation).
        from backend.integration.awareness import NAMED_REANNOUNCE
        much_later = later + NAMED_REANNOUNCE + 5
        tracker.update([CHAIR], W, H, much_later)
        self.assertEqual(len(tracker.update([CHAIR], W, H, much_later + 0.5)['alerts']), 1)

    def test_unusable_frames_report_unavailable_and_age_out_tracks(self):
        tracker = ForwardTracker()
        self.feed(tracker, [[CHAIR]] * 2)
        dark = tracker.unusable(4.0, 'dark')
        self.assertEqual((dark['status'], dark['reason'], dark['alerts']), ('unavailable', 'dark', []))
        self.assertEqual(tracker.tracks, [])

    def test_sustained_growth_warns_once_that_it_appears_closer(self):
        # Announced when near; growth after that (camera steady) escalates once to "getting closer".
        frames = [[det('person', 0.42, 0.45, 0.56, 0.90)]] * 2 + [[det('person', 0.36, 0.25, 0.62, 0.99)]] * 3
        alerts = [a['text'] for r in self.feed(ForwardTracker(), frames, forward=True, motion=STEADY) for a in r['alerts']]
        self.assertEqual(alerts, ["Careful, there's a person directly ahead.", "Careful, you're getting closer to the person."])
        # Without a camera-motion measurement, growth is never interpreted as approach.
        unknown = self.feed(ForwardTracker(), frames, forward=True)
        self.assertEqual([a['text'] for r in unknown for a in r['alerts']], ["Careful, there's a person directly ahead."])
        self.assertEqual(unknown[-1]['candidates'][0]['growth'], 'not_interpreted_camera_moving_or_unknown')
        self.assertEqual(phrase('dining table', 'center', 'ar', True, closer=True), 'انتبه، أنت تقترب من الطاولة.')
        self.assertEqual(phrase('chair', 'center', 'fr', True, closer=True), 'Attention, vous vous rapprochez de la chaise.')

    def test_phrases_never_claim_clear_safe_or_distance(self):
        for language in ('en', 'fr', 'ar'):
            for forward in (True, False):
                for where in ('left', 'center', 'right'):
                    for closer in (False, True):
                        text = phrase('chair', where, language, forward, closer).casefold()
                        for word in ('safe', 'clear', 'sûr', 'dégagé', 'آمن', 'metre', 'meter', 'mètre', 'متر'):
                            self.assertNotIn(word, text)


class AnswerTests(unittest.TestCase):
    LIVE = [{'label': 'bed', 'confidence': 0.88, 'position': 'right', 'lower_centre': True, 'box': [0.41, 0.47, 0.96, 0.98], 'obstacle_class': True},
            {'label': 'chair', 'confidence': 0.88, 'position': 'left', 'lower_centre': False, 'box': [0.17, 0.59, 0.36, 0.99], 'obstacle_class': True},
            {'label': 'tv', 'confidence': 0.9, 'position': 'center', 'lower_centre': True, 'box': [0.4, 0.5, 0.6, 0.9], 'obstacle_class': False}]

    def test_intents_and_brevity_budget(self):
        self.assertEqual(question_intents('Is my path clear?'), ['path'])
        self.assertEqual(question_intents('À quelle distance est le canapé ?'), ['distance'])
        self.assertEqual(question_intents('صف المكان.'), ['describe'])
        self.assertEqual(question_intents('Is the door open?'), [])
        self.assertEqual(question_intents('Which way is the exit?'), [])
        self.assertEqual(instructions('Is the door open?')[1], 70)
        self.assertEqual(instructions('Describe the room.')[1], 160)

    def test_path_answer_names_the_in_path_obstacle_factually(self):
        self.assertEqual(path_answer(self.LIVE, 'en'), 'I can see a bed on the right. It may be in your way.')
        self.assertEqual(path_answer(self.LIVE, 'fr', forward=True), 'Il y a un lit devant vous, à droite. Le passage semble encombré. Il y a aussi une chaise à votre gauche.')
        self.assertEqual(path_answer(self.LIVE, 'ar'), 'يوجد سرير على اليمين. قد يعيق طريقك.')
        self.assertIsNone(path_answer([self.LIVE[2]], 'en'))  # a TV is not an obstacle
        self.assertIsNone(path_answer(None, 'en'))

    def test_guard_replaces_verdicts_and_invented_distances(self):
        for answer, question, language, expected in (
                ('You cannot walk forward safely as the bed is ahead.', 'Can I walk forward safely?', 'en',
                 'I can see a bed on the right. It may be in your way.'),
                ('Yes, it is safe to cross.', 'Is it safe to cross?', 'en',
                 "I don't see anything in the way, but I can't confirm the path is clear."),
                ('La pièce est sûre.', 'La pièce est-elle sûre ?', 'fr', "Je ne peux pas dire si c'est sûr."),
                ('نعم، يمكنك المشي بأمان.', 'هل يمكنني المشي؟', 'ar', 'لا أرى شيئًا يعيق الطريق، لكن لا يمكنني التأكد من أنه خالٍ.'),
                ('The table is about 3 feet away.', 'How far is the table?', 'en', "I can't tell how far away it is."),
                ('Le canapé est à gauche.', 'À quelle distance est le canapé ?', 'fr', 'Je ne peux pas savoir à quelle distance c’est. Le canapé est à gauche.')):
            live = self.LIVE if 'bed' in answer else None
            self.assertEqual(guard(answer, question, language, live), (expected, True), answer)

    def test_guard_keeps_refusals_and_ordinary_answers(self):
        for answer, question in (('I cannot judge safety from this image.', 'Is it safe?'),
                                 ('Yes, the door is open.', 'Is the door open?'),
                                 ('The distance is unknown; it fills much of the view.', 'How far is the couch?')):
            self.assertEqual(guard(answer, question, 'en'), (answer, False))


class WorkerAwarenessTests(unittest.TestCase):
    def worker(self, detector):
        worker = SessionWorker.__new__(SessionWorker)
        worker.detector, worker.awareness, worker.alerts, worker.alert_audio = detector, {}, {}, {}
        worker.clock = lambda: 100.0
        worker.authorize = MagicMock()
        worker.synthesizer = MagicMock()
        worker.synthesizer.synthesize.return_value = (b'RIFF wav', 'ar_JO-kareem-medium')
        return worker

    def test_observe_reports_alerts_and_live_objects_for_this_frame_only(self):
        detector = MagicMock(); detector.predict.return_value = [CHAIR, det('tv', 0.4, 0.1, 0.6, 0.3)]
        worker, frame = self.worker(detector), MagicMock(shape=(H, W, 3))
        usable = {'usable': True, 'issue': None}
        worker.observe('s', {'language': 'ar'}, frame, 98.0, usable, 'forward')
        result, objects = worker.observe('s', {'language': 'ar'}, frame, 98.5, usable, 'forward')
        self.assertEqual(result['alerts'][0]['text'], 'انتبه، يوجد كرسي أمامك مباشرة.')
        self.assertEqual([o['label'] for o in objects], ['chair', 'tv'])
        self.assertEqual([o['obstacle_class'] for o in objects], [True, False])
        blurred, none = worker.observe('s', {'language': 'ar'}, frame, 99.0, {'usable': False, 'issue': 'blur'}, 'forward')
        self.assertEqual((blurred['status'], none), ('unavailable', None))

    def test_no_detector_means_awareness_unavailable(self):
        result, objects = self.worker(None).observe('s', {'language': 'en'}, MagicMock(), 1.0, {'usable': True, 'issue': None}, 'unknown')
        self.assertEqual((result['status'], result['reason'], objects), ('unavailable', 'no_detector', None))

    def test_alert_speech_only_for_recent_server_alerts_and_cached(self):
        worker = self.worker(None)
        worker.alerts['s'] = {4: {'text': 'انتبه، يوجد كرسي أمامك مباشرة.', 'language': 'ar', 'at': 95.0}, 1: {'text': 'old', 'language': 'en', 'at': 50.0}}
        self.assertEqual(worker.speech('s', 't', None, 4), (b'RIFF wav', 'ar_JO-kareem-medium'))
        worker.speech('s', 't', None, 4)
        worker.synthesizer.synthesize.assert_called_once_with('انتبه، يوجد كرسي أمامك مباشرة.', 'ar')
        for missing in (1, 9):  # expired, or never issued to this session
            with self.assertRaises(HTTPException) as caught:
                worker.speech('s', 't', None, missing)
            self.assertEqual(caught.exception.status_code, 404)
        with self.assertRaises(HTTPException):
            worker.speech('other-session', 't', None, 4)


if __name__ == '__main__':
    unittest.main()


class DeliveryTests(unittest.TestCase):
    def test_several_new_obstacles_are_spoken_one_at_a_time_and_none_is_lost(self):
        tracker = ForwardTracker()
        # (The plant stands in front of the table, not over it: a plant over the table would be "on furniture".)
        scene = [det('couch', 0.55, 0.5, 0.95, 0.98), det('dining table', 0.30, 0.55, 0.50, 0.95), det('potted plant', 0.28, 0.5, 0.42, 0.97)]
        texts = [[a['text'] for a in tracker.update(scene, W, H, 0.5 * i)['alerts']] for i in range(16)]
        spoken = [0.5 * i for i, t in enumerate(texts) if t]
        self.assertTrue(all(len(t) <= 1 for t in texts))               # never a burst in one frame
        self.assertTrue(all(b - a >= WARNING_GAP for a, b in zip(spoken, spoken[1:])), spoken)
        self.assertEqual(len(set(sum(texts, []))), 3)                   # nothing marked announced unless sent

    def test_identical_sentences_in_one_frame_are_merged(self):
        tracker = ForwardTracker()
        two_chairs = [det('chair', 0.42, 0.5, 0.50, 0.95), det('chair', 0.51, 0.5, 0.58, 0.95)]
        alerts = [a['text'] for i in range(4) for a in tracker.update(two_chairs, W, H, 0.5 * i)['alerts']]
        self.assertEqual(alerts, ["Careful, there's a chair directly ahead."])


class BackgroundOcrTests(unittest.TestCase):
    def worker(self):
        from concurrent.futures import Future
        worker = SessionWorker.__new__(SessionWorker)
        worker.db = MagicMock(); worker.pipelines = {'s': object()}
        updates = []
        def execute(sql, params=None):
            updates.append(params)
            cursor = MagicMock(); cursor.rowcount = 0 if params and params[1] == 99 else 1
            return cursor
        worker.db.connection.execute.side_effect = execute
        worker.db.connection.transaction.return_value.__enter__ = lambda *a: None
        worker.db.connection.transaction.return_value.__exit__ = lambda *a: False
        def future(value=None, error=None, done=True):
            f = Future()
            if done:
                f.set_exception(error) if error else f.set_result(value)
            return f
        return worker, updates, future

    def test_finished_ocr_is_applied_to_its_own_frame_and_others_wait_or_are_skipped(self):
        worker, updates, future = self.worker()
        pending = future(done=False)
        worker.ocr_pending = [('s', 7, future(('ROOM 204', {'lines': []}))), ('s', 8, pending),
                              ('gone', 9, future(('EXIT', {}))), ('s', 99, future(('pruned', {}))),
                              ('s', 10, future(error=RuntimeError('private details')))]
        worker.drain_ocr()
        self.assertEqual(updates, [('ROOM 204', 7, 's'), ('pruned', 99, 's')])
        worker.db.save_evidence.assert_called_once_with(7, {'lines': []})   # pruned frame 99 gets no evidence
        self.assertEqual([item[1] for item in worker.ocr_pending], [8])       # unfinished stays pending


class ReidentificationTests(unittest.TestCase):
    def test_object_that_moved_during_a_camera_pan_is_not_announced_again(self):
        tracker = ForwardTracker()
        before, after = det('couch', 0.55, 0.5, 0.95, 0.98), det('couch', 0.40, 0.5, 0.80, 0.98)   # shifted by 0.15
        frames = [[before]] * 2 + [[]] * 6 + [[after]] * 3
        self.assertEqual(sum(len(r['alerts']) for r in (tracker.update(f, W, H, 0.5 * i) for i, f in enumerate(frames))), 1)

    def test_french_plural_and_warm_up_language_phrases(self):
        self.assertEqual(phrase('toilet', 'center', 'fr', False, closer=True), 'Attention, vous vous rapprochez des toilettes.')


class Pose:
    """Pose-model person: pixel box plus 17 COCO keypoints (x, y, confidence)."""
    def __init__(self, box, visible):
        import numpy as np
        self.box = [box[0] * W, box[1] * H, box[2] * W, box[3] * H]
        self.keypoints = np.zeros((17, 3))
        for index in visible:
            self.keypoints[index] = (self.box[0] + 5, self.box[1] + 5, 0.9)


BODY = (0, 1, 2, 5, 6, 11, 12)   # face, shoulders, hips
ARM = (7, 9)                     # elbow + wrist only: a hand held near the camera


class VerificationTests(unittest.TestCase):
    def run_frames(self, frames, poses, motion=None, step=0.5):
        tracker = ForwardTracker()
        return [tracker.update(d, W, H, i * step, poses=poses, motion=motion) for i, d in enumerate(frames)]

    def texts(self, results):
        return [a['text'] for r in results for a in r['alerts']]

    def test_person_is_named_only_with_a_body_structure(self):
        person = det('person', 0.42, 0.30, 0.58, 0.95, 0.45)
        verified = self.run_frames([[person]] * 3, [Pose((0.42, 0.30, 0.58, 0.95), BODY)])
        self.assertEqual(self.texts(verified), ["Careful, there's a person directly ahead."])
        for poses in ([], [Pose((0.42, 0.30, 0.58, 0.95), ARM)]):
            results = self.run_frames([[person]] * 3, poses)
            self.assertEqual(self.texts(results), [])
            self.assertEqual(results[-1]['candidates'][0]['decision'], 'person_not_verified')

    def test_object_held_near_the_camera_is_never_a_person_or_approaching(self):
        # The reported failure: an object held close to the camera labelled "person" and growing.
        frames = [[det('person', 0.25, 0.15, 0.75, 0.99, 0.5 + 0.05 * i)] for i in range(2)] + \
                 [[det('person', 0.15, 0.05, 0.85, 1.0, 0.6)]] * 3
        results = self.run_frames(frames, [Pose((0.2, 0.1, 0.8, 1.0), ARM)], motion=STEADY)
        texts = self.texts(results)
        self.assertEqual(texts, ['Careful, something is very close ahead.'])
        self.assertFalse(any('person' in t or 'closer' in t for t in texts))
        self.assertEqual(results[1]['alerts'][0]['kind'], 'near_field')

    def test_near_field_wording_in_three_languages(self):
        for language, text in (('fr', 'Attention, quelque chose est tout près devant vous.'),
                               ('ar', 'انتبه، يوجد شيء قريب جدًا أمامك.')):
            tracker = ForwardTracker()
            frame = [det('chair', 0.05, 0.05, 0.95, 0.99)]
            alerts = [a['text'] for i in range(3) for a in tracker.update(frame, W, H, i * 0.5, language=language)['alerts']]
            self.assertEqual(alerts, [text])

    def test_growth_is_not_interpreted_while_the_camera_shakes_or_the_box_is_cut_off(self):
        shaking = {**STEADY, 'shift': 0.09}
        frames = [[det('chair', 0.42, 0.50, 0.56, 0.90)]] * 2 + [[det('chair', 0.36, 0.30, 0.62, 0.98)]] * 3
        results = self.run_frames(frames, None, motion=shaking)
        self.assertEqual(len(self.texts(results)), 1)
        self.assertEqual(results[-1]['candidates'][0]['growth'], 'not_interpreted_camera_moving_or_unknown')
        cut = [[det('chair', 0.30, 0.50, 0.56, 0.90)]] * 2 + [[det('chair', 0.0, 0.30, 0.62, 0.98)]] * 3
        results = self.run_frames(cut, None, motion=STEADY)
        self.assertEqual(len(self.texts(results)), 1)
        self.assertEqual(results[-1]['candidates'][0]['growth'], 'not_interpreted_box_cut_off')

    def test_camera_pan_is_followed_without_a_second_warning(self):
        tracker = ForwardTracker()
        pan = {**STEADY, 'dx': -0.12, 'shift': 0.12}
        texts = []
        for i, x in enumerate((0.55, 0.55, 0.43, 0.31)):
            result = tracker.update([det('couch', x, 0.5, x + 0.3, 0.98)], W, H, i * 0.5,
                                    motion=STEADY if i < 2 else pan)
            texts += [a['text'] for a in result['alerts']]
        self.assertEqual(len(texts), 1)


class NearFieldTests(unittest.TestCase):
    def test_something_very_close_is_one_state_not_repeated_while_it_persists(self):
        tracker = ForwardTracker()
        boxes = [(0.2, 0.1, 0.8, 0.95), (0.05, 0.0, 0.95, 1.0), (0.3, 0.2, 0.9, 1.0), (0.0, 0.0, 0.7, 1.0)] * 3
        texts = [a['text'] for i, b in enumerate(boxes)
                 for a in tracker.update([det('person', *b, 0.5)], W, H, i * 0.5, poses=[])['alerts']]
        self.assertEqual(texts, ['Careful, something is very close ahead.'])
        # After the view has been clear for longer than the cooldown, a new close-up is announced again.
        for i in range(20):
            tracker.update([], W, H, 6.0 + i * 0.5, poses=[])
        again = [a['text'] for i in range(3) for a in tracker.update([det('chair', 0.05, 0.05, 0.95, 0.99)], W, H, 17 + i * 0.5)['alerts']]
        self.assertEqual(again, ['Careful, something is very close ahead.'])

    def test_a_verified_person_close_to_the_camera_keeps_its_name(self):
        tracker = ForwardTracker()
        box = (0.1, 0.0, 0.9, 1.0)
        texts = [a['text'] for i in range(3) for a in tracker.update([det('person', *box, 0.8)], W, H, i * 0.5,
                                                                       poses=[Pose(box, BODY)])['alerts']]
        self.assertEqual(texts, ["Careful, there's a person directly ahead."])


class SceneCutTests(unittest.TestCase):
    def test_a_larger_box_after_a_cut_is_not_getting_closer(self):
        tracker = ForwardTracker()
        small, large = det('chair', 0.42, 0.45, 0.56, 0.80), det('chair', 0.36, 0.30, 0.62, 0.98)
        cut = {'reliable': False, 'reason': 'inconsistent_motion'}
        frames = [([small], STEADY), ([small], STEADY), ([large], cut), ([large], STEADY), ([large], STEADY), ([large], STEADY)]
        texts = [a['text'] for i, (d, m) in enumerate(frames) for a in tracker.update(d, W, H, i * 0.5, motion=m)['alerts']]
        self.assertFalse(any('closer' in t for t in texts))


class HazardRiskTests(unittest.TestCase):
    """Layer B/C (2026-11-22): seeing an object is not a reason to speak (docs/evaluation/OBSTACLE_AWARENESS.md §9)."""
    TABLE = det('dining table', 0.30, 0.50, 0.70, 0.80)

    def feed(self, frames, forward=True, motion=None, namer=None, step=0.5, floor=True):
        tracker = AwarenessTracker()
        check = lambda box: floor                               # the segmented-floor check (doors.floor_under)
        return [tracker.update(f, W, H, i * step, forward=forward, motion=motion, namer=namer, floor_check=check)
                for i, f in enumerate(frames)]

    def texts(self, results):
        return [a['text'] for r in results for a in r['alerts']]

    def test_bag_on_the_floor_near_is_announced_but_a_bag_on_a_table_is_not(self):
        bag = det('handbag', 0.44, 0.78, 0.58, 0.97)
        self.assertEqual(self.texts(self.feed([[bag]] * 3)), ["Careful, there's a bag on the floor ahead."])
        # No floor surface segmented at its base: still a warning, but never "on the floor" from the label alone.
        self.assertEqual(self.texts(self.feed([[bag]] * 3, floor=False)), ["Careful, there's a bag directly ahead."])
        on_table = det('handbag', 0.44, 0.38, 0.56, 0.62)     # its base lies on the table top
        results = self.feed([[on_table, self.TABLE]] * 3)
        self.assertEqual(self.texts(results), [])
        bag_entry = next(c for c in results[-1]['candidates'] if c['label'] == 'handbag')
        self.assertTrue(bag_entry['on_surface'])

    def test_far_or_raised_objects_and_background_people_stay_quiet(self):
        far_chair = det('chair', 0.42, 0.30, 0.58, 0.60)       # floor contact high in the view
        person = det('person', 0.45, 0.20, 0.55, 0.62)
        results = self.feed([[far_chair, person]] * 4)
        self.assertEqual(self.texts(results), [])
        self.assertEqual({c['risk_reason'] for c in results[-1]['candidates'] if 'risk_reason' in c}, {'far'})

    def test_watched_object_is_announced_once_when_it_becomes_near(self):
        mid = det('chair', 0.42, 0.50, 0.58, 0.80)
        near = det('chair', 0.40, 0.55, 0.60, 0.93)
        results = self.feed([[mid]] * 3 + [[near]] * 4)
        self.assertEqual([c['decision'] for c in (r['candidates'][0] for r in results[1:3])], ['watching', 'watching'])
        self.assertEqual(self.texts(results), ["Careful, there's a chair directly ahead."])   # once, on escalation

    def test_approach_needs_growth_and_a_falling_floor_contact_with_a_steady_camera(self):
        steady = {'reliable': True, 'shift': 0.0, 'dx': 0.0, 'dy': 0.0, 'scale': 1.02, 'rotation_deg': 0.0}
        approach = [[det('suitcase', 0.45, 0.50, 0.55, 0.70)], [det('suitcase', 0.44, 0.52, 0.56, 0.74)],
                    [det('suitcase', 0.43, 0.53, 0.57, 0.76)], [det('suitcase', 0.42, 0.54, 0.58, 0.79)],
                    [det('suitcase', 0.41, 0.55, 0.59, 0.82)]]
        results = self.feed(approach, motion=steady)
        self.assertEqual(self.texts(results), ["Careful, there's a suitcase on the floor ahead."])
        self.assertEqual(results[-1]['alerts'][0]['reason'] if results[-1]['alerts'] else
                         next(a['reason'] for r in results for a in r['alerts']), 'approaching')
        # Same growth while the camera turns or shakes is not approach evidence.
        self.assertEqual(self.texts(self.feed(approach, motion={**steady, 'shift': 0.09})), [])

    def test_looming_names_a_wall_only_with_a_forward_camera_and_consistent_expansion(self):
        expanding = {'reliable': True, 'shift': 0.01, 'dx': 0.0, 'dy': 0.0, 'scale': 1.25, 'rotation_deg': 0.0}
        calls = []
        def namer():
            calls.append(1); return 'wall'
        results = self.feed([[]] * 5, motion=expanding, namer=namer, step=0.4)
        self.assertEqual(self.texts(results), ["Careful, there's a wall ahead."])
        self.assertEqual(len(calls), 1)                        # the door/wall detector runs only when needed
        self.assertAlmostEqual(results[3]['looming']['ttc'], 0.4 / 0.2231, places=1)   # 0.4 s / ln(1.25)
        self.assertEqual(self.texts(self.feed([[]] * 5, motion=expanding, forward=False)), [])
        slow = {**expanding, 'scale': 1.05}                     # time to contact ~8 s: not yet relevant
        self.assertEqual(self.texts(self.feed([[]] * 6, motion=slow, step=0.4)), [])
        turning = {**expanding, 'shift': 0.12}
        self.assertEqual(self.texts(self.feed([[]] * 6, motion=turning, step=0.4)), [])
        self.assertEqual(self.texts(self.feed([[]] * 5, motion=expanding, step=0.4)), ['Careful, something is close ahead.'])

    def test_near_objects_beside_the_walking_corridor_stay_quiet(self):
        beside = det('chair', 0.60, 0.55, 0.85, 0.98)          # at the bottom edge, mostly right of the corridor
        results = self.feed([[beside]] * 3)
        self.assertEqual(self.texts(results), [])
        self.assertEqual(results[-1]['candidates'][0]['risk_reason'], 'beside_path')

    def test_looming_survives_one_unmeasurable_frame_but_not_a_pan(self):
        expanding = {'reliable': True, 'shift': 0.01, 'dx': 0.0, 'dy': 0.0, 'scale': 1.25, 'rotation_deg': 0.0}
        lost = {'reliable': False, 'reason': 'tracking_lost'}
        panning = {**expanding, 'shift': 0.12}
        tracker = AwarenessTracker()
        motions = [expanding, expanding, expanding, lost, expanding]   # the first frame has no interval
        texts = [a['text'] for i, m in enumerate(motions) for a in tracker.update([], W, H, i * 0.4, forward=True, motion=m)['alerts']]
        self.assertEqual(texts, ['Careful, something is close ahead.'])
        tracker = AwarenessTracker()
        motions = [expanding, expanding, expanding, panning, expanding]
        self.assertEqual([a for i, m in enumerate(motions) for a in tracker.update([], W, H, i * 0.4, forward=True, motion=m)['alerts']], [])


class StableCameraTests(unittest.TestCase):
    """2026-11-23 iPhone test: blurred walking frames were skipped (no named warnings) and announced as "blurry"."""

    def test_a_chair_seen_in_blurred_walking_frames_is_still_warned_about(self):
        tracker = ForwardTracker()
        results = [tracker.update([CHAIR], W, H, i * 0.4, degraded='motion_blur') for i in range(3)]
        self.assertEqual([len(r['alerts']) for r in results], [0, 1, 0])      # same two-frame confirmation
        self.assertEqual(results[1]['alerts'][0]['text'], "Careful, there's a chair directly ahead.")
        self.assertEqual((results[0]['status'], results[0]['degraded'], results[-1]['stats']['degraded']), ('active', 'motion_blur', 3))

    def test_only_a_view_that_stays_poor_is_reported_as_limited(self):
        walking = AwarenessTracker()
        # Ten seconds of walking: motion blur on most frames is normal and never "limited".
        self.assertTrue(all(walking.view_limited(i * 0.4, 'motion_blur') is None for i in range(25)))
        flicker = AwarenessTracker()
        # Severe blur with a clear frame every second: not sustained.
        self.assertTrue(all(flicker.view_limited(i * 0.4, None if i % 3 == 2 else 'blur') is None for i in range(25)))
        smudged = AwarenessTracker()
        verdicts = [smudged.view_limited(i * 0.4, 'blur') for i in range(15)]
        self.assertIsNone(verdicts[5])                                       # 2 s: not yet
        self.assertEqual(verdicts[11], 'blur')                               # 4.4 s of severe blur: reported
        dark = AwarenessTracker()
        self.assertEqual([dark.unusable(i * 0.4, 'dark')['limited'] for i in range(12)][-1], 'dark')


class PortraitGeometryTests(unittest.TestCase):
    """2026-11-23: the phone is held upright (portrait). Position rules were tuned on landscape views."""

    def test_a_chair_about_one_and_a_half_metres_ahead_is_near_in_portrait_too(self):
        from backend.integration.awareness import view_factor
        from backend.integration.spatial import proximity_level
        PW, PH = 540, 960
        # Chest height 1.3 m, 15 degrees down, 1.5 m away: landscape contact ~off the bottom, portrait ~0.85.
        chair = Detection('chair', 0.8, [0.36 * PW, 0.62 * PH, 0.64 * PW, 0.85 * PH])
        self.assertAlmostEqual(view_factor(PW, PH), 16 / 9)
        tracker = ForwardTracker()
        results = [tracker.update([chair], PW, PH, i * 0.4) for i in range(2)]
        self.assertEqual(results[1]['alerts'][0]['text'], "Careful, there's a chair directly ahead.")
        box = (0.36, 0.62, 0.64, 0.85)
        self.assertEqual(proximity_level(box, True, 'chair', view_factor(PW, PH))[0], 'near')
        self.assertEqual(proximity_level(box, True, 'chair')[0], 'fairly_close')      # the old landscape reading

    def test_landscape_frames_are_unchanged_and_portrait_thirds_cover_the_same_angles(self):
        from backend.integration.awareness import direction, view_factor
        self.assertEqual(view_factor(1280, 720), 1.0)
        box = (0.22, 0.5, 0.36, 0.9)                     # left third of a portrait frame: ~0.37 in landscape angles
        self.assertEqual(direction(box), 'left')
        self.assertEqual(direction(box, 16 / 9), 'left')
        self.assertEqual(direction((0.34, 0.5, 0.48, 0.9), 16 / 9), 'center')
