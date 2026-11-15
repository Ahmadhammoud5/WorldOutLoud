import json
from pathlib import Path
import tempfile
import unittest

import cv2
import numpy as np

from backend.mira.detectors import Detection
from backend.mira.detection_evaluation import evaluate, iou, load_dataset, match_detections


class DetectionEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.gt = [{"label": "chair", "box": [0, 0, 10, 10]}]

    def test_known_iou_and_inclusive_threshold(self):
        self.assertEqual(iou([0, 0, 10, 10], [0, 0, 5, 10]), 0.5)
        score = match_detections([Detection("CHAIR", 0.5, [0, 0, 5, 10])], self.gt)
        self.assertEqual((score["tp"], score["fp"], score["fn"]), (1, 0, 0))
        self.assertEqual(score["mean_iou"], 0.5)

    def test_duplicates_and_confidence_order(self):
        score = match_detections([Detection("chair", 0.6, [0, 0, 5, 10]),
                                  Detection("chair", 0.9, [0, 0, 10, 10])], self.gt)
        self.assertEqual((score["tp"], score["fp"], score["fn"]), (1, 1, 0))
        self.assertEqual(score["matches"][0]["prediction_index"], 1)
        self.assertAlmostEqual(score["f1"], 2 / 3)

    def test_wrong_class_and_low_overlap(self):
        for prediction in [Detection("person", 0.9, [0, 0, 10, 10]),
                           Detection("chair", 0.9, [0, 0, 4, 10])]:
            score = match_detections([prediction], self.gt)
            self.assertEqual((score["tp"], score["fp"], score["fn"]), (0, 1, 1))

    def test_empty_and_filtered_predictions(self):
        for predictions in ([], [Detection("chair", 0.49, [0, 0, 10, 10])]):
            score = match_detections(predictions, self.gt)
            self.assertEqual((score["tp"], score["fp"], score["fn"]), (0, 0, 1))
            self.assertIsNone(score["mean_iou"])
        score = match_detections([], [])
        self.assertEqual(score["f1"], 0)
        score = match_detections([Detection("chair", 0.9, [0, 0, 10, 10])], [])
        self.assertEqual(score["fp"], 1)

    def test_one_prediction_cannot_match_two_objects(self):
        score = match_detections([Detection("chair", 0.9, [0, 0, 10, 10])], self.gt * 2)
        self.assertEqual((score["tp"], score["fn"]), (1, 1))

    def test_invalid_detection(self):
        for bounds in ([0, 0, 0, 10], [0, 0, float("nan"), 10]):
            with self.assertRaises(ValueError):
                match_detections([Detection("chair", 0.9, bounds)], self.gt)

    def test_dataset_and_runner(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cv2.imwrite(str(root / "fixture.png"), np.zeros((10, 10, 3), dtype=np.uint8))
            entries = [{"file": "fixture.png", "width": 10, "height": 10, "objects": self.gt}]
            annotation = root / "annotations.json"
            annotation.write_text(json.dumps({"version": 1, "images": entries}))
            calls = []

            class FakeDetector:
                def __init__(self, name, device, confidence):
                    calls.append((name, device, confidence))

                def predict(self, image):
                    calls.append(image.copy())
                    image[:] = 255  # Ensure each call receives an independent copy.
                    return []

            report = evaluate(annotation, root, warmup=2, detector_factory=FakeDetector)
            self.assertEqual(len(calls), 8)
            for model in report["models"]:
                self.assertEqual(model["summary"]["fn"], 1)
                self.assertEqual(model["summary"]["image_count"], 1)
                self.assertGreaterEqual(model["images"][0]["inference_seconds"], 0)
            for call in calls:
                if isinstance(call, np.ndarray):
                    self.assertFalse(call.any())
            json.dumps(report, allow_nan=False)
            for change in ({"width": 11}, {"objects": [{"label": "chair", "box": [0, 0, 11, 10]}]},
                           {"file": "../outside.png"}):
                annotation.write_text(json.dumps({"version": 1, "images": [entries[0] | change]}))
                with self.assertRaises(ValueError):
                    load_dataset(annotation, root)


if __name__ == "__main__":
    unittest.main()
