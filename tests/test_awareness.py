"""Obstacle awareness, task-aware answers and the deterministic answer guard.

Synthetic detections only (no model inference); real-image results are in
tools/integration/evaluate_answers.py and verify_local --awareness.
"""
import unittest
from unittest.mock import MagicMock

from fastapi import HTTPException

from backend.integration.awareness import AwarenessTracker, STALE_GAP, in_path, phrase
from backend.integration.intent import guard, instructions, path_answer, question_intents
from backend.integration.service import SessionWorker
from backend.mira.detectors import Detection

W, H = 1280, 720


def det(label, x1, y1, x2, y2, confidence=0.8):
    return Detection(label, confidence, [x1 * W, y1 * H, x2 * W, y2 * H])


CHAIR = det('chair', 0.40, 0.45, 0.62, 0.95)


class TrackerTests(unittest.TestCase):
    def feed(self, tracker, frames, start=0.0, step=0.5, **options):
        return [tracker.update(detections, W, H, start + i * step, **options) for i, detections in enumerate(frames)]

    def test_needs_confirmation_then_warns_once(self):
        tracker = AwarenessTracker()
        results = self.feed(tracker, [[CHAIR]] * 4)
        self.assertEqual([len(r['alerts']) for r in results], [0, 1, 0, 0])
        self.assertEqual(results[1]['alerts'][0]['text'], 'Careful, a chair is in the center of the camera view.')
        self.assertEqual([r['candidates'][0]['decision'] for r in results],
                         ['confirming 1/2', 'alert', 'already_announced', 'already_announced'])

    def test_every_rejection_is_explained(self):
        frames = [[det('tv', 0.4, 0.5, 0.6, 0.9), det('chair', 0.02, 0.05, 0.15, 0.3), det('chair', 0.4, 0.5, 0.6, 0.9, 0.22)]]
        decisions = {(c['label'], c['decision']) for c in self.feed(AwarenessTracker(), frames)[0]['candidates']}
        self.assertEqual(decisions, {('tv', 'not_obstacle_class'), ('chair', 'outside_forward_area'), ('chair', 'low_confidence')})

    def test_real_webcam_confidence_range_is_accepted(self):
        # Real webcam chairs often score 0.3-0.5; the old 0.5 floor silently dropped them.
        results = self.feed(AwarenessTracker(), [[det('chair', 0.40, 0.45, 0.62, 0.95, 0.34)]] * 2)
        self.assertEqual(len(results[1]['alerts']), 1)

    def test_single_frame_flicker_never_warns(self):
        results = self.feed(AwarenessTracker(), [[CHAIR], [], [], [CHAIR], [], []])
        self.assertFalse(any(r['alerts'] for r in results))

    def test_background_classes_and_out_of_area_objects_are_ignored(self):
        frames = [[det('tv', 0.4, 0.5, 0.6, 0.9), det('chair', 0.02, 0.05, 0.15, 0.3), det('cup', 0.45, 0.7, 0.5, 0.8)]] * 4
        self.assertFalse(any(r['alerts'] or r['obstacles'] for r in self.feed(AwarenessTracker(), frames)))
        self.assertFalse(in_path((0.85, 0.1, 0.98, 0.35)))
        self.assertTrue(in_path((0.46, 0.51, 0.55, 0.74)))  # narrower central object now counts

    def test_direction_and_wording_in_three_languages(self):
        left = det('couch', 0.10, 0.5, 0.48, 0.98)
        cases = (('en', True, 'Careful, a couch is ahead on the left.'),
                 ('fr', True, 'Attention, un canapé se trouve devant, à gauche.'),
                 ('ar', False, 'انتبه، في كنبة عيسار الصورة.'),
                 ('ar', True, 'انتبه، في كنبة قدامك عاليسار.'))
        for language, forward, expected in cases:
            alert = self.feed(AwarenessTracker(), [[left]] * 2, language=language, forward=forward)[1]['alerts'][0]
            self.assertEqual((alert['text'], alert['direction']), (expected, 'left'))
            self.assertEqual(alert['facing'], 'forward' if forward else 'unknown')
        self.assertEqual(phrase('chair', 'center', 'fr', True), 'Attention, une chaise se trouve juste devant.')
        self.assertEqual(phrase('chair', 'center', 'ar', True), 'انتبه، في كرسي قدامك.')

    def test_a_new_object_of_the_same_class_is_not_suppressed(self):
        first = det('chair', 0.28, 0.5, 0.45, 0.95)
        second = det('chair', 0.62, 0.5, 0.74, 0.95)
        alerts = [a['text'] for r in self.feed(AwarenessTracker(), [[first]] * 3 + [[first, second]] * 3) for a in r['alerts']]
        self.assertEqual(alerts, ['Careful, a chair is on the left of the camera view.',
                                  'Careful, a chair is on the right of the camera view.'])

    def test_same_object_briefly_lost_is_not_announced_again(self):
        frames = [[CHAIR]] * 2 + [[]] * 6 + [[CHAIR]] * 3   # 3 s occlusion: longer than track TTL, within re-identification
        self.assertEqual(sum(len(r['alerts']) for r in self.feed(AwarenessTracker(), frames)), 1)

    def test_stale_gap_discards_old_tracks(self):
        tracker = AwarenessTracker()
        self.assertEqual(len(self.feed(tracker, [[CHAIR]] * 2)[1]['alerts']), 1)
        later = STALE_GAP + 1.5
        first_after_gap = tracker.update([CHAIR], W, H, later)
        self.assertEqual((first_after_gap['obstacles'], first_after_gap['alerts']), ([], []))  # fresh confirmation needed
        self.assertEqual(len(tracker.update([CHAIR], W, H, later + 0.5)['alerts']), 1)

    def test_unusable_frames_report_unavailable_and_age_out_tracks(self):
        tracker = AwarenessTracker()
        self.feed(tracker, [[CHAIR]] * 2)
        dark = tracker.unusable(4.0, 'dark')
        self.assertEqual((dark['status'], dark['reason'], dark['alerts']), ('unavailable', 'dark', []))
        self.assertEqual(tracker.tracks, [])

    def test_sustained_growth_warns_once_that_it_appears_closer(self):
        frames = [[det('person', 0.42, 0.35, 0.56, 0.80)]] * 2 + [[det('person', 0.36, 0.20, 0.62, 0.98)]] * 3
        alerts = [a['text'] for r in self.feed(AwarenessTracker(), frames, forward=True) for a in r['alerts']]
        self.assertEqual(alerts, ['Careful, a person is in the center ahead.', 'Careful, the person appears to be getting closer.'])
        self.assertEqual(phrase('dining table', 'center', 'ar', True, closer=True), 'انتبه، الطاولة عم تقرب على ما يبدو.')
        self.assertEqual(phrase('chair', 'center', 'fr', True, closer=True), 'Attention, la chaise semble se rapprocher.')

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
        self.assertEqual(path_answer(self.LIVE, 'en'), 'There is a bed on the right of the camera view. The path appears obstructed.')
        self.assertEqual(path_answer(self.LIVE, 'fr', forward=True), 'Il y a un lit devant vous, à droite. Le passage semble obstrué.')
        self.assertEqual(path_answer(self.LIVE, 'ar'), 'يوجد تخت في يمين الصورة. يبدو أن الطريق معاق.')
        self.assertIsNone(path_answer([self.LIVE[2]], 'en'))  # a TV is not an obstacle
        self.assertIsNone(path_answer(None, 'en'))

    def test_guard_replaces_verdicts_and_invented_distances(self):
        for answer, question, language, expected in (
                ('You cannot walk forward safely as the bed is ahead.', 'Can I walk forward safely?', 'en',
                 'There is a bed on the right of the camera view. The path appears obstructed.'),
                ('Yes, it is safe to cross.', 'Is it safe to cross?', 'en',
                 "I don't see an obstacle in the visible area, but I can't confirm the path is clear."),
                ('La pièce est sûre.', 'La pièce est-elle sûre ?', 'fr', "Je ne peux pas juger la sécurité à partir de l'image."),
                ('نعم، يمكنك المشي بأمان.', 'هل يمكنني المشي؟', 'ar', 'لا أرى عائقًا في المنطقة المرئية، لكن لا يمكنني التأكد من أن الطريق خالٍ.'),
                ('The table is about 3 feet away.', 'How far is the table?', 'en', 'The distance is unknown.'),
                ('Le canapé est à gauche.', 'À quelle distance est le canapé ?', 'fr', 'La distance est inconnue. Le canapé est à gauche.')):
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
        self.assertEqual(result['alerts'][0]['text'], 'انتبه، في كرسي قدامك.')
        self.assertEqual([o['label'] for o in objects], ['chair', 'tv'])
        self.assertEqual([o['obstacle_class'] for o in objects], [True, False])
        blurred, none = worker.observe('s', {'language': 'ar'}, frame, 99.0, {'usable': False, 'issue': 'blur'}, 'forward')
        self.assertEqual((blurred['status'], none), ('unavailable', None))

    def test_no_detector_means_awareness_unavailable(self):
        result, objects = self.worker(None).observe('s', {'language': 'en'}, MagicMock(), 1.0, {'usable': True, 'issue': None}, 'unknown')
        self.assertEqual((result['status'], result['reason'], objects), ('unavailable', 'no_detector', None))

    def test_alert_speech_only_for_recent_server_alerts_and_cached(self):
        worker = self.worker(None)
        worker.alerts['s'] = {4: {'text': 'انتبه، في كرسي قدامك.', 'language': 'ar', 'at': 95.0}, 1: {'text': 'old', 'language': 'en', 'at': 50.0}}
        self.assertEqual(worker.speech('s', 't', None, 4), (b'RIFF wav', 'ar_JO-kareem-medium'))
        worker.speech('s', 't', None, 4)
        worker.synthesizer.synthesize.assert_called_once_with('انتبه، في كرسي قدامك.', 'ar')
        for missing in (1, 9):  # expired, or never issued to this session
            with self.assertRaises(HTTPException) as caught:
                worker.speech('s', 't', None, missing)
            self.assertEqual(caught.exception.status_code, 404)
        with self.assertRaises(HTTPException):
            worker.speech('other-session', 't', None, 4)


if __name__ == '__main__':
    unittest.main()


class DeliveryTests(unittest.TestCase):
    def test_more_than_two_new_obstacles_are_all_delivered_over_successive_frames(self):
        tracker = AwarenessTracker()
        scene = [det('couch', 0.55, 0.5, 0.95, 0.98), det('dining table', 0.30, 0.55, 0.50, 0.95), det('potted plant', 0.42, 0.5, 0.58, 0.9)]
        texts = [[a['text'] for a in tracker.update(scene, W, H, 0.5 * i)['alerts']] for i in range(4)]
        self.assertEqual([len(t) for t in texts], [0, 2, 1, 0])          # nothing marked announced unless sent
        self.assertEqual(len(set(sum(texts, []))), 3)

    def test_identical_sentences_in_one_frame_are_merged(self):
        tracker = AwarenessTracker()
        two_chairs = [det('chair', 0.42, 0.5, 0.50, 0.95), det('chair', 0.51, 0.5, 0.58, 0.95)]
        alerts = [a['text'] for i in range(4) for a in tracker.update(two_chairs, W, H, 0.5 * i)['alerts']]
        self.assertEqual(alerts, ['Careful, a chair is in the center of the camera view.'])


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
        tracker = AwarenessTracker()
        before, after = det('couch', 0.55, 0.5, 0.95, 0.98), det('couch', 0.40, 0.5, 0.80, 0.98)   # shifted by 0.15
        frames = [[before]] * 2 + [[]] * 6 + [[after]] * 3
        self.assertEqual(sum(len(r['alerts']) for r in (tracker.update(f, W, H, 0.5 * i) for i, f in enumerate(frames))), 1)

    def test_french_plural_and_warm_up_language_phrases(self):
        self.assertEqual(phrase('toilet', 'center', 'fr', False, closer=True), 'Attention, les toilettes semblent se rapprocher.')
