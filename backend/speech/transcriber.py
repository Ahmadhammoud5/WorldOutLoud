"""Offline, CPU-only transcription using the project's existing Whisper Base."""

import logging
from io import BytesIO
from itertools import chain
from pathlib import Path
from threading import Lock
from time import perf_counter

import av
import numpy as np
from faster_whisper import WhisperModel

from backend.schemas import TranscriptionResponse

logger = logging.getLogger(__name__)

LOCAL_MODEL_PATH = Path(__file__).resolve().parents[2] / "models" / "whisper-base"
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECONDS = 60
SAMPLE_RATE = 16000


class TranscriptionError(Exception):
    """An audio or model error suitable for an API response."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


def decode_audio(data: bytes) -> np.ndarray:
    """Decode to mono float32, stopping if decoded audio exceeds one minute."""
    chunks = []
    samples = 0
    try:
        with av.open(BytesIO(data), mode="r") as container:
            if not container.streams.audio:
                raise ValueError("No audio stream")
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=SAMPLE_RATE)
            # None flushes any samples buffered by the resampler.
            for frame in chain(container.decode(audio=0), [None]):
                for resampled in resampler.resample(frame):
                    chunk = resampled.to_ndarray().reshape(-1)
                    samples += chunk.size
                    if samples > MAX_AUDIO_SECONDS * SAMPLE_RATE:
                        raise TranscriptionError(413, "Audio must be at most 60 seconds long.")
                    chunks.append(chunk)
    except (av.error.FFmpegError, OSError, ValueError, EOFError) as exc:
        raise TranscriptionError(
            400, "Invalid or unreadable audio. Try a WAV, MP3, M4A, FLAC, OGG, or WebM recording."
        ) from exc

    if not samples:
        raise TranscriptionError(400, "The file contains no audio samples.")
    audio = np.concatenate(chunks)
    if not np.isfinite(audio).all():
        raise TranscriptionError(400, "The recording contains invalid audio samples.")
    return audio


class SpeechTranscriber:
    model_name = "faster-whisper-base"

    def __init__(self, model_path: Path = LOCAL_MODEL_PATH) -> None:
        self.model_path = model_path
        self._model = None
        self._lock = Lock()

    def _get_model(self) -> WhisperModel:
        # Called under the lock. Requiring the tokenizer prevents the SDK's
        # fallback to downloading a tokenizer when local files are incomplete.
        if self._model is None:
            required = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
            if not all(
                (self.model_path / name).is_file() and (self.model_path / name).stat().st_size > 0
                for name in required
            ):
                raise TranscriptionError(
                    503, "Local Whisper Base files are missing or incomplete in models/whisper-base/."
                )
            try:
                self._model = WhisperModel(
                    str(self.model_path),
                    device="cpu",
                    compute_type="int8",
                    cpu_threads=4,
                    num_workers=1,
                    local_files_only=True,
                )
            except Exception as exc:
                logger.exception("Could not load local Whisper Base")
                raise TranscriptionError(503, "Could not load local Whisper Base. Check server logs.") from exc
        return self._model

    def transcribe(self, data: bytes) -> TranscriptionResponse:
        if not data:
            raise TranscriptionError(400, "The audio file is empty.")
        if len(data) > MAX_AUDIO_BYTES:
            raise TranscriptionError(413, "Audio file must be at most 10 MiB.")

        started = perf_counter()
        # One transcription at a time per process; also prevents duplicate model loads.
        with self._lock:
            audio = decode_audio(data)
            text = ""
            language = None
            if np.any(audio):
                model = self._get_model()
                try:
                    segments, info = model.transcribe(
                        audio,
                        task="transcribe",
                        language=None,
                        beam_size=1,
                        best_of=1,
                        temperature=0.0,
                        condition_on_previous_text=False,
                        vad_filter=False,
                    )
                    # Whisper returns a generator: inference finishes during iteration.
                    text = " ".join(segment.text.strip() for segment in segments).strip()
                    language = info.language if text else None
                except Exception as exc:
                    logger.exception("Whisper transcription failed")
                    raise TranscriptionError(500, "Transcription failed. Check server logs and retry.") from exc

        return TranscriptionResponse(
            text=text,
            language=language,
            transcription_seconds=round(perf_counter() - started, 3),
        )
