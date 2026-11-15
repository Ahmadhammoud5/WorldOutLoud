"""OCR adapter tests with generated inputs and mocked inference; no weights."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import shutil
import threading
import time
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from ocr import OCRExtractor, OCRInferenceError, OCRInputError, OCRModelError
from ocr.__main__ import main
from ocr.extractor import _load_pipeline as load_real_pipeline
from ocr.metrics import character_errors, edit_distance, fixture_rows


def prediction(text="Bonjour"):
    return [{"rec_texts": [text], "rec_scores": np.array([0.875]),
             "rec_polys": np.array([[[1, 2], [7, 2], [7, 6], [1, 6]]])}]


class OCRTests(unittest.TestCase):
    def setUp(self):
        self.directory = self.enterContext(TemporaryDirectory())
        self.root = Path(self.directory).resolve()
        for name in ("det", "rec"):
            directory = self.root / name
            directory.mkdir()
            for filename in ("inference.json", "inference.pdiparams", "inference.yml"):
                (directory / filename).write_bytes(b"mock model fixture")
            model_name = ("PP-OCRv5_server_det" if name == "det"
                          else "latin_PP-OCRv5_mobile_rec")
            (directory / "inference.yml").write_text(f"Global:\n  model_name: {model_name}\n")
        self.engine = Mock()
        self.engine.predict.return_value = prediction()
        self.factory = self.enterContext(patch("ocr.extractor._load_pipeline", return_value=self.engine))
        self.extractor = OCRExtractor(detection_model_dir=self.root / "det",
                                      recognition_model_dir=self.root / "rec", language="fr")
        self.image = np.zeros((8, 10, 3), dtype=np.uint8)

    def test_array_result_is_plain_json_serializable(self):
        lines = self.extractor.extract_text(self.image)
        self.assertEqual(lines[0].text, "Bonjour")
        self.assertEqual(lines[0].confidence, 0.875)
        self.assertEqual(lines[0].coordinates, ((1., 2.), (7., 2.), (7., 6.), (1., 6.)))
        self.assertEqual(json.loads(json.dumps(lines[0].to_dict()))["coordinates"][0], [1, 2])
        np.testing.assert_array_equal(self.image, np.zeros_like(self.image))

    def test_pathlib_and_string_paths_decode_to_bgr(self):
        path = self.root / "image.png"
        Image.new("RGB", (10, 8), (255, 0, 0)).save(path)
        for value in (path, str(path)):
            with self.subTest(value=type(value)):
                self.extractor.extract_text(value)
                np.testing.assert_array_equal(self.engine.predict.call_args.kwargs["input"][0, 0], [0, 0, 255])

    def test_grayscale_and_noncontiguous_arrays(self):
        for value in (self.image[:, :, 0], self.image[:, ::-1]):
            self.extractor.extract_text(value)
            received = self.engine.predict.call_args.kwargs["input"]
            self.assertEqual(received.shape, (8, 10, 3))
            self.assertTrue(received.flags.c_contiguous)
            self.assertFalse(np.shares_memory(received, value))

    def test_lazy_initialization_and_reuse(self):
        self.factory.assert_not_called()
        self.extractor.extract_text(self.image)
        self.extractor.extract_text(self.image)
        self.factory.assert_called_once_with(self.root / "det", self.root / "rec")
        self.assertEqual(self.engine.predict.call_count, 2)

    def test_concurrent_first_calls_initialize_once(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(self.extractor.extract_text, [self.image] * 8))
        self.assertEqual(len(results), 8)
        self.factory.assert_called_once()

    def test_empty_detections(self):
        self.engine.predict.return_value = [{"rec_texts": [], "rec_scores": [], "rec_polys": []}]
        self.assertEqual(self.extractor.extract_text(self.image), [])

    def test_blank_text_is_omitted(self):
        self.engine.predict.return_value = prediction("  ")
        self.assertEqual(self.extractor.extract_text(self.image), [])

    def test_invalid_arrays_and_types_rejected_before_model_load(self):
        values = (None, b"image", [], np.zeros((0, 2, 3), np.uint8),
                  np.zeros((2, 2, 4), np.uint8), np.zeros((2, 2), float),
                  np.zeros((3,), np.uint8))
        for value in values:
            with self.subTest(value=type(value)), self.assertRaises(OCRInputError):
                self.extractor.extract_text(value)
        self.factory.assert_not_called()

    def test_missing_damaged_and_directory_inputs_are_sanitized(self):
        damaged = self.root / "private.png"
        damaged.write_text("private content")
        for value in (damaged, self.root / "missing.png", self.root, "https://example.com/image.png"):
            with self.subTest(value=str(value)), self.assertRaises(OCRInputError) as raised:
                self.extractor.extract_text(value)
            self.assertNotIn(str(self.root), str(raised.exception))
            self.assertNotIn("private", str(raised.exception))
        self.factory.assert_not_called()

    def test_file_and_pixel_limits(self):
        path = self.root / "image.png"
        Image.new("RGB", (10, 8)).save(path)
        with patch("ocr.extractor.MAX_IMAGE_BYTES", 5), self.assertRaises(OCRInputError):
            self.extractor.extract_text(path)
        with patch("ocr.extractor.MAX_IMAGE_PIXELS", 5):
            for value in (path, self.image):
                with self.assertRaises(OCRInputError):
                    self.extractor.extract_text(value)
        self.factory.assert_not_called()

    def test_missing_or_incomplete_models_do_not_call_paddle(self):
        (self.root / "rec" / "inference.json").write_bytes(b"")
        with self.assertRaises(OCRModelError):
            self.extractor.extract_text(self.image)
        self.factory.assert_not_called()

    def test_load_failure_is_sanitized_and_can_retry(self):
        self.factory.side_effect = RuntimeError("private model path")
        with self.assertRaises(OCRModelError) as raised:
            self.extractor.extract_text(self.image)
        self.assertNotIn("private", str(raised.exception))
        self.assertTrue(raised.exception.__suppress_context__)
        self.factory.side_effect = None
        self.assertEqual(len(self.extractor.extract_text(self.image)), 1)

    def test_inference_failure_is_not_empty_and_recovers(self):
        self.engine.predict.side_effect = RuntimeError("private OCR transcript")
        with self.assertRaises(OCRInferenceError) as raised:
            self.extractor.extract_text(self.image)
        self.assertNotIn("private", str(raised.exception))
        self.engine.predict.side_effect = None
        self.assertEqual(len(self.extractor.extract_text(self.image)), 1)
        self.factory.assert_called_once()

    def test_sequential_requests_do_not_return_stale_results(self):
        self.engine.predict.side_effect = [prediction("first"), prediction("second")]
        first = self.extractor.extract_text(self.image)
        second = self.extractor.extract_text(self.image)
        self.assertEqual(first[0].text, "first")
        self.assertEqual(second[0].text, "second")

    def test_lazy_iterator_failure_is_sanitized(self):
        def failing():
            yield prediction()[0]
            raise RuntimeError("private frame")
        self.engine.predict.return_value = failing()
        with self.assertRaises(OCRInferenceError):
            self.extractor.extract_text(self.image)

    def test_malformed_vendor_output_is_failure(self):
        bad_outputs = (None, [], [{}], prediction() * 2,
                       [{"rec_texts": ["hello"], "rec_scores": [], "rec_polys": []}])
        for output in bad_outputs:
            self.engine.predict.return_value = output
            with self.subTest(output=output), self.assertRaises(OCRInferenceError):
                self.extractor.extract_text(self.image)

    def test_invalid_scores_text_and_polygons(self):
        for field, value in (("rec_scores", [float("nan")]), ("rec_scores", [1.1]),
                             ("rec_scores", [-0.1]), ("rec_texts", [None]),
                             ("rec_polys", [[[1, 2]]]),
                             ("rec_polys", [np.full((4, 2), float("inf"))])):
            output = prediction()
            output[0][field] = value
            self.engine.predict.return_value = output
            with self.subTest(field=field, value=value), self.assertRaises(OCRInferenceError):
                self.extractor.extract_text(self.image)

    def test_language_configuration(self):
        self.assertEqual(self.extractor.language, "fr")
        for language in ("en", "fr", "ar"):
            extractor = OCRExtractor(detection_model_dir="det", recognition_model_dir="rec",
                                     language=language)
            self.assertEqual(extractor.language, language)
        for language in (None, "", " "):
            with self.assertRaises(ValueError):
                OCRExtractor(detection_model_dir="det", recognition_model_dir="rec", language=language)

    def make_presets(self):
        detection = self.root / "PP-OCRv5_mobile_det_infer"
        shutil.copytree(self.root / "det", detection)
        models = {"en": "en_PP-OCRv5_mobile_rec", "fr": "latin_PP-OCRv5_mobile_rec",
                  "ar": "arabic_PP-OCRv5_mobile_rec"}
        for model in models.values():
            directory = self.root / f"{model}_infer"
            shutil.copytree(self.root / "rec", directory)
            (directory / "inference.yml").write_text(f"Global:\n  model_name: {model}\n")
        return models

    def test_presets_select_local_language_models_and_reuse(self):
        models = self.make_presets()
        for language, model in models.items():
            self.factory.reset_mock()
            extractor = OCRExtractor(language=language, model_root=self.root)
            self.factory.assert_not_called()
            extractor.extract_text(self.image)
            extractor.extract_text(self.image)
            self.factory.assert_called_once_with(self.root / "PP-OCRv5_mobile_det_infer",
                                                  self.root / f"{model}_infer")

    def test_default_is_english_and_language_is_immutable(self):
        self.make_presets()
        extractor = OCRExtractor(model_root=self.root)
        self.assertEqual(extractor.language, "en")
        with self.assertRaises(AttributeError):
            extractor.language = "ar"
        extractor.extract_text(self.image)
        self.assertEqual(self.factory.call_args.args[1].name, "en_PP-OCRv5_mobile_rec_infer")

    def test_language_codes_are_normalized(self):
        self.assertEqual(OCRExtractor(language=" FR ").language, "fr")

    def test_unsupported_languages_fail_before_loading(self):
        for language in ("de", "auto", "english", "ar-fr", 1):
            with self.subTest(language=language), self.assertRaises(ValueError):
                OCRExtractor(language=language)
        self.factory.assert_not_called()

    def test_model_language_mismatch_is_an_error(self):
        extractor = OCRExtractor(language="en", detection_model_dir=self.root / "det",
                                 recognition_model_dir=self.root / "rec")
        with self.assertRaisesRegex(OCRModelError, "does not match"):
            extractor.extract_text(self.image)
        self.factory.assert_not_called()

    def test_missing_language_model_is_not_a_fallback(self):
        self.make_presets()
        shutil.rmtree(self.root / "arabic_PP-OCRv5_mobile_rec_infer")
        with self.assertRaises(OCRModelError):
            OCRExtractor(language="ar", model_root=self.root).extract_text(self.image)
        self.factory.assert_not_called()

    def test_unicode_text_is_not_reversed_or_stripped(self):
        for text in ("École, café et cœur", "الغرفة: 204", "الوقت: ١٢:٣٠"):
            self.engine.predict.return_value = prediction(text)
            result = self.extractor.extract_text(self.image)[0]
            self.assertEqual(result.text, text)
            self.assertEqual(json.loads(json.dumps(result.to_dict(), ensure_ascii=False))["text"], text)

    def test_per_language_pipelines_are_isolated_and_serialized(self):
        self.make_presets()
        model_to_language = {"en_PP-OCRv5_mobile_rec_infer": "en",
                             "latin_PP-OCRv5_mobile_rec_infer": "fr",
                             "arabic_PP-OCRv5_mobile_rec_infer": "ar"}
        active = {language: 0 for language in model_to_language.values()}
        maximum = active.copy()
        counter_lock = threading.Lock()

        def factory(detection, recognition):
            language = model_to_language[recognition.name]
            def predict(**kwargs):
                with counter_lock:
                    active[language] += 1
                    maximum[language] = max(maximum[language], active[language])
                time.sleep(0.002)
                with counter_lock:
                    active[language] -= 1
                return prediction(language)
            return Mock(predict=predict)

        self.factory.side_effect = factory
        extractors = {language: OCRExtractor(language=language, model_root=self.root)
                      for language in ("en", "fr", "ar")}
        languages = ["en", "fr", "ar"] * 6
        with ThreadPoolExecutor(max_workers=9) as pool:
            results = list(pool.map(lambda lang: extractors[lang].extract_text(self.image), languages))
        self.assertEqual([lines[0].text for lines in results], languages)
        self.assertEqual(self.factory.call_count, 3)
        self.assertEqual(maximum, {"en": 1, "fr": 1, "ar": 1})

    def test_cli_default_preserves_json_contract(self):
        stdout = StringIO()
        fake_extractor = Mock(language="en")
        fake_extractor.extract_text.return_value = []
        with patch("ocr.__main__.OCRExtractor", return_value=fake_extractor) as constructor, redirect_stdout(stdout):
            self.assertEqual(main(["fixture.png"]), 0)
        self.assertEqual(json.loads(stdout.getvalue()), {"language": "en", "text": "", "lines": []})
        constructor.assert_called_once_with(language="en", detection_model_dir=None, recognition_model_dir=None)

    def test_cli_all_languages_and_unicode(self):
        models = self.make_presets()
        path = self.root / "fixture.png"
        Image.new("RGB", (10, 8)).save(path)
        for language, text in (("en", "ROOM 204"), ("fr", "École et cœur"), ("ar", "الغرفة: 204")):
            self.engine.predict.return_value = prediction(text)
            stdout = StringIO()
            with redirect_stdout(stdout):
                code = main([str(path), "--language", language,
                             "--detection-model-dir", str(self.root / "det"),
                             "--recognition-model-dir", str(self.root / f"{models[language]}_infer")])
            self.assertEqual(code, 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual(set(result), {"language", "text", "lines"})
            self.assertEqual(result["language"], language)
            self.assertEqual(result["text"], text)
            self.assertEqual(set(result["lines"][0]), {"text", "confidence", "coordinates"})

    def test_cli_unsupported_language_has_existing_error_exit(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main(["fixture.png", "--language", "auto"]), 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("Unsupported OCR language", stderr.getvalue())

    def test_arabic_default_does_not_apply_experimental_settings(self):
        self.make_presets()
        OCRExtractor(language="ar", model_root=self.root).extract_text(self.image)
        self.assertEqual(set(self.engine.predict.call_args.kwargs), {"input"})

    def test_compact_profile_passes_only_measured_settings_and_preserves_output(self):
        self.make_presets()
        self.engine.predict.return_value = prediction("الغرفة: 204")
        extractor = OCRExtractor(language="ar", model_root=self.root, arabic_profile="compact")
        result = extractor.extract_text(self.image)[0]
        kwargs = self.engine.predict.call_args.kwargs.copy()
        received = kwargs.pop("input")
        self.assertEqual(kwargs, {"text_det_limit_side_len": 960,
                                  "text_det_limit_type": "max", "text_det_unclip_ratio": 2.0})
        np.testing.assert_array_equal(received, self.image)
        self.assertEqual(result.text, "الغرفة: 204")
        self.assertEqual(result.coordinates[0], (1., 2.))

    def test_profile_validation_and_immutability(self):
        for language, profile in (("en", "compact"), ("fr", "compact"), ("fr", "binarized"), ("ar", "guess"), ("ar", None)):
            with self.subTest(language=language, profile=profile), self.assertRaises(ValueError):
                OCRExtractor(language=language, arabic_profile=profile)
        extractor = OCRExtractor(language="ar", arabic_profile="compact")
        with self.assertRaises(AttributeError):
            extractor.arabic_profile = "default"

    def test_binarized_profile_preserves_dimensions_coordinates_and_caller_pixels(self):
        self.make_presets()
        image = np.arange(240, dtype=np.uint8).reshape((8, 10, 3))
        original = image.copy()
        extractor = OCRExtractor(language="ar", model_root=self.root, arabic_profile="binarized")
        result = extractor.extract_text(image)[0]
        received = self.engine.predict.call_args.kwargs["input"]
        np.testing.assert_array_equal(image, original)
        self.assertEqual(received.shape, image.shape)
        self.assertEqual(received.dtype, np.uint8)
        self.assertLessEqual(set(np.unique(received)), {0, 255})
        self.assertEqual(result.coordinates[0], (1., 2.))
        self.assertEqual(set(self.engine.predict.call_args.kwargs), {"input"})

    def test_preprocessing_failure_is_sanitized_without_fallback(self):
        self.make_presets()
        extractor = OCRExtractor(language="ar", model_root=self.root, arabic_profile="binarized")
        with patch("ocr.extractor._binarize", side_effect=RuntimeError("private image")):
            with self.assertRaises(OCRInferenceError):
                extractor.extract_text(self.image)
        self.engine.predict.assert_not_called()

    def test_compact_profile_reuses_model_concurrently(self):
        self.make_presets()
        extractor = OCRExtractor(language="ar", model_root=self.root, arabic_profile="compact")
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(extractor.extract_text, [self.image] * 6))
        self.factory.assert_called_once()
        self.assertEqual(self.engine.predict.call_count, 6)
        self.assertTrue(all(call.kwargs["text_det_limit_type"] == "max"
                            for call in self.engine.predict.call_args_list))

    def test_compact_failure_keeps_existing_error_behavior(self):
        self.make_presets()
        self.engine.predict.side_effect = RuntimeError("private media")
        extractor = OCRExtractor(language="ar", model_root=self.root, arabic_profile="compact")
        with self.assertRaises(OCRInferenceError) as raised:
            extractor.extract_text(self.image)
        self.assertNotIn("private", str(raised.exception))
        self.assertEqual(self.engine.predict.call_count, 1)  # No silent fallback.

    def test_cli_compact_profile_keeps_json_keys(self):
        fake = Mock(language="ar")
        fake.extract_text.return_value = []
        stdout = StringIO()
        with patch("ocr.__main__.OCRExtractor", return_value=fake) as constructor, redirect_stdout(stdout):
            self.assertEqual(main(["image.png", "--language", "ar", "--arabic-profile", "compact"]), 0)
        self.assertEqual(json.loads(stdout.getvalue()), {"language": "ar", "text": "", "lines": []})
        self.assertEqual(constructor.call_args.kwargs["arabic_profile"], "compact")

    def test_cer_counts_edits_and_preserves_numbers_and_punctuation(self):
        self.assertEqual(edit_distance("abc", "axc!"), 2)
        self.assertEqual(edit_distance("é", "e\u0301"), 0)  # Canonical equivalence only.
        self.assertEqual(edit_distance("١٢:٣٠", "١٢٣"), 2)
        self.assertEqual(character_errors("abc", ""), {"edits": 3, "characters": 3, "cer": 1.0})
        self.assertEqual(character_errors("", "")["cer"], 0.)
        self.assertIsNone(character_errors("", "x")["cer"])

    def test_original_challenge_cer_regression(self):
        reference = "مختبر الحاسوب\nالغرفة: 204\nالوقت: ١٢:٣٠"
        hypothesis = "الحاسوب\nمختبر\nالغرفة\nالوقت١٢٣"
        self.assertEqual(character_errors(reference, hypothesis),
                         {"edits": 21, "characters": 38, "cer": 21/38})

    def test_fixture_alignment_is_geometry_only_and_does_not_mutate_text(self):
        lines = [{"text": "الحاسوب", "coordinates": [[0, 40], [40, 40], [40, 80], [0, 80]]},
                 {"text": "مختبر", "coordinates": [[80, 40], [120, 40], [120, 80], [80, 80]]}]
        self.assertEqual(fixture_rows(lines, 1), ["مختبر الحاسوب"])
        self.assertEqual(lines[0]["text"], "الحاسوب")

    def test_pipeline_uses_3x_cpu_and_only_two_local_models(self):
        # Use the real adapter function, replacing only the optional vendor import.
        vendor = Mock()
        with patch.dict(sys.modules, {"paddleocr": vendor}):
            load_real_pipeline(self.root / "det", self.root / "rec")
        vendor.PaddleOCR.assert_called_once_with(
            text_detection_model_name="PP-OCRv5_server_det",
            text_detection_model_dir=str(self.root / "det"),
            text_recognition_model_name="latin_PP-OCRv5_mobile_rec",
            text_recognition_model_dir=str(self.root / "rec"), device="cpu",
            use_doc_orientation_classify=False, use_doc_unwarping=False,
            use_textline_orientation=False)

    def test_invalid_manifest_does_not_import_paddle(self):
        (self.root / "rec" / "inference.yml").write_text("Global: {}")
        vendor = Mock()
        self.factory.side_effect = load_real_pipeline
        with patch.dict(sys.modules, {"paddleocr": vendor}), self.assertRaises(OCRModelError):
            self.extractor.extract_text(self.image)
        vendor.PaddleOCR.assert_not_called()

    def test_cli_json_and_empty_result(self):
        path = self.root / "image.png"
        Image.new("RGB", (10, 8)).save(path)
        args = [str(path), "--language", "fr", "--detection-model-dir", str(self.root / "det"),
                "--recognition-model-dir", str(self.root / "rec")]
        for output in (prediction("Bonjour مرحبا"), [{"rec_texts": [], "rec_scores": [], "rec_polys": []}]):
            self.engine.predict.return_value = output
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                self.assertEqual(main(args), 0)
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["language"], "fr")
            self.assertEqual(len(result["lines"]), len(output[0]["rec_texts"]))

    def test_cli_error_exit_and_no_private_output(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main([str(self.root / "private.png"), "--detection-model-dir", "det",
                         "--recognition-model-dir", "rec"])
        self.assertEqual(code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertNotIn("private", stderr.getvalue())

    def test_import_and_cli_help_do_not_import_paddle(self):
        result = subprocess.run([sys.executable, "-c",
            "import ocr, sys; from ocr.__main__ import main; "
            "assert 'paddleocr' not in sys.modules; main(['--help'])"],
            capture_output=True, text=True, check=True)
        self.assertIn("--recognition-model-dir", result.stdout)


if __name__ == "__main__":
    unittest.main()
