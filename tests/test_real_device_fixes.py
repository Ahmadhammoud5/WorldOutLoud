"""Fixes for the 2026-11-23 physical iPhone failures: plain walls, bottle-label memory, moving-camera diagnostics.

Mocked models and generated images only. Real-photo and replay results: tools/integration/evaluate_plain_surfaces.py,
tools/integration/score_motion_replay.py, tools/integration/e2e_bottle_memory.py (data/audit, ignored).
"""
import time
import unittest
from types import SimpleNamespace

import cv2
import numpy as np

from backend.integration.awareness import AwarenessTracker, PLAIN_REARM
from backend.integration.memory import rank_events
from backend.integration.service import SessionWorker, read_region
from backend.integration.surface import analyse, heading
from backend.mira.detectors import Detection


def wall(width=540, height=960, top=200, bottom=160):
    """A plain wall close up: smooth light fall-off from top to bottom, vignetting and sensor noise."""
    y = np.linspace(0, 1, height)[:, None]
    x = np.linspace(-1, 1, width)[None, :]
    level = top + (bottom - top) * y - 18 * x * x
    noise = np.random.default_rng(1).normal(0, 2.0, (height, width))
    gray = np.clip(level + noise, 0, 255).astype(np.uint8)
    return cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)


def room(width=540, height=960):
    """A textured scene: furniture-like blocks, edges and a floor line."""
    image = np.full((height, width, 3), 150, np.uint8)
    rng = np.random.default_rng(3)
    for _ in range(40):
        x, y = int(rng.integers(0, width - 60)), int(rng.integers(0, height - 60))
        image[y:y + int(rng.integers(20, 120)), x:x + int(rng.integers(20, 120))] = rng.integers(20, 235, 3)
    image[int(height * 0.7):, :] = (90, 100, 110)
    return image


class PlainViewAnalysisTests(unittest.TestCase):
    def test_a_close_plain_wall_with_light_fall_off_is_plain_not_blur(self):
        self.assertEqual(analyse(wall())['view'], 'plain')

    def test_a_textured_scene_even_heavily_blurred_is_not_plain(self):
        self.assertIsNone(analyse(room())['view'])
        self.assertIsNone(analyse(cv2.GaussianBlur(room(), (0, 0), 6))['view'])

    def test_overexposure_is_reported_as_such(self):
        dazzled = np.clip(room().astype(np.float32) * 4, 0, 255).astype(np.uint8)
        self.assertEqual(analyse(dazzled)['view'], 'overexposed')

    def test_a_wall_with_a_door_frame_is_not_one_plain_surface(self):
        image = wall()
        image[:, 250:262] = 60          # a dark door frame edge down the middle
        self.assertIsNone(analyse(image)['view'])

    def test_heading_from_camera_elevation(self):
        self.assertEqual(heading(5.0), 'level')
        self.assertEqual(heading(60.0), 'up')
        self.assertEqual(heading(-70.0), 'down')
        self.assertIsNone(heading(None))


class PlainSurfaceWarningTests(unittest.TestCase):
    plain = {'view': 'plain'}

    def run_frames(self, tracker, views, pitch=None, moving=None, forward=True, start=100.0, step=0.4):
        alerts, states = [], []
        for i, view in enumerate(views):
            found, state = tracker.plain_surface(start + i * step, view, pitch=pitch, moving=moving, forward=forward)
            alerts += found; states.append(state)
        return alerts, states

    def test_level_camera_warns_once_after_two_plain_frames(self):
        tracker = AwarenessTracker()
        alerts, states = self.run_frames(tracker, [{'view': None}] + [self.plain] * 8, pitch=3.0)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]['kind'], 'plain_surface')
        self.assertIn('may be directly ahead', alerts[0]['text'])
        self.assertEqual(states[2], 'plain_warned')        # second plain frame
        self.assertEqual(states[-1], 'plain_already_warned')

    def test_ceiling_and_floor_never_warn(self):
        for pitch in (55.0, -65.0):
            alerts, states = self.run_frames(AwarenessTracker(), [self.plain] * 6, pitch=pitch)
            self.assertEqual(alerts, [])
            self.assertTrue(all(s.startswith('plain_') for s in states))

    def test_without_tilt_a_plain_view_alone_is_not_a_warning(self):
        alerts, states = self.run_frames(AwarenessTracker(), [self.plain] * 6)
        self.assertEqual(alerts, [])
        self.assertEqual(states[-1], 'plain_no_evidence')

    def test_without_tilt_measured_expansion_or_walking_into_it_warns(self):
        tracker = AwarenessTracker()
        tracker.expanded_at = 100.0
        alerts, _ = self.run_frames(tracker, [self.plain] * 3, start=100.5)
        self.assertEqual(len(alerts), 1)
        alerts, _ = self.run_frames(AwarenessTracker(), [{'view': None}] + [self.plain] * 3, moving=True)
        self.assertEqual(len(alerts), 1)

    def test_camera_direction_unknown_gives_no_ahead_warning(self):
        alerts, states = self.run_frames(AwarenessTracker(), [self.plain] * 4, pitch=0.0, forward=False)
        self.assertEqual(alerts, [])
        self.assertEqual(states[-1], 'plain_camera_direction_unknown')

    def test_a_new_plain_situation_is_warned_again_after_a_textured_view(self):
        tracker = AwarenessTracker()
        first, _ = self.run_frames(tracker, [self.plain] * 3, pitch=0.0, start=100.0)
        later = 100.0 + 0.8 + PLAIN_REARM + 9.0     # after the textured view and the shared cooldown
        self.run_frames(tracker, [{'view': None}] * 8, pitch=0.0, start=101.0)
        again, _ = self.run_frames(tracker, [self.plain] * 3, pitch=0.0, start=later)
        self.assertEqual((len(first), len(again)), (1, 1))

    def test_sustained_plain_view_is_reported_as_plain_not_blur(self):
        tracker = AwarenessTracker()
        result = None
        for i in range(16):
            result = tracker.view_limited(100 + i * 0.4, 'plain')
        self.assertEqual(result, 'plain')


class FakeExtractor:
    language = 'en'

    def __init__(self):
        self.shapes = []

    def extract_text(self, image):
        self.shapes.append(image.shape)
        h, w = image.shape[:2]
        return [SimpleNamespace(text='NATURAL MINERAL WATER', confidence=0.97,
                                coordinates=((0.1 * w, 0.4 * h), (0.9 * w, 0.4 * h), (0.9 * w, 0.5 * h), (0.1 * w, 0.5 * h)))]


class ObjectReadingTests(unittest.TestCase):
    def test_a_bottle_region_is_read_enlarged_and_mapped_back_to_the_frame(self):
        extractor = FakeExtractor()
        image = np.zeros((960, 540, 3), np.uint8)
        lines = read_region(extractor, image, (200, 300, 320, 600))   # 120x300 px bottle
        self.assertEqual(extractor.shapes[0][:2], (750, 300))         # enlarged 2.5x (capped)
        xs = [p[0] for p in lines[0].coordinates]; ys = [p[1] for p in lines[0].coordinates]
        self.assertTrue(200 <= min(xs) and max(xs) <= 320 and 300 <= min(ys) and max(ys) <= 600)

    def test_readable_target_is_the_largest_confident_text_carrier(self):
        detections = [Detection('chair', 0.9, [0, 0, 300, 500]), Detection('bottle', 0.6, [200, 300, 320, 600]),
                      Detection('cup', 0.3, [10, 10, 200, 200]), Detection('book', 0.8, [0, 0, 20, 20])]
        target = SessionWorker.readable_target(detections, (960, 540, 3))
        self.assertEqual(target.label, 'bottle')
        self.assertIsNone(SessionWorker.readable_target([Detection('bottle', 0.9, [0, 0, 30, 40])], (960, 540, 3)))

    def test_steady_view_needs_two_similar_consecutive_views(self):
        worker = SimpleNamespace()
        steady = lambda image: SessionWorker.steady_view(worker, 's', image)
        image = room()
        self.assertFalse(steady(image))
        self.assertTrue(steady(np.clip(image.astype(np.int16) + 12, 0, 255).astype(np.uint8)))   # brighter, same view
        self.assertFalse(steady(np.roll(image, 200, axis=1)))                                     # panned away


class MemoryRoutingTests(unittest.TestCase):
    def event(self, now, carrier='bottle'):
        return {'id': 1, 'frame_id': 5, 'first_seen': now - 60, 'last_seen': now - 60, 'kind': 'product_text',
                'text': 'NATURAL MINERAL WATER 500 ml', 'confidence': 0.95, 'language': 'en', 'vector': None,
                'details': {'carrier': {'label': carrier}, 'facts': [{'type': 'quantity', 'text': '500 ml'}],
                            'door': 'unknown', 'room_numbers': []}}

    def test_label_questions_find_text_read_on_a_bottle(self):
        now = time.time()
        self.assertIsNotNone(rank_events([self.event(now)], 'What did the label say?', now)['choice'])

    def worker(self, now, objects, captured_ago=0.5, events=True):
        return SimpleNamespace(
            authorize=lambda sid, token: None, clock=lambda: now,
            current={'s': {'captured_at': now - captured_ago, 'objects': objects}},
            events=lambda sid, token: [self.event(now)] if events else [])

    def test_present_tense_object_question_uses_memory_when_the_object_left_the_view(self):
        now = time.time()
        first = lambda worker, q: SessionWorker.memory_first(worker, 's', 't', q)
        away = self.worker(now, [{'label': 'chair'}])
        for question in ('What is written on the bottle?', 'شو مكتوب عالقنينة؟', "Qu'est-ce qui est écrit sur la bouteille ?"):
            self.assertTrue(first(away, question), question)
        self.assertFalse(first(self.worker(now, [{'label': 'bottle'}]), 'What is written on the bottle?'))   # still in view
        self.assertFalse(first(self.worker(now, [], events=False), 'What is written on the bottle?'))      # nothing remembered
        self.assertFalse(first(away, 'What is in front of me?'))                                           # not about text
        self.assertTrue(first(self.worker(now, [{'label': 'bottle'}], captured_ago=10), 'What does the bottle say?'))  # stale view


if __name__ == '__main__':
    unittest.main()
