"""Face privacy: irreversible blur, pose heads, fail-closed ingestion, redacted copies only.

Synthetic detector outputs (no model weights). Real-image coverage is measured by
tools/integration/evaluate_privacy.py (WIDER FACE) and docs/evaluation/PRIVACY.md.
"""
import base64
import json
from io import BytesIO
import unittest
import unittest.mock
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


def detail(image):
    """Fine detail (eyes, mouth, texture): the image minus its own smooth version, per channel."""
    image = image.astype(np.float32)
    return image - cv2.GaussianBlur(image, (0, 0), 2.0)


def assert_protected(test, redacted, original, box, jpeg_noise=0.0):
    """No detail of the original survives inside ``box`` (x1, y1, x2, y2), whatever the mask looks like:
    hardly any fine detail is left, and what is left is unrelated to the original detail."""
    x1, y1, x2, y2 = box
    left, before = detail(redacted)[y1:y2, x1:x2], detail(original)[y1:y2, x1:x2]
    test.assertGreater(before.std(), 20)   # the fixture really had detail to remove
    # At most a few percent of the original detail level is left (the smooth cell gradients of a tiny box).
    test.assertLess(left.std(), max(1.5, 0.05 * before.std()) + jpeg_noise, 'fine detail survived the privacy blur')
    correlation = abs(np.corrcoef(left.ravel(), before.ravel())[0, 1]) if left.std() > 0 else 0.0
    test.assertLess(correlation, 0.15, 'blurred pixels still follow the original detail')


def pose(box, head=True):
    points = np.zeros((17, 3))
    if head:
        for index, (x, y) in enumerate(((320, 100), (310, 92), (330, 92), (300, 96), (340, 96))):
            points[index] = (x, y, 0.9)
    points[5], points[6] = (290, 150, 0.9), (350, 150, 0.9)
    return Pose(box, 0.9, points)


class RedactionTests(unittest.TestCase):
    def test_face_is_blurred_irreversibly_and_input_is_unchanged(self):
        frame = textured()
        original = frame.copy()
        result = redactor(faces=[(100, 80, 60, 70)]).redact(frame)
        self.assertTrue(np.array_equal(frame, original))
        x1, y1, x2, y2, source = result.regions[0]
        self.assertEqual(source, 'face')
        assert_protected(self, result.image, original, (x1, y1, x2, y2))
        self.assertEqual(result.faces, 1)
        # Not a solid box: the blurred face keeps a natural (smooth) appearance.
        self.assertFalse((result.image[y1:y2, x1:x2] == privacy.MASK_COLOUR).all())
        # Text elsewhere is untouched (OCR next to a person keeps working).
        self.assertTrue(np.array_equal(result.image[250:300, 400:600], original[250:300, 400:600]))

    def test_face_detail_cannot_be_recovered(self):
        """Two faces that differ only in fine detail (eyes, mouth, skin texture) give the same blurred pixels:
        only a few colour averages of the region remain, so no deblurring can restore the detail."""
        rng = np.random.default_rng(3)
        base = cv2.resize(rng.integers(60, 200, (9, 16, 3), dtype=np.uint8), (640, 360), interpolation=cv2.INTER_CUBIC)
        checker = ((np.indices((360, 640)).sum(axis=0) % 2) * 80 - 40)[..., None].astype(np.int16)
        plain, detailed = base.copy(), base.copy()
        detailed[90:150, 200:260] = np.clip(base[90:150, 200:260].astype(np.int16) + checker[90:150, 200:260], 0, 255)
        a, b = plain.copy(), detailed.copy()
        privacy.blur_regions(a, [(200, 90, 260, 150)]); privacy.blur_regions(b, [(200, 90, 260, 150)])
        self.assertLess(np.abs(a[90:150, 200:260].astype(int) - b[90:150, 200:260].astype(int)).max(), 3)

    def test_multiple_faces_are_all_blurred(self):
        frame = textured()
        faces = [(40, 40, 50, 60), (250, 60, 70, 80), (480, 200, 40, 50)]
        result = redactor(faces=faces).redact(frame)
        self.assertEqual(result.faces, 3)
        for x1, y1, x2, y2, _ in result.regions:
            assert_protected(self, result.image, frame, (x1, y1, x2, y2))

    def test_faces_at_the_frame_edge_and_partly_outside_are_blurred(self):
        frame = textured()
        # Left edge, right edge, top-left corner and bottom edge; the last two are cut off by the frame.
        faces = [(0, 120, 50, 60), (600, 100, 40, 60), (-20, -25, 60, 70), (300, 320, 60, 70)]
        result = redactor(faces=faces).redact(frame)
        self.assertEqual(len(result.regions), 4)
        for x1, y1, x2, y2, _ in result.regions:
            self.assertTrue(0 <= x1 < x2 <= 640 and 0 <= y1 < y2 <= 360)
            assert_protected(self, result.image, frame, (x1, y1, x2, y2))

    def test_moving_face_is_blurred_in_every_frame(self):
        for step in range(8):   # the box found in each frame is blurred in that same frame
            frame = textured()
            result = redactor(faces=[(60 + 55 * step, 90 + 10 * step, 60, 70)]).redact(frame)
            x1, y1, x2, y2, _ = result.regions[0]
            assert_protected(self, result.image, frame, (x1, y1, x2, y2))

    def test_soft_edge_lies_outside_the_box_only(self):
        frame = textured()
        out = frame.copy()
        privacy.blur_regions(out, [(200, 100, 280, 200)])
        assert_protected(self, out, frame, (200, 100, 280, 200))
        band = privacy.BLUR_FEATHER * 100   # fade width: 15% of the longer side (100 px)
        self.assertFalse(np.array_equal(out[150, 200 - 4], frame[150, 200 - 4]))       # just outside: blended
        far = int(200 - band - 2)
        self.assertTrue(np.array_equal(out[90:210, :far], frame[90:210, :far]))        # beyond the fade: untouched

    def test_overlapping_smaller_box_does_not_reexpose_detail(self):
        frame = textured()
        out = frame.copy()
        privacy.blur_regions(out, [(100, 80, 260, 260), (150, 120, 190, 160)])   # a head box inside a large face box
        assert_protected(self, out, frame, (100, 80, 260, 260))

    def test_blur_failure_falls_back_to_a_solid_mask(self):
        frame = textured()
        with unittest.mock.patch.object(privacy.cv2, 'resize', side_effect=RuntimeError('no memory')):
            self.assertEqual(privacy.blur_regions(frame, [(10, 10, 60, 70)]), 0)
        self.assertTrue((frame[10:70, 10:60] == privacy.MASK_COLOUR).all())

    def test_profile_face_found_only_by_pose_head_keypoints_is_blurred(self):
        frame = textured()
        result = redactor(poses=[pose((270, 60, 370, 360))]).redact(frame, [((270, 60, 370, 360), 0.8)])
        self.assertEqual((result.faces, result.heads), (0, 1))
        x1, y1, x2, y2, _ = result.regions[0]
        self.assertTrue(x1 <= 300 and y1 <= 92 and x2 >= 340 and y2 >= 100)
        assert_protected(self, result.image, frame, (x1, y1, x2, y2))

    def test_small_person_without_head_keypoints_gets_a_head_band(self):
        frame = textured()
        result = redactor(poses=[]).redact(frame, [((500, 200, 520, 260), 0.5)])
        self.assertEqual(result.bands, 1)
        x1, y1, x2, y2, _ = result.regions[0]
        self.assertTrue(x1 <= 500 and y1 <= 200 and x2 >= 520 and y2 >= 215)
        assert_protected(self, result.image, frame, (x1, y1, x2, y2))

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
        frame = cv2.imdecode(np.frombuffer(jpeg(textured()), np.uint8), cv2.IMREAD_COLOR)
        result = worker.ingest('s', 't', jpeg(textured()), 1, 99.5)
        self.assertEqual(result['privacy']['status'], 'redacted')
        assert_protected(self, stored['frame'], frame, (85, 59, 175, 167))
        for copy in (worker.latest['s']['image'], worker.current['s']['image'], base64.b64decode(result['preview'])):
            decoded = cv2.imdecode(np.frombuffer(copy, np.uint8), cv2.IMREAD_COLOR)
            scale = decoded.shape[1] / 640
            reference = cv2.resize(frame, (decoded.shape[1], decoded.shape[0]), interpolation=cv2.INTER_AREA)
            box = tuple(int(v * scale) for v in (90, 64, 170, 162))
            assert_protected(self, decoded, reference, box, jpeg_noise=2.5)  # the blur survives JPEG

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
        frame = cv2.imdecode(np.frombuffer(jpeg(textured()), np.uint8), cv2.IMREAD_COLOR)
        assert_protected(self, decoded, frame, (90, 64, 170, 162), jpeg_noise=2.5)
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

    def test_a_dog_or_cat_face_is_not_masked_but_a_person_with_a_pet_is(self):
        # 2026-11-26 phone report: animal faces were blurred. Pets and toys only: a rider's face lies inside a horse.
        for label in ('dog', 'cat', 'bird', 'teddy bear'):
            self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[((180, 80, 290, 190), label, 0.8)]), [], label)
        person = ((170, 60, 300, 360), 0.6)
        self.assertEqual(privacy.select_faces([self.FACE], [], [person], 640, 360, objects=[((180, 80, 290, 190), 'dog', 0.8)]),
                         [self.FACE[0]])
        for label in ('horse', 'elephant', 'cow'):
            self.assertEqual(privacy.select_faces([self.FACE], [], [], 640, 360, objects=[((180, 80, 290, 190), label, 0.9)]),
                             [self.FACE[0]], label)

    def test_pose_head_on_a_detected_dog_is_not_masked_unless_the_detector_sees_a_person(self):
        item = redactor(faces=[])
        dog_pose = pose((280, 70, 360, 200))
        dog = ((260, 60, 380, 220), 'dog', 0.85)
        frame = np.zeros((360, 640, 3), np.uint8)
        on_dog = item.redact(frame, [], faces=[], poses=[dog_pose], objects=[dog])
        self.assertEqual(on_dog.regions, [])
        self.assertIn('pose_head_on_animal', [c[1] for c in on_dog.candidates])
        with_person = item.redact(frame, [((280, 70, 360, 200), 0.7)], faces=[], poses=[dog_pose], objects=[dog])
        self.assertEqual([r[4] for r in with_person.regions], ['pose_head'])

    def test_a_low_confidence_pose_person_the_detector_does_not_see_is_not_a_head(self):
        # 2026-11-27 fan report: a shaken or distant fan became a 0.2-0.4 pose "person" with head keypoints.
        item, frame = redactor(faces=[]), np.zeros((360, 640, 3), np.uint8)
        phantom = pose((280, 70, 360, 200)); phantom.confidence = 0.3
        self.assertEqual(item.redact(frame, [], faces=[], poses=[phantom]).regions, [])
        # The same weak pose person where the obstacle detector also sees a person: masked (privacy first).
        self.assertEqual([r[4] for r in item.redact(frame, [((275, 60, 365, 210), 0.3)], faces=[], poses=[phantom]).regions], ['pose_head'])
        confident = pose((280, 70, 360, 200)); confident.confidence = 0.45
        self.assertEqual([r[4] for r in item.redact(frame, [], faces=[], poses=[confident]).regions], ['pose_head'])
        # And a weak YuNet face is no longer "corroborated" by that phantom person.
        weak = ((300, 90, 340, 200), 0.4)
        self.assertEqual(item.redact(frame, [], faces=[weak], poses=[phantom]).regions, [])
        self.assertEqual([r[4] for r in item.redact(frame, [], faces=[weak], poses=[confident]).regions][:1], ['face'])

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
