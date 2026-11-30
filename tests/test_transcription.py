"""Offline transcription tests: real audio decoding, mocked Whisper inference."""

import unittest
import wave
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import current_thread
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from fastapi.testclient import TestClient

from backend.main import app
from backend.speech.transcriber import MAX_AUDIO_BYTES, SpeechTranscriber


def make_audio(seconds=0.25, sample_rate=16000, channels=1, silent=False):
    samples = np.arange(int(seconds * sample_rate))
    signal = np.zeros(samples.size) if silent else np.sin(2 * np.pi * 440 * samples / sample_rate) * 8000
    pcm = np.repeat(signal.astype("<i2"), channels)
    output = BytesIO()
    with wave.open(output, "wb") as recording:
        recording.setnchannels(channels)
        recording.setsampwidth(2)
        recording.setframerate(sample_rate)
        recording.writeframes(pcm.tobytes())
    return output.getvalue()


class TranscriptionTests(unittest.TestCase):
    def setUp(self):
        # CPU path pinned here; GPU selection/fallback is tested in WhisperDeviceTests.
        self.enterContext(patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "cpu"}))
        self.model_path = Path(self.enterContext(TemporaryDirectory()))
        for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt"):
            (self.model_path / name).write_bytes(b"mock model fixture")
        self.model = Mock()
        self.model.transcribe.side_effect = lambda *args, **kwargs: (
            iter([SimpleNamespace(text=" Hello "), SimpleNamespace(text=" world. ")]),
            SimpleNamespace(language="en"),
        )
        self.model_factory = self.enterContext(
            patch("backend.speech.transcriber.WhisperModel", return_value=self.model)
        )
        self.transcriber = SpeechTranscriber(self.model_path)
        self.enterContext(patch("backend.main.SpeechTranscriber", return_value=self.transcriber))
        self.client = self.enterContext(TestClient(app))
        self.audio = make_audio()

    def transcribe(self, data=None, content_type="audio/wav"):
        return self.client.post(
            "/transcribe",
            files={"audio": ("question.wav", self.audio if data is None else data, content_type)},
        )

    def test_text_detected_language_and_full_elapsed_time(self):
        with patch("backend.speech.transcriber.perf_counter", side_effect=[10, 12.34567]):
            response = self.transcribe()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"text": "Hello world.", "language": "en", "transcription_seconds": 2.346},
        )

    def test_local_cpu_int8_settings_and_lazy_model_reuse(self):
        self.model_factory.assert_not_called()
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.model_factory.assert_not_called()
        self.assertEqual(self.transcribe().status_code, 200)
        self.assertEqual(self.transcribe().status_code, 200)
        self.model_factory.assert_called_once_with(
            str(self.model_path), device="cpu", compute_type="int8", cpu_threads=4,
            num_workers=1, local_files_only=True,
        )
        options = self.model.transcribe.call_args.kwargs
        self.assertEqual(options["task"], "transcribe")
        self.assertIsNone(options["language"])
        self.assertFalse(options["vad_filter"])

    def test_decodes_and_resamples_stereo_audio(self):
        response = self.transcribe(make_audio(sample_rate=48000, channels=2))
        self.assertEqual(response.status_code, 200)
        waveform = self.model.transcribe.call_args.args[0]
        self.assertEqual(waveform.ndim, 1)
        self.assertEqual(waveform.dtype, np.float32)
        self.assertEqual(waveform.size, 4000)

    def test_missing_audio(self):
        self.assertEqual(self.client.post("/transcribe").status_code, 422)
        self.model_factory.assert_not_called()

    def test_json_instead_of_file(self):
        response = self.client.post("/transcribe", json={"audio": "question.wav"})
        self.assertEqual(response.status_code, 422)
        self.model_factory.assert_not_called()

    def test_empty_file(self):
        self.assertEqual(self.transcribe(b"").status_code, 400)
        self.model_factory.assert_not_called()

    def test_fake_audio_is_rejected_by_content(self):
        self.assertEqual(self.transcribe(b"This is not audio.").status_code, 400)
        self.model_factory.assert_not_called()

    def test_unreadable_audio(self):
        self.assertEqual(self.transcribe(b"RIFF\x00\x00\x00\x00WAVE").status_code, 400)
        self.model_factory.assert_not_called()

    def test_recording_without_samples(self):
        self.assertEqual(self.transcribe(make_audio(seconds=0)).status_code, 400)
        self.model_factory.assert_not_called()

    def test_audio_size_limit(self):
        self.assertEqual(self.transcribe(b"x" * (MAX_AUDIO_BYTES + 1)).status_code, 413)
        self.model_factory.assert_not_called()

    def test_duration_limit(self):
        with patch("backend.speech.transcriber.MAX_AUDIO_SECONDS", 0.1):
            self.assertEqual(self.transcribe().status_code, 413)
        self.model_factory.assert_not_called()

    def test_silent_recording_has_no_invented_language_or_text(self):
        response = self.transcribe(make_audio(silent=True))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], "")
        self.assertIsNone(response.json()["language"])
        self.model_factory.assert_not_called()

    def test_no_recognized_speech(self):
        self.model.transcribe.side_effect = None
        self.model.transcribe.return_value = (iter([]), SimpleNamespace(language="en"))
        response = self.transcribe()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], "")
        self.assertIsNone(response.json()["language"])

    def test_generic_upload_mime_type_is_accepted(self):
        self.assertEqual(self.transcribe(content_type="application/octet-stream").status_code, 200)

    def test_missing_local_model_never_invokes_loader(self):
        (self.model_path / "model.bin").unlink()
        response = self.transcribe()
        self.assertEqual(response.status_code, 503)
        self.assertIn("models/whisper-base", response.json()["detail"])
        self.model_factory.assert_not_called()

    def test_missing_tokenizer_never_invokes_downloading_fallback(self):
        (self.model_path / "tokenizer.json").unlink()
        self.assertEqual(self.transcribe().status_code, 503)
        self.model_factory.assert_not_called()

    def test_empty_model_file_never_invokes_loader(self):
        (self.model_path / "config.json").write_bytes(b"")
        self.assertEqual(self.transcribe().status_code, 503)
        self.model_factory.assert_not_called()

    def test_model_load_error_is_actionable_and_can_be_retried(self):
        self.model_factory.side_effect = RuntimeError("private path or runtime details")
        with self.assertLogs("backend.speech.transcriber", level="ERROR"):
            response = self.transcribe()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.text)
        self.model_factory.side_effect = None
        self.assertEqual(self.transcribe().status_code, 200)

    def test_transcription_error_does_not_expose_internal_details(self):
        self.model.transcribe.side_effect = RuntimeError("private runtime details")
        with self.assertLogs("backend.speech.transcriber", level="ERROR"):
            response = self.transcribe()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private runtime details", response.text)

    def test_errors_during_lazy_segment_iteration_are_handled(self):
        def failing_segments():
            yield SimpleNamespace(text="Partial text")
            raise RuntimeError("inference failed during iteration")

        self.model.transcribe.side_effect = None
        self.model.transcribe.return_value = (failing_segments(), SimpleNamespace(language="en"))
        with self.assertLogs("backend.speech.transcriber", level="ERROR"):
            self.assertEqual(self.transcribe().status_code, 500)

    def test_decoding_and_inference_run_in_worker_thread(self):
        request_threads = []
        original = self.transcriber.transcribe

        def tracked(data):
            request_threads.append(current_thread().name)
            return original(data)

        with patch.object(self.transcriber, "transcribe", side_effect=tracked):
            self.assertEqual(self.transcribe().status_code, 200)
        self.assertIn("worker", request_threads[0].lower())


if __name__ == "__main__":
    unittest.main()


class WhisperDeviceTests(unittest.TestCase):
    def test_gpu_is_used_when_available_and_cpu_otherwise(self):
        from backend.speech import transcriber as module
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "auto"}), patch.dict(module._GPU_STATE, {"usable": True}):
            self.assertEqual(module.whisper_device(), ("cuda", "int8_float16"))
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "auto"}), patch.dict(module._GPU_STATE, {"usable": False}):
            self.assertEqual(module.whisper_device(), ("cpu", "int8"))
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "cpu"}), patch.dict(module._GPU_STATE, {"usable": True}):
            self.assertEqual(module.whisper_device(), ("cpu", "int8"))

    def test_gpu_load_failure_falls_back_to_the_same_model_on_cpu(self):
        from backend.speech import transcriber as module
        calls = []
        def factory(path, device, **options):
            calls.append(device)
            if device == "cuda":
                raise RuntimeError("cublas64_12.dll not found")
            return Mock()
        # free_gpu_memory is patched: the test must not depend on how much video memory this machine has
        # free right now (with Qwen loaded it was sometimes below the 600 MB rule, making the test flaky).
        with patch.dict("os.environ", {"WOL_WHISPER_DEVICE": "auto"}), patch.dict(module._GPU_STATE, {"usable": True}),                 patch("backend.speech.transcriber.WhisperModel", side_effect=factory), \
                patch("backend.speech.transcriber.free_gpu_memory", return_value=4 * 2**30):
            SpeechTranscriber._load(Path("models/whisper-base"))
            self.assertEqual(calls, ["cuda", "cpu"])
            self.assertFalse(module._GPU_STATE["usable"])
