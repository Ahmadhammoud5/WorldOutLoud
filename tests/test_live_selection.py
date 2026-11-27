"""Webcam-calibrated selection and live current-view evidence (no database, no models)."""
import unittest

import cv2
import numpy as np
from fastapi import HTTPException

from backend.integration.selection import CalibratedFrameSelector, SHARPNESS_FLOOR
from backend.integration.service import CURRENT_MAX_AGE, SessionWorker
from backend.mira.processing import Config, FrameSelector


def scene(seed=3, soften=1.6):
    """A textured 1280x720 room-like scene, softened like a fixed-focus 720p webcam + JPEG."""
    rng = np.random.default_rng(seed)
    image = np.full((720, 1280, 3), 150, np.uint8)
    for _ in range(60):
        x, y = int(rng.integers(0, 1180)), int(rng.integers(0, 620))
        color = tuple(int(c) for c in rng.integers(30, 230, 3))
        cv2.rectangle(image, (x, y), (x + int(rng.integers(20, 200)), y + int(rng.integers(20, 160))), color, -1)
    cv2.putText(image, "ROOM 204", (420, 380), cv2.FONT_HERSHEY_SIMPLEX, 3, (20, 20, 20), 6)
    image = cv2.GaussianBlur(image, (0, 0), soften)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return cv2.imdecode(encoded, cv2.IMREAD_COLOR)


class CalibratedSelectionTests(unittest.TestCase):
    def test_soft_but_focused_webcam_frame_is_rejected_by_raw_threshold_and_accepted_here(self):
        frame = scene()
        # Regression for the reported live failure: Mira's absolute check calls it blur.
        self.assertEqual(FrameSelector().prepare(frame, 1.0)[1]["reason"], "blur")
        image, meta = CalibratedFrameSelector(Config(max_interval=10.0)).prepare(frame, 1.0)
        self.assertIsNotNone(image)
        self.assertEqual(meta["reason"], "new")

    def test_genuinely_blurry_and_dark_frames_are_still_rejected(self):
        selector = CalibratedFrameSelector()
        blurry = cv2.GaussianBlur(scene(), (0, 0), 6)
        image, meta = selector.prepare(blurry, 1.0)
        self.assertIsNone(image)
        self.assertEqual(meta["reason"], "blur")
        self.assertLess(selector.last_quality["sharpness"], SHARPNESS_FLOOR)
        dark = (scene() * 0.05).astype(np.uint8)
        self.assertEqual(CalibratedFrameSelector().prepare(dark, 1.0)[1]["reason"], "dark")

    def test_sudden_motion_blur_is_rejected_relative_to_this_stream(self):
        selector = CalibratedFrameSelector()
        # The same scene streamed (a different scene now starts a fresh baseline instead).
        for second in range(1, 6):
            selector.prepare(scene(3, soften=0.8), float(second))
        # 7 px diagonal motion: above the absolute floor, far below this stream's norm.
        moving = cv2.filter2D(scene(3, soften=0.8), -1, np.eye(7, dtype=np.float32) / 7)
        quality = selector.quality(moving, 6.0)
        self.assertGreater(quality["sharpness"], SHARPNESS_FLOOR)
        self.assertEqual(quality["issue"], "motion_blur")

    def test_miras_duplicate_policy_and_standalone_defaults_are_unchanged(self):
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        frame = scene()
        image, meta = selector.prepare(frame, 1.0)
        selector.commit(1.0, meta)
        self.assertEqual(selector.prepare(frame, 2.5)[1]["reason"], "duplicate")
        self.assertTrue(selector.last_quality["usable"])  # still valid current evidence
        self.assertEqual(selector.prepare(frame, 12.0)[1]["reason"], "heartbeat")
        self.assertEqual(Config().blur_threshold, 65.0)


def door_plate(text, background=200):
    """Generated same-template door plate filling most of the frame (no real media)."""
    frame = np.full((540, 960, 3), background, np.uint8)
    cv2.rectangle(frame, (60, 150), (900, 390), (255, 255, 255), -1)
    cv2.rectangle(frame, (60, 150), (900, 390), (0, 0, 0), 6)
    cv2.putText(frame, text, (110, 300), cv2.FONT_HERSHEY_SIMPLEX, 3.0, (0, 0, 0), 8, cv2.LINE_AA)
    return cv2.imdecode(cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])[1], cv2.IMREAD_COLOR)


class SameLayoutSignTests(unittest.TestCase):
    def store(self, selector, frame, seconds):
        image, meta = selector.prepare(frame, seconds)
        if image is not None:
            selector.commit(seconds, meta)
        return meta["reason"]

    def test_mira_alone_treats_a_different_room_number_as_duplicate(self):
        selector = FrameSelector(Config(blur_threshold=0.0, max_interval=10.0))
        image, meta = selector.prepare(door_plate("ROOM 101"), 0.0); selector.commit(0.0, meta)
        self.assertEqual(selector.prepare(door_plate("ROOM 204"), 2.0)[1]["reason"], "duplicate")

    def test_different_room_number_on_the_same_plate_is_stored(self):
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        self.assertEqual(self.store(selector, door_plate("ROOM 101"), 0.0), "new")
        self.assertEqual(self.store(selector, door_plate("ROOM 204"), 2.0), "new")
        self.assertEqual(self.store(selector, door_plate("ROOM 204"), 3.5), "duplicate")

    def test_same_sign_with_jitter_brightness_and_reencoding_stays_duplicate(self):
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        base = door_plate("ROOM 204")
        self.assertEqual(self.store(selector, base, 0.0), "new")
        shifted = cv2.warpAffine(base, np.float32([[1, 0, 2], [0, 1, 1]]), (960, 540), borderMode=cv2.BORDER_REPLICATE)
        brighter = cv2.convertScaleAbs(base, alpha=1.02, beta=5)  # within Mira's own duplicate tolerance
        reencoded = cv2.imdecode(cv2.imencode(".jpg", base, [cv2.IMWRITE_JPEG_QUALITY, 60])[1], cv2.IMREAD_COLOR)
        for offset, frame in enumerate((shifted, brighter, reencoded), 1):
            self.assertEqual(self.store(selector, frame, 1.5 * offset), "duplicate")


class FakeDatabase:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def search(self, **_):
        return self.rows


def worker(now, rows=()):
    value = SessionWorker.__new__(SessionWorker)
    value.clock = lambda: now
    value.current, value.latest = {}, {}
    value.db = FakeDatabase(rows)
    value.authorize = lambda sid, token: {}
    return value


class CurrentEvidenceTests(unittest.TestCase):
    def test_fresh_live_frame_is_used_without_memory_storage(self):
        live = worker(100.0)
        live.current["s"] = {"image": b"jpeg", "sequence": 7, "captured_at": 98.5,
                             "sampled_at": "t", "frame_id": None}
        frame, frame_id, sampled_at, provenance = live.select("s", "t", "current", None)
        self.assertEqual((frame.image, frame_id, sampled_at), (b"jpeg", None, "t"))
        self.assertEqual(provenance, {"source": "live", "sequence": 7, "age_seconds": 1.5, "perception": None, "live_objects": None, "facing": "unknown", "prepared": False, "pin": "none"})

    def test_stored_live_frame_carries_only_its_own_detections_and_text(self):
        row = {"id": 4, "objects": [{"label": "chair", "confidence": .8}], "ocr_text": "Room 204", "detector": "yolo26n"}
        live = worker(100.0, [row])
        live.current["s"] = {"image": b"jpeg", "sequence": 7, "captured_at": 99.0, "sampled_at": "t", "frame_id": 4}
        provenance = live.select("s", "t", "current", None)[3]
        self.assertEqual(provenance["perception"]["objects"], [{"label": "chair", "confidence": .8}])
        self.assertEqual(provenance["perception"]["ocr_text"], "Room 204")

    def test_stale_or_rejected_frames_are_never_current_evidence(self):
        stale = worker(100.0)
        stale.current["s"] = {"image": b"old", "sequence": 1, "captured_at": 100.0 - CURRENT_MAX_AGE - .1,
                              "sampled_at": "t", "frame_id": 3}
        with self.assertRaises(HTTPException) as caught:
            stale.select("s", "t", "current", None)
        self.assertEqual(caught.exception.status_code, 404)
        blurry = worker(100.0)
        blurry.latest["s"] = {"received_epoch": 99.5, "issue": "blur"}
        with self.assertRaises(HTTPException) as caught:
            blurry.select("s", "t", "current", None)
        self.assertIn("too blurry", caught.exception.detail)

    def test_freshness_is_judged_when_the_question_arrived_and_only_for_that_question(self):
        # Measured 2026-11-23: after a language switch the worker was busy loading models and frames queued
        # behind the question, so the view the user asked about aged past 3 s ("no usable camera frame").
        clock = {"now": 100.0}
        live = worker(0.0)
        live.clock = lambda: clock["now"]
        live.current["s"] = {"image": b"jpeg", "sequence": 7, "captured_at": 99.0, "sampled_at": "t", "frame_id": None}
        live.question_arrived("s")
        clock["now"] = 106.0                                   # transcription and model loading took 6 s
        frame = live.select("s", "t", "current", None, False, True)[0]
        self.assertEqual(frame.image, b"jpeg")
        with self.assertRaises(HTTPException):                 # any other caller keeps the strict 3 s rule
            live.select("s", "t", "current", None)
        clock["now"] = 100.0 + 31.0                            # and the anchor expires
        with self.assertRaises(HTTPException):
            live.select("s", "t", "current", None, False, True)


if __name__ == "__main__":
    unittest.main()


class SceneChangeBaselineTests(unittest.TestCase):
    def test_turning_to_a_plainer_scene_is_not_motion_blur_but_real_blur_still_is(self):
        rng = np.random.default_rng(3)
        detailed = cv2.resize(rng.integers(0, 256, (90, 160, 3), dtype=np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST)
        plain = np.full((720, 1280, 3), 150, np.uint8)
        cv2.rectangle(plain, (500, 300), (900, 650), (60, 60, 60), -1)
        cv2.putText(plain, "EXIT", (560, 520), cv2.FONT_HERSHEY_SIMPLEX, 4, (250, 250, 250), 8)
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        for second in range(6):
            selector.prepare(detailed, float(second))
        self.assertTrue(selector.quality(plain, 6.5)["usable"])                     # new scene: fresh baseline
        for second in range(7, 13):
            selector.prepare(plain, float(second))
        blurred = cv2.filter2D(plain, -1, np.eye(31, dtype=np.float32) / 31)
        self.assertIn(selector.quality(blurred, 13.5)["issue"], ("motion_blur", "blur"))   # same scene, blurred: still rejected

    def test_stall_starts_a_new_baseline(self):
        rng = np.random.default_rng(4)
        frame = cv2.resize(rng.integers(0, 256, (90, 160, 3), dtype=np.uint8), (1280, 720), interpolation=cv2.INTER_NEAREST)
        selector = CalibratedFrameSelector(Config(max_interval=10.0))
        for second in range(6):
            selector.quality(frame, float(second))
        self.assertEqual(len(selector.history), 6)
        selector.quality(frame, 10.0)
        self.assertEqual(len(selector.history), 1)


class HeartbeatOcrTests(unittest.TestCase):
    def test_selector_reports_why_a_frame_was_kept(self):
        selector = CalibratedFrameSelector(Config(max_interval=2.0))
        frame = scene(3)
        image, meta = selector.prepare(frame, 0.0); selector.commit(0.0, meta)
        self.assertEqual(selector.last_reason, "new")
        self.assertEqual(selector.prepare(frame, 1.0)[1]["reason"], "duplicate")
        image, meta = selector.prepare(frame, 2.5)
        self.assertEqual((meta["reason"], selector.last_reason), ("heartbeat", "heartbeat"))
