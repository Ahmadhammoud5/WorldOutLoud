"""Face privacy: solid masking, pose heads, fail-closed ingestion, redacted copies only.

Synthetic detector outputs (no model weights). Real-image coverage is measured by
tools/integration/evaluate_privacy.py (WIDER FACE) and docs/PRIVACY.md.
"""
import base64
import json
from io import BytesIO
import unittest
from unittest.mock import MagicMock

import cv2
import numpy as np
from PIL import Image

from backend.integration import privacy
from backend.integration.privacy import FaceRedactor, Pose, PrivacyError
from backend.integration.service import SessionWorker
from backend.mira.detectors import Detection


class FakeYuNet:
    def __init__(self, faces=(), error=None):
        self.faces, self.error, self.size = faces, error, None

    def setInputSize(self, size):
        self.size = size

    def detect(self, image):
        if self.error:
            raise self.error
        rows = [[x, y, w, h] + [0.0] * 10 + [0.9] for x, y, w, h in self.faces]
        return 1, (np.array(rows, np.float32) if rows else None)


def redactor(faces=(), poses=(), error=None):
    item = FaceRedactor.__new__(FaceRedactor)
    item.yunet = FakeYuNet(faces, error)
    item.pose = MagicMock()
    item.poses = MagicMock(return_value=list(poses))
    return item


def textured(width=640, height=360):
    return np.random.default_rng(1).integers(0, 256, (height, width, 3), dtype=np.uint8)


def pose(box, head=True):
    points = np.zeros((17, 3))
    if head:
        for index, (x, y) in enumerate(((320, 100), (310, 92), (330, 92), (300, 96), (340, 96))):
            points[index] = (x, y, 0.9)
    points[5], points[6] = (290, 150, 0.9), (350, 150, 0.9)
    return Pose(box, 0.9, points)


class RedactionTests(unittest.TestCase):
    def test_face_is_solidly_masked_and_input_is_unchanged(self):
        frame = textured()
        original = frame.copy()
        result = redactor(faces=[(100, 80, 60, 70)]).redact(frame)
        self.assertTrue(np.array_equal(frame, original))
        region = result.image[80:150, 100:160]
        self.assertTrue((region == privacy.MASK_COLOUR).all())  # solid, not a cosmetic blur
        self.assertEqual(result.faces, 1)
        # Text elsewhere is untouched (OCR next to a person keeps working).
        self.assertTrue(np.array_equal(result.image[250:300, 400:600], original[250:300, 400:600]))

    def test_profile_face_found_only_by_pose_head_keypoints_is_masked(self):
        result = redactor(poses=[pose((270, 60, 370, 360))]).redact(textured(), [((270, 60, 370, 360), 0.8)])
        self.assertEqual((result.faces, result.heads), (0, 1))
        self.assertTrue((result.image[92:100, 300:340] == privacy.MASK_COLOUR).all())

    def test_small_person_without_head_keypoints_gets_a_head_band(self):
        result = redactor(poses=[]).redact(textured(), [((500, 200, 520, 260), 0.5)])
        self.assertEqual(result.bands, 1)
        self.assertTrue((result.image[200:215, 500:520] == privacy.MASK_COLOUR).all())

    def test_pose_runs_on_every_frame_even_without_a_detected_person(self):
        # Gating pose on detector persons missed a large profile face end to end.
        item = redactor()
        item.redact(textured(), [])
        item.poses.assert_called_once()

    def test_pose_head_is_not_added_when_yunet_already_masks_that_face(self):
        item = redactor(faces=[(290, 70, 70, 80)], poses=[pose((270, 60, 370, 360))])
        result = item.redact(textured(), [((270, 60, 370, 360), 0.8)])
        self.assertEqual((result.faces, result.heads), (1, 0))

    def test_detector_failure_fails_closed_without_details(self):
        with self.assertRaises(PrivacyError) as caught:
            redactor(error=RuntimeError('private detail')).redact(textured())
        self.assertEqual(str(caught.exception), 'RuntimeError')

    def test_summary_has_positions_only(self):
        summary = redactor(faces=[(100, 80, 60, 70)]).redact(textured()).summary(640, 360)
        self.assertEqual(summary['status'], 'redacted')
        self.assertTrue(all(0 <= value <= 1 for box in summary['boxes'] for value in box))


def jpeg(frame):
    data = BytesIO()
    Image.fromarray(frame[:, :, ::-1]).save(data, 'JPEG', quality=95)
    return data.getvalue()


class IngestPrivacyTests(unittest.TestCase):
    def worker(self, item):
        worker = SessionWorker.__new__(SessionWorker)
        worker.clock = lambda: 100.0
        worker.authorize = MagicMock(return_value={'last_sequence': 0, 'last_capture': 0, 'language': 'en'})
        worker.db = MagicMock()
        worker.detector = MagicMock()
        worker.detector.name = 'fixture'
        worker.detector.predict.return_value = [Detection('person', 0.9, [100, 60, 170, 300])]
        worker.redactor = item
        worker.settings = MagicMock(ocr=False)
        worker.pipelines, worker.latest, worker.current = {}, {}, {}
        worker.awareness, worker.motion, worker.alerts, worker.privacy_stats = {}, {}, {}, {}
        worker.ocr_pending = []
        worker.memory_stats = {}
        return worker

    def test_only_redacted_pixels_are_stored_previewed_and_kept_as_current(self):
        stored = {}
        worker = self.worker(redactor(faces=[(100, 80, 60, 70)]))

        class Selector:
            last_quality = {'usable': True, 'issue': None}
            def prepare(self, frame, captured_at):
                return frame, {'reason': 'new', 'blur_score': 50.0, 'brightness': 120.0, 'enhanced': False}
            def commit(self, captured_at, meta):
                pass

        class Pipeline:
            selector = Selector()
        worker.pipelines['s'] = Pipeline()
        worker.memory_stats = {}
        # No OCR in this fixture: the first candidate is saved as a keyframe through db.add.
        worker.db.add.side_effect = lambda image, *args, **kwargs: stored.setdefault('frame', image.copy()) is not None and 5
        worker.db.prune_memory.return_value = set()
        worker.db.connection.transaction.return_value.__enter__ = lambda *a: None
        worker.db.connection.transaction.return_value.__exit__ = lambda *a: False
        result = worker.ingest('s', 't', jpeg(textured()), 1, 99.5)
        self.assertEqual(result['privacy']['status'], 'redacted')
        self.assertTrue((stored['frame'][85:145, 105:155] == privacy.MASK_COLOUR).all())
        for copy in (worker.latest['s']['image'], worker.current['s']['image'], base64.b64decode(result['preview'])):
            decoded = cv2.imdecode(np.frombuffer(copy, np.uint8), cv2.IMREAD_COLOR)
            scale = decoded.shape[1] / 640
            patch = decoded[int(90 * scale):int(140 * scale), int(110 * scale):int(150 * scale)].astype(int)
            self.assertLess(np.abs(patch - privacy.MASK_COLOUR[0]).mean(), 6)  # mask survives JPEG

    def test_privacy_failure_stores_and_exposes_nothing_but_warnings_continue(self):
        worker = self.worker(redactor(error=RuntimeError('model crashed')))
        worker.pipelines['s'] = MagicMock()
        worker.latest['s'] = {'image': b'older frame'}
        worker.current['s'] = {'image': b'older frame'}
        result = worker.ingest('s', 't', jpeg(textured()), 1, 99.5)
        worker.pipelines['s'].ingest.assert_not_called()
        self.assertEqual((result['stored'], result['reason'], result['preview']), (False, 'privacy_failed', None))
        self.assertEqual(result['privacy']['refused_frames'], 1)
        self.assertNotIn('s', worker.latest)
        self.assertNotIn('s', worker.current)  # no stale frame becomes current evidence
        self.assertEqual(result['awareness']['status'], 'active')

    def test_supplied_snapshot_is_redacted_before_the_vlm(self):
        worker = self.worker(redactor(faces=[(100, 80, 60, 70)]))
        data = worker.protect_image(jpeg(textured()))
        decoded = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        self.assertLess(np.abs(decoded[90:140, 110:150].astype(int) - privacy.MASK_COLOUR[0]).mean(), 6)
        failing = self.worker(redactor(error=ValueError('x')))
        with self.assertRaises(Exception) as caught:
            failing.protect_image(jpeg(textured()))
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == '__main__':
    unittest.main()


class ParallelPathTests(unittest.TestCase):
    def test_parallel_face_detection_failure_still_fails_closed(self):
        from concurrent.futures import ThreadPoolExecutor
        worker = IngestPrivacyTests.worker(IngestPrivacyTests(), redactor(error=RuntimeError('model crashed')))
        worker.fast_pool = ThreadPoolExecutor(3)
        worker.pipelines['s'] = MagicMock()
        try:
            result = worker.ingest('s', 't', jpeg(textured()), 1, 99.5)
        finally:
            worker.fast_pool.shutdown()
        worker.pipelines['s'].ingest.assert_not_called()
        self.assertEqual((result['stored'], result['reason'], result['preview']), (False, 'privacy_failed', None))
        self.assertNotIn('s', worker.latest)

    def test_parallel_and_sequential_redaction_mask_the_same_pixels(self):
        from concurrent.futures import ThreadPoolExecutor
        frame = textured()
        item = redactor(faces=[(100, 80, 60, 70)], poses=[pose((270, 60, 370, 360))])
        sequential = item.redact(frame, [((270, 60, 370, 360), 0.8)])
        with ThreadPoolExecutor(2) as pool:
            faces, poses = pool.submit(item.faces, frame).result(), pool.submit(item.poses, frame).result()
        parallel = item.redact(frame, [((270, 60, 370, 360), 0.8)], faces=faces, poses=poses)
        self.assertTrue(np.array_equal(sequential.image, parallel.image))


class FacePrecisionTests(unittest.TestCase):
    def test_large_weak_face_without_a_person_is_not_masked_but_small_or_corroborated_is(self):
        from backend.integration.privacy import select_faces
        plate = ((300, 100, 500, 300), 0.4)          # weak, 200 px: e.g. a plate or clock
        tiny = ((10, 10, 40, 50), 0.35)              # weak, small: crowd face
        strong = ((600, 100, 700, 220), 0.9)
        self.assertEqual(select_faces([plate, tiny, strong], [], [], 1280, 720), [tiny[0], strong[0]])
        person = [((280, 80, 520, 700), 0.8)]        # a person whose head area contains it
        self.assertIn(plate[0], select_faces([plate], [], person, 1280, 720))

    def test_pose_head_needs_facial_or_body_evidence(self):
        from backend.integration.privacy import plausible_head
        single = pose((270, 60, 370, 360), head=False); single.keypoints[0] = (300, 90, 0.9); single.keypoints[5:7, 2] = 0
        self.assertFalse(plausible_head(single))
        self.assertTrue(plausible_head(pose((270, 60, 370, 360))))

    def test_diagnostics_list_rejected_candidates_without_pixels(self):
        item = redactor(faces=[(300, 100, 200, 200)])
        item.yunet.faces = [(300, 100, 200, 200)]
        # FakeYuNet returns score 0.9; force a weak score through the scored path.
        item.faces = lambda frame: [((300, 100, 500, 300), 0.4)]
        result = item.redact(textured(1280, 720))
        summary = result.summary(1280, 720)
        self.assertEqual(result.regions, [])
        self.assertEqual(summary['candidates'][0]['source'], 'yunet')
        self.assertFalse(summary['candidates'][0]['kept'])


class MaskReasonTests(unittest.TestCase):
    def test_each_masked_region_reports_detector_score_and_reason_in_box_order(self):
        item = redactor(poses=[pose((270, 60, 370, 360))])
        item.faces = lambda frame: [((600, 100, 720, 240), 0.9), ((10, 10, 40, 50), 0.35)]
        summary = item.redact(textured(1280, 720), person_boxes=[((1000, 600, 1030, 680), 0.6)]).summary(1280, 720)
        reasons = [(m['source'], m['reason']) for m in summary['masks']]
        self.assertEqual(len(summary['masks']), len(summary['boxes']))
        self.assertEqual(reasons, [('face', 'strong face score'), ('face', 'small weak face (always masked)'),
                                   ('pose_head', 'head keypoints of a pose person'),
                                   ('small_person', 'small detector person: head band')])
        self.assertEqual(summary['masks'][0]['score'], 0.9)
        self.assertNotIn('image', json.dumps(summary))


class ObjectVetoTests(unittest.TestCase):
    """A YuNet "face" inside a detected face-free object, with no person evidence, is that object."""
    FACE = ((200, 100, 260, 160), 0.75)   # strong enough to be masked on its own

    def test_face_inside_a_clock_without_a_person_is_not_masked(self):
        clock = ((180, 80, 290, 190), 'clock', 0.8)
        self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[clock]), [])

    def test_a_person_or_a_screen_keeps_the_face_masked(self):
        clock = ((180, 80, 290, 190), 'clock', 0.8)
        person = ((170, 60, 300, 360), 0.6)
        self.assertEqual(privacy.select_faces([self.FACE], [], [person], 640, 360, objects=[clock]), [self.FACE[0]])
        for label in ('tv', 'laptop', 'cell phone', 'car', 'chair', 'dining table'):
            self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[((180, 80, 290, 190), label, 0.9)]),
                             [self.FACE[0]], label)

    def test_weak_object_detections_and_partial_overlap_do_not_veto(self):
        self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[((180, 80, 290, 190), 'clock', 0.3)]), [self.FACE[0]])
        self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[((230, 80, 290, 190), 'pizza', 0.9)]), [self.FACE[0]])

    def test_live_pipeline_passes_same_frame_objects(self):
        item = redactor(faces=[(200, 100, 60, 60)])
        clock = Detection('clock', 0.9, (180, 80, 290, 190))
        worker = SessionWorker.__new__(SessionWorker)
        worker.redactor, worker.privacy_stats = item, {}
        image, jpeg, report, _ = SessionWorker.protect(worker, 's', textured(), [clock])
        self.assertEqual(report['status'], 'redacted')
        self.assertEqual(report['regions'], 0)
