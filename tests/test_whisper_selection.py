"""Opt-in local Whisper model selection; no model files are loaded or downloaded."""
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
from unittest.mock import patch

from backend.speech.transcriber import SpeechTranscriber, TranscriptionError, whisper_selection


class WhisperSelectionTests(unittest.TestCase):
    def test_default_remains_base(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("WOL_WHISPER_MODEL", None)
            folder, name = whisper_selection()
        self.assertEqual((folder.name, name), ("whisper-base", "faster-whisper-base"))

    def test_small_is_opt_in(self):
        with patch.dict(os.environ, {"WOL_WHISPER_MODEL": "small"}):
            folder, name = whisper_selection()
        self.assertEqual((folder.name, name), ("whisper-small", "faster-whisper-small"))
        self.assertEqual(SpeechTranscriber(folder, name).model_name, "faster-whisper-small")
        self.assertEqual(SpeechTranscriber().model_name, "faster-whisper-base")

    def test_unknown_size_is_rejected(self):
        with patch.dict(os.environ, {"WOL_WHISPER_MODEL": "large-v3"}):
            with self.assertRaises(ValueError):
                whisper_selection()

    def test_missing_selected_model_reports_its_folder_without_downloading(self):
        with tempfile.TemporaryDirectory() as root:
            transcriber = SpeechTranscriber(Path(root) / "whisper-small", "faster-whisper-small")
            with patch("backend.speech.transcriber.WhisperModel") as model:
                with self.assertRaises(TranscriptionError) as caught:
                    transcriber._get_model()
            model.assert_not_called()
        self.assertEqual(caught.exception.status_code, 503)
        self.assertIn("models/whisper-small/", str(caught.exception))


if __name__ == "__main__":
    unittest.main()


class FakeWeights:
    """Fixture CTranslate2 model: tracks residency like unload_model()/load_model()."""
    resident = set()
    def __init__(self, name, loads):
        self.name, self.loads, self.model_is_loaded = name, loads, True
        FakeWeights.resident.add(name)
    def unload_model(self):
        self.model_is_loaded = False; FakeWeights.resident.discard(self.name)
    def load_model(self):
        assert not FakeWeights.resident, "another model is still resident"
        self.model_is_loaded = True; FakeWeights.resident.add(self.name); self.loads.append(self.name)


class FakeWhisper:
    """Fixture model: records the language it was asked for; no inference."""
    def __init__(self, path, loads=None):
        assert not FakeWeights.resident, "another model is still resident"
        self.path, self.calls = path, []
        self.model = FakeWeights(Path(path).name, loads if loads is not None else [])

    def transcribe(self, audio, **options):
        self.calls.append(options["language"])
        info = type("Info", (), {"language": options["language"] or "en"})()
        return iter([type("Segment", (), {"text": "fixture words"})()]), info


class ArabicSwitchingTests(unittest.TestCase):
    def setUp(self):
        # CPU memory rules here; the GPU (VRAM) rule is tested separately below.
        self.enterContext(patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "cpu"}))
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base, self.small = root / "whisper-base", root / "whisper-small"
        for folder in (self.base, self.small):
            folder.mkdir()
            for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
                (folder / name).write_bytes(b"x")
        self.loads = []
        FakeWeights.resident = set()
        def load(path):
            self.loads.append(Path(path).name)
            return FakeWhisper(path, self.loads)
        self.enterContext(patch.object(SpeechTranscriber, "_load", staticmethod(load)))
        self.enterContext(patch("backend.speech.transcriber.decode_audio", return_value=np.ones(16000, np.float32)))
        # Deterministic commit headroom; individual tests override it.
        self.commit = self.enterContext(patch("backend.speech.transcriber.available_commit", return_value=16 * 2**30))
        self.transcriber = SpeechTranscriber(self.base, "faster-whisper-base", arabic=(self.small, "faster-whisper-small"))

    def ask(self, language):
        return self.transcriber.transcribe(b"audio", language=language)

    def test_english_arabic_french_arabic_switching_keeps_one_model_resident(self):
        with patch("backend.speech.transcriber.available_memory", return_value=8 * 2**30):
            results = [self.ask(language) for language in ("en", "ar", "ar", "fr", None, "ar")]
        self.assertEqual([r.model for r in results], ["faster-whisper-base", "faster-whisper-small", "faster-whisper-small",
                                                      "faster-whisper-base", "faster-whisper-base", "faster-whisper-small"])
        self.assertEqual([r.model_note for r in results], [None] * 6)
        # Weights load only on an actual switch (constructed once, then reloaded);
        # repeated Arabic reuses the resident model; never two resident at once.
        self.assertEqual(self.loads, ["whisper-base", "whisper-small", "whisper-base", "whisper-small"])
        self.assertEqual(FakeWeights.resident, {"whisper-small"})
        self.assertEqual(len(self.transcriber._wrappers), 2)
        self.assertEqual(self.transcriber._loaded, self.small)
        self.assertEqual(self.transcriber._model.calls, ["ar", "ar", "ar"])  # Small (reused wrapper) only ever receives the explicit hint

    def test_automatic_english_and_french_never_touch_the_arabic_model(self):
        for language in (None, "en", "fr"):
            self.assertEqual(self.ask(language).model, "faster-whisper-base")
        self.assertEqual(self.loads, ["whisper-base"])
        self.assertEqual(self.transcriber._model.calls, [None, "en", "fr"])

    def test_low_memory_falls_back_to_base_in_arabic_and_reports_it(self):
        with patch("backend.speech.transcriber.available_memory", return_value=100 * 2**20):
            result = self.ask("ar")
        self.assertEqual((result.model, result.model_note), ("faster-whisper-base", "arabic_model_skipped_low_memory"))
        self.assertEqual(self.loads, ["whisper-base"])
        self.assertEqual(self.transcriber._model.calls, ["ar"])

    def test_low_commit_headroom_also_falls_back(self):
        # The real failure mode: enough physical RAM, exhausted commit (mkl_malloc failure).
        self.commit.return_value = 1 * 2**30
        with patch("backend.speech.transcriber.available_memory", return_value=8 * 2**30):
            result = self.ask("ar")
        self.assertEqual((result.model, result.model_note), ("faster-whisper-base", "arabic_model_skipped_low_memory"))
        self.assertNotIn("whisper-small", self.loads)

    def test_on_gpu_free_video_memory_decides_not_commit_headroom(self):
        self.commit.return_value = 1 * 2**30   # would block on CPU
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "auto"}),                 patch("backend.speech.transcriber.whisper_device", return_value=("cuda", "int8_float16")),                 patch("backend.speech.transcriber.available_memory", return_value=8 * 2**30):
            with patch("backend.speech.transcriber.free_gpu_memory", return_value=2 * 2**30):
                self.assertEqual(self.ask("ar").model, "faster-whisper-small")
            self.transcriber._release()
            with patch("backend.speech.transcriber.free_gpu_memory", return_value=300 * 2**20):
                result = self.ask("ar")
        self.assertEqual((result.model, result.model_note), ("faster-whisper-base", "arabic_model_skipped_low_memory"))

    def test_arabic_on_a_full_gpu_keeps_base_resident_and_does_not_recheck_every_question(self):
        # Measured: each Arabic question unloaded Base, ran nvidia-smi, then reloaded Base (~1 s).
        checks = []
        def full(): checks.append(1); return 300 * 2**20
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "auto"}),                 patch("backend.speech.transcriber.whisper_device", return_value=("cuda", "int8_float16")),                 patch("backend.speech.transcriber.available_memory", return_value=8 * 2**30),                 patch("backend.speech.transcriber.free_gpu_memory", side_effect=full):
            results = [self.ask(language) for language in ("en", "ar", "ar", "ar")]
        self.assertEqual([r.model for r in results], ["faster-whisper-base"] * 4)
        self.assertEqual([r.model_note for r in results[1:]], ["arabic_model_skipped_low_memory"] * 3)
        self.assertEqual(self.loads, ["whisper-base"])     # Base never unloaded/reloaded
        self.assertEqual(len(checks), 1)                    # one memory check, then remembered

    def test_load_failure_falls_back_without_crashing(self):
        def failing(path):
            if Path(path).name == "whisper-small":
                raise MemoryError("fixture allocation failure")
            self.loads.append(Path(path).name)
            return FakeWhisper(path)
        with patch.object(SpeechTranscriber, "_load", staticmethod(failing)), \
             patch("backend.speech.transcriber.available_memory", return_value=None):
            result = self.ask("ar")
        self.assertEqual((result.model, result.model_note), ("faster-whisper-base", "arabic_model_load_failed"))

    def test_missing_arabic_model_reports_and_uses_base(self):
        (self.small / "model.bin").unlink()
        result = self.ask("ar")
        self.assertEqual((result.model, result.model_note), ("faster-whisper-base", "arabic_model_missing"))

    def test_selection_is_reversible_and_validated(self):
        from backend.speech.transcriber import arabic_selection
        with patch.dict(os.environ, {"WOL_ARABIC_WHISPER": "base"}):
            self.assertIsNone(arabic_selection())
        with patch.dict(os.environ, {"WOL_ARABIC_WHISPER": "small"}):
            self.assertEqual(arabic_selection()[1], "faster-whisper-small")
        with patch.dict(os.environ, {"WOL_ARABIC_WHISPER": "turbo"}), self.assertRaises(ValueError):
            arabic_selection()
        disabled = SpeechTranscriber(self.base, "faster-whisper-base", arabic=None)
        self.assertEqual(disabled.transcribe(b"audio", language="ar").model, "faster-whisper-base")
