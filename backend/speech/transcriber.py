"""Offline, CPU-only transcription using a locally provisioned Whisper model (Base by default)."""

import gc
import logging
import os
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
WHISPER_SIZES = ("base", "small")


def whisper_selection() -> tuple[Path, str]:
    """Opt-in WOL_WHISPER_MODEL=small selects a separately provisioned local model.

    Never downloads; a missing folder reports 503 on first use like Base.
    """
    size = os.environ.get("WOL_WHISPER_MODEL", "base")
    if size not in WHISPER_SIZES:
        raise ValueError("WOL_WHISPER_MODEL must be base or small")
    return LOCAL_MODEL_PATH.with_name(f"whisper-{size}"), f"faster-whisper-{size}"


def arabic_selection() -> tuple[Path, str] | None:
    """Model used ONLY for an explicitly selected Arabic hint (approved 2026-11-14).

    Default ``small``; ``WOL_ARABIC_WHISPER=base`` reverts to the primary model.
    Automatic/English/French never use it, so Small's language detection
    (measured to label the user's English as Arabic) cannot affect them.
    """
    choice = os.environ.get("WOL_ARABIC_WHISPER", "small")
    if choice not in WHISPER_SIZES:
        raise ValueError("WOL_ARABIC_WHISPER must be base or small")
    if choice == "base":
        return None
    return LOCAL_MODEL_PATH.with_name(f"whisper-{choice}"), f"faster-whisper-{choice}"


def available_commit() -> int | None:
    """Windows commit headroom (RAM + page file) in bytes; None elsewhere/unknown.

    CTranslate2/MKL commit far more than the working set (measured: Small
    ~2.4 GB committed vs ~0.4 GB resident), and an exhausted commit limit made a
    real load fail with ``mkl_malloc: failed to allocate memory``.
    """
    if os.name != "nt":
        return None
    try:
        import ctypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                (name, ctypes.c_ulonglong) for name in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                        "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual",
                                                        "ullAvailExtendedVirtual")]
        status = MemoryStatus()
        status.dwLength = ctypes.sizeof(MemoryStatus)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.ullAvailPageFile)
    except (OSError, ValueError, AttributeError):
        pass
    return None


def available_memory() -> int | None:
    """Available physical memory in bytes, or None if the platform cannot say."""
    try:
        if os.name == "nt":
            import ctypes

            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullAvailPhys)
            return None
        return os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, AttributeError):
        return None


REQUIRED_FILES = ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt")
# Measured on the target laptop for Whisper Small int8: working set peaks
# +923 MB while loading (settles ~+360 MB), and process commit rises ~2.4 GB.
# Require physical headroom of file size + margin AND commit headroom before
# switching; otherwise Base transcribes in Arabic and says so.
ARABIC_MEMORY_MARGIN = 512 * 1024 * 1024
ARABIC_MIN_COMMIT = 3 * 1024 ** 3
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

    def __init__(self, model_path: Path = LOCAL_MODEL_PATH, model_name: str | None = None,
                 arabic: tuple[Path, str] | None = None) -> None:
        self.model_path = model_path
        if model_name:
            self.model_name = model_name
        self.arabic = arabic
        # Single model slot: at most one Whisper model's weights are resident.
        # Wrappers are built lazily once and switched with CTranslate2's
        # unload_model()/load_model(); destroying/recreating WhisperModel was
        # measured to leak ~128 MB committed memory per switch on Windows.
        self._wrappers: dict[Path, WhisperModel] = {}
        self._model = None
        self._loaded: Path | None = None
        self._lock = Lock()

    @staticmethod
    def _files_ready(path: Path) -> bool:
        # Requiring the tokenizer prevents the SDK's fallback to downloading
        # a tokenizer when local files are incomplete.
        return all((path / name).is_file() and (path / name).stat().st_size > 0 for name in REQUIRED_FILES)

    def _release(self) -> None:
        """Unload the resident model's weights; its small wrapper is kept for reload."""
        if self._model is not None:
            try:
                self._model.model.unload_model()
            except Exception:
                logger.exception("Could not unload Whisper model %s", self._loaded.name)
                self._wrappers.pop(self._loaded, None)  # drop it entirely instead
            self._model = None
            self._loaded = None
            gc.collect()

    @staticmethod
    def _load(path: Path) -> WhisperModel:
        return WhisperModel(str(path), device="cpu", compute_type="int8", cpu_threads=4,
                            num_workers=1, local_files_only=True)

    def _activate(self, path: Path) -> WhisperModel:
        """Make ``path`` the only resident model (called under the lock). Raises on failure."""
        if self._model is not None and self._loaded == path:
            return self._model
        self._release()
        wrapper = self._wrappers.get(path)
        if wrapper is None:
            wrapper = self._load(path)  # construction loads the weights
            self._wrappers[path] = wrapper
        elif not wrapper.model.model_is_loaded:
            wrapper.model.load_model()
        self._model, self._loaded = wrapper, path
        return wrapper

    def _get_model(self) -> WhisperModel:
        """Primary model (Base by default). Called under the lock."""
        if self._model is None or self._loaded != self.model_path:
            if not self._files_ready(self.model_path):
                raise TranscriptionError(
                    503, f"Local Whisper files are missing or incomplete in models/{self.model_name.removeprefix('faster-')}/."
                )
            try:
                self._activate(self.model_path)
            except Exception as exc:
                logger.exception("Could not load local Whisper model %s", self.model_path.name)
                raise TranscriptionError(503, "Could not load the local Whisper model. Check server logs.") from exc
        return self._model

    def _get_arabic_model(self) -> tuple[WhisperModel, str, str | None]:
        """Arabic-only model, or the primary model with an explicit reason.

        Low memory never crashes the process: the primary model transcribes in
        Arabic instead and the response names the model that actually ran.
        """
        path, name = self.arabic
        if self._model is not None and self._loaded == path:
            return self._model, name, None
        if not self._files_ready(path):
            note = "arabic_model_missing"
        else:
            self._release()  # free the primary model before measuring/allocating
            available, commit = available_memory(), available_commit()
            required = (path / "model.bin").stat().st_size + ARABIC_MEMORY_MARGIN
            if (available is not None and available < required) or (commit is not None and commit < ARABIC_MIN_COMMIT):
                note = "arabic_model_skipped_low_memory"
            else:
                try:
                    return self._activate(path), name, None
                except Exception:
                    logger.exception("Could not load Arabic Whisper model %s", path.name)
                    self._release()
                    note = "arabic_model_load_failed"
        logger.warning("Arabic speech model unavailable (%s); using %s", note, self.model_name)
        return self._get_model(), self.model_name, note

    def transcribe(self, data: bytes, *, language: str | None = None) -> TranscriptionResponse:
        if language not in {None,'en','fr','ar'}:
            raise TranscriptionError(422,'Choose English, French, Arabic or automatic speech recognition.')
        if not data:
            raise TranscriptionError(400, "The audio file is empty.")
        if len(data) > MAX_AUDIO_BYTES:
            raise TranscriptionError(413, "Audio file must be at most 10 MiB.")

        started = perf_counter()
        # One transcription at a time per process; also prevents duplicate model loads.
        with self._lock:
            audio = decode_audio(data)
            text = ""
            hint=language
            language = None
            used = note = None
            if np.any(audio):
                if hint == "ar" and self.arabic is not None:
                    model, used, note = self._get_arabic_model()
                else:
                    model, used = self._get_model(), self.model_name
                try:
                    segments, info = model.transcribe(
                        audio,
                        task="transcribe",
                        language=hint,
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
            model=used,
            model_note=note,
        )
