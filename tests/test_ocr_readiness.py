"""Lightweight contract/evaluation tests. Predictions are mocked, not accuracy evidence."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from ocr import OCRExtractor, OCRInferenceError, OCRLine, OCRModelError, build_evidence
from ocr.build_evaluation import build_corpus, missing_samples, transform
from ocr.evaluate import EvaluationError, evaluate_manifest, load_manifest, main
from ocr.metrics import aggregate_metrics, recognition_metrics, word_errors

POLYGON = ((-1.25, 2.), (7., 2.), (7., 60.), (-1., 60.))


class EvidenceTests(unittest.TestCase):
    def test_all_languages_preserve_unicode_confidence_polygons_and_order(self):
        for language, text in (("en", "ROOM 204"), ("fr", "École et cœur"), ("ar", "مَرْحَبًا 204، ٢٠٤؟")):
            lines = [OCRLine(text, np.float32(.75), POLYGON), OCRLine("next", 1., POLYGON)]
            evidence = build_evidence(lines, language=language)
            self.assertEqual(evidence["text"], text + "\nnext")
            self.assertEqual(evidence["lines"][0]["coordinates"], [list(p) for p in POLYGON])
            self.assertEqual(evidence["lines"][0]["confidence"], .75)
            self.assertEqual(evidence["lines"][0]["text"], text)
            self.assertEqual(evidence["language"], language)
            self.assertEqual(evidence["coordinate_system"]["reading_order"], "vendor_unmodified")
            self.assertEqual(json.loads(json.dumps(evidence, ensure_ascii=False, allow_nan=False)), evidence)
            self.assertEqual(lines[0].coordinates, POLYGON)

    def test_empty_result_is_success_without_metadata_or_fabricated_identity(self):
        result = build_evidence([], language=" EN ")
        self.assertEqual(result["text"], "")
        self.assertEqual(result["lines"], [])
        self.assertNotIn("metadata", result)
        self.assertNotIn("frame_id", result)
        schema = json.loads(Path("ocr/evidence.schema.json").read_text())
        self.assertEqual(set(result), set(schema["required"]))
        for key in ("schema_version", "engine"):
            self.assertEqual(result[key], schema["properties"][key]["const"])

    def test_optional_metadata_and_all_arabic_profiles(self):
        for profile in ("default", "compact", "binarized"):
            result = build_evidence([], language="ar", arabic_profile=profile,
                                    image_size=(1400, 560), processing_seconds=.12)
            self.assertEqual(result["arabic_profile"], profile)
            self.assertEqual(result["metadata"], {"image_size": {"width": 1400, "height": 560}, "processing_seconds": .12})

    def test_unsupported_configuration_is_rejected(self):
        for options in ({"language": "auto"}, {"language": None}, {"language": "en", "arabic_profile": "compact"},
                        {"language": "ar", "arabic_profile": "guess"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                build_evidence([], **options)

    def test_invalid_scores_text_and_polygons_cannot_be_serialized_as_evidence(self):
        bad = [OCRLine("x", s, POLYGON) for s in (float("nan"), float("inf"), -1, 1.1, True, "0.5", 10**1000)]
        bad += [OCRLine(" ", .5, POLYGON), OCRLine(None, .5, POLYGON), OCRLine("x", .5, None),
                OCRLine("x", .5, ((0, 0),)*3), OCRLine("x", .5, ((float("nan"), 0),)*4),
                OCRLine("x", .5, ((True, 0),)*4)]
        for line in bad:
            with self.subTest(line_type=type(line).__name__), self.assertRaises(ValueError):
                build_evidence([line], language="en")
        for lines in (None, "text", [object()]):
            with self.assertRaises(ValueError):
                build_evidence(lines, language="en")

    def test_invalid_optional_metadata_is_rejected(self):
        for size in ((0, 1), (True, 2), (2.5, 3), (1,), "2x3"):
            with self.assertRaises(ValueError):
                build_evidence([], language="en", image_size=size)
        for seconds in (-1, float("nan"), float("inf"), True, "1"):
            with self.assertRaises(ValueError):
                build_evidence([], language="en", processing_seconds=seconds)

    def test_import_and_evaluation_help_do_not_load_models_or_services(self):
        result = subprocess.run([sys.executable, "-c", "import ocr, ocr.evaluate, sys; "
            "assert not any(n in sys.modules for n in ('paddleocr','fastapi','ollama')); "
            "ocr.evaluate.main(['--help'])"], capture_output=True, text=True, check=True)
        self.assertIn("--validate-only", result.stdout)


class ReadinessMetricsTests(unittest.TestCase):
    def test_wer_counts_substitutions_insertions_and_can_exceed_one(self):
        self.assertEqual(word_errors("one two", "one three extra"), {"edits": 2, "words": 2, "wer": 1.})
        self.assertGreater(word_errors("one", "two three four")["wer"], 1)

    def test_empty_ground_truth_and_spurious_text(self):
        self.assertEqual(word_errors("", "")["wer"], 0)
        self.assertIsNone(word_errors("", "spurious")["wer"])
        result = aggregate_metrics([recognition_metrics("", "spurious")])
        self.assertIsNone(result["cer"])
        self.assertEqual(result["exact_match_accuracy"], 0.)

    def test_nfc_only_preserves_diacritics_digits_punctuation_and_case(self):
        result = recognition_metrics("é", "e\u0301")
        self.assertTrue(result["exact_match"])
        self.assertFalse(result["verbatim_exact_match"])
        for reference, hypothesis in (("مَرْحَبًا", "مرحبا"), ("٢٠٤", "204"), ("Hello!", "hello")):
            result = recognition_metrics(reference, hypothesis)
            self.assertGreater(result["character"]["edits"], 0)
            self.assertFalse(result["exact_match"])

    def test_micro_averaging_and_independent_image_boundaries(self):
        result = aggregate_metrics([recognition_metrics("a", ""), recognition_metrics("abcdefghi", "abcdefghi")])
        self.assertEqual(result["cer"], .1)
        result = aggregate_metrics([recognition_metrics("a", ""), recognition_metrics("b", "ab")])
        self.assertEqual(result["character_edits"], 2)  # Joining pages would incorrectly score zero.
        self.assertIsNone(aggregate_metrics([])["cer"])


class ExplicitInitializationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for directory, name in (("det", "PP-OCRv5_mobile_det"), ("rec", "en_PP-OCRv5_mobile_rec")):
            path = self.root / directory; path.mkdir()
            for file in ("inference.json", "inference.pdiparams"):
                (path / file).write_bytes(b"mock export")
            (path / "inference.yml").write_text(f"Global:\n  model_name: {name}\n")
        self.engine = Mock()
        self.engine.predict.return_value = [{"rec_texts": [], "rec_scores": [], "rec_polys": []}]
        self.loader = self.enterContext(patch("ocr.extractor._load_pipeline", return_value=self.engine))
        self.extractor = OCRExtractor(detection_model_dir=self.root / "det", recognition_model_dir=self.root / "rec")

    def test_initialize_is_optional_idempotent_and_has_no_inference(self):
        self.loader.assert_not_called()
        self.extractor.initialize(); self.extractor.initialize()
        self.loader.assert_called_once(); self.engine.predict.assert_not_called()
        self.assertEqual(self.extractor.extract_text(np.zeros((8, 8, 3), dtype=np.uint8)), [])
        self.loader.assert_called_once()

    def test_concurrent_initialize_and_extract_share_one_pipeline(self):
        image = np.zeros((8, 8, 3), dtype=np.uint8)
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda index: self.extractor.initialize() if index % 2 else self.extractor.extract_text(image), range(20)))
        self.loader.assert_called_once()
        self.assertEqual(self.engine.predict.call_count, 10)

    def test_failed_initialization_can_be_retried(self):
        self.loader.side_effect = [RuntimeError("private path"), self.engine]
        with self.assertRaises(OCRModelError) as raised:
            self.extractor.initialize()
        self.assertNotIn("private", str(raised.exception))
        self.extractor.initialize()
        self.assertEqual(self.loader.call_count, 2)


class FakeExtractor:
    def __init__(self, language, arabic_profile, model_root):
        self.language = language; self.arabic_profile = arabic_profile
        self.initializations = 0; self.calls = 0
    def initialize(self):
        self.initializations += 1
    def extract_text(self, _image):
        self.calls += 1
        return [OCRLine({"en": "hello", "fr": "café", "ar": "مرحبا"}[self.language], .9, POLYGON)]


class ManifestEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.image = self.root / "image.png"
        Image.new("RGB", (16, 12), "white").save(self.image)
        self.hash = hashlib.sha256(self.image.read_bytes()).hexdigest()
        self.path = self.root / "manifest.json"
        self.instances = []
        self.env = self.enterContext(patch("ocr.evaluate.environment_info", return_value={"mocked": True}))
        self.write([self.sample()])

    def sample(self, identifier="one", language="en", **updates):
        record = {"id": identifier, "language": language, "status": "ready", "image": "image.png",
                  "sha256": self.hash, "expected_text": {"en":"hello", "fr":"café", "ar":"مرحبا"}.get(language, "hello"),
                  "ground_truth_verified": True, "scenario": "unit_fixture", "split": "unit",
                  "provenance": {"kind":"synthetic", "source":"unit fixture", "rights":"project generated",
                                 "ground_truth_origin":"unit literal"}}
        record.update(updates); return record

    def write(self, samples):
        self.path.write_text(json.dumps({"schema_version":"1.0", "samples":samples}, ensure_ascii=False), encoding="utf-8")

    def factory(self, **options):
        engine = FakeExtractor(**options); self.instances.append(engine); return engine

    def evaluate(self, **options):
        return evaluate_manifest(self.path, model_root=self.root / "no-models-needed", extractor_factory=self.factory, **options)

    def test_all_languages_profiles_reuse_and_unique_sample_accuracy_count(self):
        self.write([self.sample("en", "en"), self.sample("fr", "fr"), self.sample("ar", "ar")])
        report = self.evaluate(repeats=3)
        self.assertEqual(len(self.instances), 5)
        self.assertTrue(all(e.initializations == 1 and e.calls == 4 for e in self.instances))
        self.assertEqual(len(report["records"]), 5)
        self.assertEqual(report["coverage"]["ready_images"], 3)
        self.assertEqual({r["arabic_profile"] for r in report["records"] if r["language"] == "ar"}, {"default","compact","binarized"})
        self.assertTrue(all(s["metrics"]["images"] == 1 and s["metrics"]["cer"] == 0 for s in report["summary"]))
        self.assertEqual(report["detection_metrics"]["status"], "not_evaluated")
        self.assertTrue(all(r["repeat_consistent"] for r in report["records"]))
        json.dumps(report, allow_nan=False)

    def test_initialization_first_extract_and_warm_times_are_separate(self):
        tick = iter(index * .1 for index in range(1000))
        report = self.evaluate(repeats=2, timer=lambda: next(tick))
        timing = report["initialization"][0]
        self.assertAlmostEqual(timing["initialization_seconds"], .1)
        self.assertAlmostEqual(timing["first_extract_seconds"], .1)
        self.assertAlmostEqual(timing["cold_start_seconds"], .2)
        self.assertEqual(len(report["records"][0]["runs"]), 2)
        self.assertAlmostEqual(report["summary"][0]["median_warm_seconds"], .1)

    def test_pending_data_is_reported_but_never_scored_or_sent_to_models(self):
        self.write([self.sample()] + missing_samples())
        report = self.evaluate(repeats=1)
        self.assertEqual(len(report["coverage"]["missing_data"]), 21)
        self.assertEqual(len(report["records"]), 1)
        self.assertEqual(len(self.instances), 1)

    def test_entirely_pending_template_validates_without_loading_models(self):
        self.write(missing_samples())
        stdout = StringIO()
        with redirect_stdout(stdout):
            self.assertEqual(main([str(self.path), "--validate-only"]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["ready_images"], 0)
        with self.assertRaises(EvaluationError):
            self.evaluate()
        self.assertEqual(self.instances, [])

    def test_image_hash_change_fails_before_inference(self):
        self.image.write_bytes(b"changed")
        with self.assertRaises(EvaluationError):
            self.evaluate()
        self.assertEqual(self.instances, [])

    def test_missing_ground_truth_verification_and_provenance_are_rejected(self):
        for update in ({"expected_text": None}, {"ground_truth_verified": False}, {"provenance": {}},
                       {"status":"missing_data"}, {"language":"auto"}):
            self.write([self.sample(**update)])
            with self.assertRaises(EvaluationError):
                load_manifest(self.path)

    def test_duplicate_ids_and_bad_schema_are_rejected(self):
        self.write([self.sample(), self.sample()])
        with self.assertRaises(EvaluationError):
            load_manifest(self.path)
        self.path.write_text('{"schema_version":"2.0","samples":[]}')
        with self.assertRaises(EvaluationError):
            load_manifest(self.path)

    def test_urls_absolute_paths_traversal_and_symlink_escape_are_rejected(self):
        outside = Path(self.enterContext(TemporaryDirectory())) / "outside.png"
        Image.new("RGB", (2, 2)).save(outside)
        (self.root / "link.png").symlink_to(outside)
        for image in ("https://example.com/image.png", str(outside), "../outside.png", "link.png"):
            self.write([self.sample(image=image)])
            with self.assertRaises(EvaluationError):
                load_manifest(self.path)

    def test_bad_image_and_nonstandard_json_fail_with_fixed_diagnostics(self):
        self.image.write_bytes(b"not an image")
        self.write([self.sample(sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())])
        with self.assertRaises(EvaluationError) as raised:
            load_manifest(self.path)
        self.assertNotIn(str(self.root), str(raised.exception))
        self.path.write_text('{"schema_version":"1.0","samples":[],"bad":NaN}')
        with self.assertRaises(EvaluationError):
            load_manifest(self.path)

    def test_repeat_configuration_is_validated(self):
        for repeats in (0, -1, True, 1.5):
            with self.assertRaises(EvaluationError):
                self.evaluate(repeats=repeats)
        for profiles in ((), ("compact", "compact"), ("guess",)):
            with self.assertRaises(EvaluationError):
                self.evaluate(arabic_profiles=profiles)

    def test_inference_failure_is_not_an_empty_success_or_perfect_cer(self):
        class Failing(FakeExtractor):
            def extract_text(self, image):
                if self.calls == 1:  # Cold warmup succeeded; first measured call fails.
                    self.calls += 1
                    raise OCRInferenceError("private vendor text")
                return super().extract_text(image)
        report = evaluate_manifest(self.path, repeats=2, model_root=self.root,
                                  extractor_factory=Failing)
        summary = report["summary"][0]
        self.assertEqual(summary["failed_images"], 1)
        self.assertIsNone(summary["metrics"]["cer"])
        self.assertEqual(summary["end_to_end_exact_match_accuracy"], 0)
        self.assertIsNone(report["records"][0]["metrics"])
        self.assertNotIn("private vendor", json.dumps(report))
        self.assertEqual(report["runtime_failures"], 1)

    def test_initialization_failure_stays_distinct_from_no_text(self):
        class Failing(FakeExtractor):
            def initialize(self):
                raise OCRModelError("private model path")
        report = evaluate_manifest(self.path, repeats=1, model_root=self.root, extractor_factory=Failing)
        self.assertEqual(report["initialization"][0]["status"], "error")
        self.assertEqual(report["summary"][0]["successful_images"], 0)
        self.assertIsNone(report["summary"][0]["metrics"]["cer"])
        self.assertNotIn("private model", json.dumps(report))

    def test_failed_warmup_is_reported_without_discarding_later_predictions(self):
        class FailingWarmup(FakeExtractor):
            def extract_text(self, image):
                if self.calls == 0:
                    self.calls += 1
                    raise OCRInferenceError("private warmup details")
                return super().extract_text(image)
        report = evaluate_manifest(self.path, repeats=1, model_root=self.root, extractor_factory=FailingWarmup)
        self.assertEqual(report["initialization"][0]["stage"], "first_extract")
        self.assertEqual(report["runtime_failures"], 1)
        self.assertEqual(report["summary"][0]["successful_images"], 1)
        self.assertNotIn("private warmup", json.dumps(report))

    def test_empty_expected_and_empty_result_are_a_valid_negative_sample(self):
        self.write([self.sample(expected_text="")])
        class Empty(FakeExtractor):
            def extract_text(self, image): return []
        report = evaluate_manifest(self.path, repeats=1, model_root=self.root, extractor_factory=Empty)
        self.assertEqual(report["summary"][0]["metrics"]["exact_match_accuracy"], 1.)
        self.assertEqual(report["records"][0]["runs"][0]["evidence"]["lines"], [])

    def test_cli_writes_only_explicit_json_report_and_stdout_summary(self):
        stdout, stderr = StringIO(), StringIO()
        report_path = self.root / "report.json"
        function = lambda *a, **kw: evaluate_manifest(*a, **kw, extractor_factory=self.factory)
        with patch("ocr.evaluate.evaluate_manifest", side_effect=function), redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(main([str(self.path), "--report", str(report_path), "--repeats", "1"]), 0)
        self.assertEqual(json.loads(stdout.getvalue())["runtime_failures"], 0)
        self.assertEqual(json.loads(report_path.read_text())["records"][0]["expected_text"], "hello")
        self.assertEqual(set(p.name for p in self.root.iterdir()), {"image.png", "manifest.json", "report.json"})

    def test_evaluation_cli_forces_offline_flags_before_engine_initialization(self):
        def run(*args, **kwargs):
            self.assertEqual(os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"], "True")
            self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")
            self.assertEqual(os.environ["HF_DATASETS_OFFLINE"], "1")
            return evaluate_manifest(*args, **kwargs, extractor_factory=self.factory)
        with patch.dict(os.environ, {"PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK":"False", "HF_HUB_OFFLINE":"0"}), \
                patch("ocr.evaluate.evaluate_manifest", side_effect=run), redirect_stdout(StringIO()):
            self.assertEqual(main([str(self.path), "--report", str(self.root / "offline.json"), "--repeats", "1"]), 0)

    def test_cli_invalid_manifest_never_prints_private_paths(self):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = main([str(self.root / "private-file.json"), "--validate-only"])
        self.assertEqual(code, 1); self.assertEqual(stdout.getvalue(), "")
        self.assertNotIn("private-file", stderr.getvalue())


class EvaluationFixtureTests(unittest.TestCase):
    def test_generation_is_separate_from_runtime_and_preserves_existing_artifacts(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "generated"
            def renderer(spec, input_path, image_path):
                input_path.write_text(json.dumps(spec))
                Image.new("RGB", (1400, 560), "white").save(image_path)
                return {"size":[1400,560], "glyph_counts":[len(s) for s in spec["lines"]]}
            document = build_corpus(output, render=renderer)
            ready = [s for s in document["samples"] if s["status"] == "ready"]
            self.assertEqual(len(ready), 25)
            self.assertEqual(len(document["samples"])-len(ready), 21)
            self.assertEqual({s["language"] for s in ready}, {"en", "fr", "ar"})
            _, validated = load_manifest(output / "manifest.json")
            self.assertEqual(len(validated), 46)
            with self.assertRaises(ValueError):
                build_corpus(output, render=renderer)

    def test_synthetic_transforms_preserve_input_and_rotation_canvas(self):
        image = Image.new("RGB", (140, 56), "white")
        original = image.tobytes()
        for condition in ("dim", "low_contrast", "perspective", "rotated_15_degrees"):
            result = transform(image, condition)
            self.assertEqual(result.mode, "RGB")
            self.assertEqual(image.tobytes(), original)
            if condition == "rotated_15_degrees":
                self.assertGreater(result.width, image.width)
                self.assertGreater(result.height, image.height)
            else:
                self.assertEqual(result.size, image.size)


if __name__ == "__main__":
    unittest.main()
