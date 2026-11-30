"""Offline, CPU-only transcription using a locally provisioned Whisper model (Base by default)."""

import gc
import logging
import os
import re
from io import BytesIO
from itertools import chain
from pathlib import Path
from threading import Lock
from time import monotonic, perf_counter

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


_GPU_STATE = {"usable": None}


def whisper_device() -> tuple[str, str]:
    """(device, compute type) for CTranslate2. ``WOL_WHISPER_DEVICE``: auto (default), cpu, cuda.

    auto uses the GPU only when CTranslate2 sees a CUDA device and the CUDA 12 cuBLAS library is
    loadable: from PATH, ``WOL_CUDA_LIBS``, or the copy installed with the local Ollama runtime
    (no download). int8_float16 keeps the same int8 weights as the CPU path (measured identical
    transcript; Whisper Base 0.11 s vs 1.4 s CPU on the RTX 3060). Any GPU failure falls back to
    the same model on CPU and is reported per answer.
    """
    choice = os.environ.get("WOL_WHISPER_DEVICE", "auto")
    if choice not in ("auto", "cpu", "cuda"):
        raise ValueError("WOL_WHISPER_DEVICE must be auto, cpu or cuda")
    if choice == "cpu" or _GPU_STATE["usable"] is False:
        return "cpu", "int8"
    if _GPU_STATE["usable"] is None:
        _GPU_STATE["usable"] = _cuda_ready()
    return ("cuda", "int8_float16") if _GPU_STATE["usable"] else ("cpu", "int8")


def _device(model) -> str:
    inner = getattr(model, "model", None)
    return str(getattr(inner, "device", None) or getattr(model, "device", None) or "cpu")


def _cuda_ready() -> bool:
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() < 1:
            return False
        if os.name == "nt":
            import ctypes
            candidates = [os.environ.get("WOL_CUDA_LIBS", ""),
                          os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Ollama", "lib", "ollama", "cuda_v12")]
            for folder in candidates:
                if folder and os.path.isfile(os.path.join(folder, "cublas64_12.dll")):
                    os.add_dll_directory(folder)
                    os.environ["PATH"] = folder + os.pathsep + os.environ.get("PATH", "")
                    break
            ctypes.WinDLL("cublas64_12.dll")
        return True
    except Exception:  # no CUDA runtime: CPU is used and reported
        return False


ARABIC_MIN_VRAM = 900 * 1024 * 1024
WHISPER_MIN_VRAM = 600 * 1024 * 1024  # free video memory required to put Whisper on the GPU
# Video memory the resident Base model would give back if unloaded (int8_float16 weights + buffers).
BASE_RESIDENT_VRAM = 250 * 1024 * 1024
# After "Small does not fit", Arabic questions use Base without re-checking for this long: each check
# unloaded and reloaded Base and ran nvidia-smi, measured ~1 s added to EVERY Arabic question.
ARABIC_RECHECK_SECONDS = 30.0


def free_gpu_memory() -> int | None:
    """Free memory of GPU 0 in bytes via nvidia-smi, or None if unknown."""
    try:
        import subprocess
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.split()
        return int(float(out[0])) * 1024 * 1024 if out else None
    except Exception:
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


SUPPORTED_LANGUAGES = ("en", "fr", "ar")
# Automatic mode: the session language the person selected weighs this much more than Whisper's raw probability
# (a tie-breaker for short or accented questions; a confidently detected other language still wins).
PRIOR_WEIGHT = 3.0
# Whisper's probability for a supported language above which the selected language is not consulted.
CONFIDENT = 0.5
# When Whisper names an unsupported language, English or French below this probability is not real evidence.
LATIN_PLAUSIBLE = 0.2
_ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN_LETTER = re.compile(r"[A-Za-zÀ-ɏ]")


def choose_language(detected: str | None, probabilities: dict, text: str, prior: str | None = None,
                    allowed: tuple = SUPPORTED_LANGUAGES) -> str | None:
    """Spoken language in automatic mode, restricted to the languages WorldOutLoud answers in. Evidence, strongest first:

    1. Arabic letters in the transcript: Arabic (Whisper sometimes names the language wrongly but writes Arabic).
    2. A transcript that reads clearly as French or English (function words, backend/integration/language.py): that
       language. What the person actually said outranks the language selected in Settings.
    3. Whisper named a language WorldOutLoud does not answer in, and English/French are implausible (< LATIN_PLAUSIBLE):
       the more likely of French and Arabic (short Lebanese questions; the session language must not decide).
    4. A confident Whisper detection (>= CONFIDENT) among ``allowed``.
    5. Only then the selected session language (``prior``) breaks the tie, weighted PRIOR_WEIGHT times. (Decoding the
       audio in each language and keeping the best log-probability was measured too: 1 of 2 residual cases, at two
       extra decodes; not kept.)

    Measured (docs/evaluation/PERFORMANCE.md §11-12): short Lebanese questions came back as Latin, Spanish or Portuguese, and
    every non-supported pick produced an English answer; the first version of this rule let the selected language
    outweigh a moderately confident French detection, so French could be answered in English."""
    arabic, latin = len(_ARABIC_LETTER.findall(text or "")), len(_LATIN_LETTER.findall(text or ""))
    first = re.search(r"[^\W\d_]", text or "")
    # Mixed Lebanese questions ("شو في on my right?", "وين الـ door؟"): Arabic when Arabic letters dominate, when Whisper
    # itself heard Arabic, or when the question starts in Arabic (borrowed English/French object names stay quoted).
    if "ar" in allowed and arabic and (arabic >= latin or detected == "ar" or (first and _ARABIC_LETTER.match(first.group()))):
        return "ar"
    from backend.integration.language import written_language
    written = written_language(text)
    if written in allowed:
        return written
    known = {code: float(probabilities.get(code, 0.0)) for code in allowed}
    if ("ar" in allowed and detected not in SUPPORTED_LANGUAGES
            and max((known.get(code, 0.0) for code in ("en", "fr") if code in allowed), default=0.0) < LATIN_PLAUSIBLE):
        # Whisper could not place the speech (it named Latin, Spanish, Portuguese...), the transcript does not read as
        # English or French, and neither has a real probability. English is Whisper's strongest language (noisy
        # English questions were never named another language); French is often heard as Spanish/Italian, Lebanese
        # Arabic as Latin/Portuguese/Spanish. The more likely of French and Arabic, never the selected session
        # language: that turned "شو في قدامي؟" (la 0.13, ar 0.13, fr 0.07, en 0.06 x 3) into an English answer.
        # Measured (docs/evaluation/PERFORMANCE.md §13): 345/360 decisions correct vs 315/360 before, French unchanged or better.
        return "fr" if "fr" in allowed and known.get("fr", 0.0) > known.get("ar", 0.0) else "ar"
    best = max(known, key=known.get) if known else None
    if best is not None and known[best] >= CONFIDENT:
        return best
    scores = {code: value * (PRIOR_WEIGHT if code == prior else 1.0) for code, value in known.items()}
    if any(scores.values()):
        return max(scores, key=scores.get)
    return detected if detected in allowed else (prior if prior in allowed else None)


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
        self._arabic_low_until = 0.0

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
        device, compute = whisper_device()
        if device == "cuda":
            free = free_gpu_memory()
            if free is not None and free < WHISPER_MIN_VRAM:
                # Qwen (loaded first) must stay fully on the GPU: a split Qwen answer took 15 s.
                logger.warning("Whisper on CPU: only %d MB of video memory free", free // 2**20)
                device = "cpu"
        if device == "cuda":
            try:
                return WhisperModel(str(path), device="cuda", compute_type=compute,
                                    num_workers=1, local_files_only=True)
            except Exception as exc:  # e.g. missing CUDA library or out of GPU memory
                logger.warning("Whisper GPU load failed (%s); using CPU", type(exc).__name__)
                _GPU_STATE["usable"] = False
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
        elif monotonic() < self._arabic_low_until:
            note = "arabic_model_skipped_low_memory"  # decided moments ago; keep Base resident
        elif (early := self._gpu_too_full_for_arabic()) is not None:
            note = early
        else:
            self._release()  # free the primary model before measuring/allocating
            available, commit = available_memory(), available_commit()
            required = (path / "model.bin").stat().st_size + ARABIC_MEMORY_MARGIN
            vram = free_gpu_memory() if whisper_device()[0] == "cuda" else None
            if vram is not None:
                # GPU: the weights live in VRAM; host RAM need is small (measured). Next to the
                # resident Qwen (~4.7 GB of 6 GB) Small must still fit in free video memory.
                low = vram < ARABIC_MIN_VRAM or (available is not None and available < ARABIC_MEMORY_MARGIN)
            else:
                low = (available is not None and available < required) or (commit is not None and commit < ARABIC_MIN_COMMIT)
            if low:
                note = "arabic_model_skipped_low_memory"
                self._arabic_low_until = monotonic() + ARABIC_RECHECK_SECONDS
            else:
                try:
                    return self._activate(path), name, None
                except Exception:
                    logger.exception("Could not load Arabic Whisper model %s", path.name)
                    self._release()
                    note = "arabic_model_load_failed"
        logger.warning("Arabic speech model unavailable (%s); using %s", note, self.model_name)
        return self._get_model(), self.model_name, note

    def _gpu_too_full_for_arabic(self) -> str | None:
        """On the GPU, decide BEFORE unloading Base: if Small cannot fit even with Base's share
        freed, return the low-memory note (Base stays resident); otherwise None."""
        if whisper_device()[0] != "cuda":
            return None
        vram = free_gpu_memory()
        if vram is None:
            return None
        resident = BASE_RESIDENT_VRAM if self._model is not None and _device(self._model) == "cuda" else 0
        if vram + resident < ARABIC_MIN_VRAM:
            self._arabic_low_until = monotonic() + ARABIC_RECHECK_SECONDS
            return "arabic_model_skipped_low_memory"
        return None

    def transcribe(self, data: bytes, *, language: str | None = None, allowed: tuple | None = None,
                   prior: str | None = None) -> TranscriptionResponse:
        """``language``: forced language (hint). Without it Whisper detects the language; with ``allowed`` the result
        is restricted to those languages (``choose_language``, ``prior`` = the session language) and the audio is
        transcribed again in the chosen language when Whisper had picked another one."""
        if language not in {None,'en','fr','ar'}:
            raise TranscriptionError(422,'Choose English, French, Arabic or automatic speech recognition.')
        if not data:
            raise TranscriptionError(400, "The audio file is empty.")
        if len(data) > MAX_AUDIO_BYTES:
            raise TranscriptionError(413, "Audio file must be at most 10 MiB.")

        started = perf_counter()
        # One transcription at a time per process; also prevents duplicate model loads.
        waited = monotonic()
        with self._lock:
            locked = monotonic()
            before = self._loaded
            audio = decode_audio(data)
            decoded = monotonic()
            text = ""
            hint=language
            language = None
            used = note = None
            detection = {}
            split = self._split_models() if np.any(audio) and allowed and not hint else None
            if split is not None:
                try:
                    text, language, used = self._split_transcribe(audio, split, allowed, prior, detection)
                except Exception as exc:   # e.g. a GPU runtime error: Base alone below (which can retry on the CPU)
                    logger.warning("Split Whisper transcription failed (%s); using %s", type(exc).__name__, self.model_name)
                    detection.clear(); detection["split_failed"] = type(exc).__name__
                    split, text, language, used = None, "", None, None
            if split is None and np.any(audio):
                if allowed and not hint and self._split_wanted():
                    detection["split_skipped"] = getattr(self, "_split_note", None)
                if hint == "ar" and self.arabic is not None:
                    model, used, note = self._get_arabic_model()
                else:
                    model, used = self._get_model(), self.model_name
                def run(current, forced=None):
                    segments, info = current.transcribe(
                        audio,
                        task="transcribe",
                        language=forced or hint,
                        beam_size=1,
                        best_of=1,
                        temperature=0.0,
                        condition_on_previous_text=False,
                        vad_filter=False,
                    )
                    # Whisper returns a generator: inference finishes during iteration.
                    found = " ".join(segment.text.strip() for segment in segments).strip()
                    if allowed and not (forced or hint):
                        probabilities = dict(info.all_language_probs or [])
                        detection.update(whisper=info.language, whisper_probability=round(float(info.language_probability or 0), 3),
                                         supported={code: round(float(probabilities.get(code, 0.0)), 3) for code in allowed},
                                         prior=prior, chosen=None, redecoded=False)
                    if found and allowed and not (forced or hint):
                        chosen = choose_language(info.language, dict(info.all_language_probs or []), found, prior, allowed)
                        detection["chosen"] = chosen
                        if chosen and chosen != info.language:
                            # Whisper decoded in a language WorldOutLoud does not answer in (or the weaker one):
                            # decode once more in the chosen language so the question text matches the answer language.
                            again, _ = run(current, chosen)
                            detection["redecoded"] = True
                            return again or found, chosen
                    return found, ((forced or info.language) if found else None)
                try:
                    text, language = run(model)
                except Exception as exc:
                    if _device(model) != "cuda":
                        logger.exception("Whisper transcription failed")
                        raise TranscriptionError(500, "Transcription failed. Check server logs and retry.") from exc
                    # GPU runtime failure: same model and audio once more on CPU (reported).
                    logger.warning("Whisper GPU transcription failed (%s); retrying on CPU", type(exc).__name__)
                    _GPU_STATE["usable"] = False
                    path = self._loaded
                    self._release(); self._wrappers.pop(path, None)
                    try:
                        model = self._activate(path)
                        text, language = run(model)
                    except Exception as retry:
                        logger.exception("Whisper transcription failed")
                        raise TranscriptionError(500, "Transcription failed. Check server logs and retry.") from retry

        loaded_now = self._loaded is not None and self._loaded != before
        return TranscriptionResponse(
            text=text,
            language=language,
            transcription_seconds=round(perf_counter() - started, 3),
            model=used,
            model_note=note,
            device=None if used is None else ("gpu" if _device(self._model) == "cuda" else "cpu"),
            # Where the time went: waiting for another transcription/warm-up, audio decoding, model.
            breakdown={"wait": round(locked - waited, 3), "decode": round(decoded - locked, 3), "model_loaded_now": loaded_now,
                       "model": round(monotonic() - decoded, 3), "audio_seconds": round(len(audio) / SAMPLE_RATE, 2)},
            detection=detection or None,
        )

    # --- Automatic mode on the GPU: Base (CPU) detects the language, Small (GPU) writes the question ------------------
    # Measured 2026-11-29 (docs/evaluation/STT_COMPARISON.md, 42 short synthetic questions; RTX 3060 laptop, Qwen resident):
    # Small writing in the detected language: French WER 12.4% -> 4.6%, Lebanese Arabic 75% -> 44%, English unchanged.
    # Small cannot DETECT the language (it labelled the user's consented English recording as Arabic, p = 0.82,
    # docs/evaluation/LOCAL_SPEECH.md), so Base keeps that job, on the CPU (0.35 s; agreed with Base on the GPU on 41/42 clips)
    # because Base and Small do not both fit next to Qwen in 6 GB of video memory, and swapping them per question
    # cost ~1.5 s. Requires CUDA; a CPU-only machine (e.g. a Mac) keeps Base alone (Small on a CPU: ~1.4 s more).
    # OPT-IN (WOL_SPLIT_WHISPER=1). In the fresh 30-question evaluation (2026-11-29, laptop under memory pressure) it
    # made transcription 1.6 s median instead of ~0.3 s, and Base on the CPU (int8) named three short Lebanese questions
    # Italian where Base on the GPU heard Arabic, so they were written and answered in French.
    def _split_wanted(self) -> bool:
        return (self.arabic is not None and os.environ.get("WOL_SPLIT_WHISPER", "0") == "1"
                and whisper_device()[0] == "cuda" and _GPU_STATE["usable"])

    def _get_detector(self) -> WhisperModel:
        """Base on the CPU (int8), used only for language detection; kept loaded (~230 MB of RAM)."""
        detector = getattr(self, "_detector", None)
        if detector is None:
            if not self._files_ready(self.model_path):
                raise TranscriptionError(503, f"Local Whisper files are missing or incomplete in models/{self.model_name.removeprefix('faster-')}/.")
            detector = self._detector = WhisperModel(str(self.model_path), device="cpu", compute_type="int8",
                                                     cpu_threads=4, num_workers=1, local_files_only=True)
        return detector

    def _split_models(self):
        """(detector, Small on the GPU, Small's name) or None (then Base alone; the reason is kept in _split_note)."""
        self._split_note = None
        if not self._split_wanted():
            return None
        small, name, note = self._get_arabic_model()
        if note is not None or _device(small) != "cuda":
            self._split_note = note or "small_not_on_gpu"
            return None
        try:
            return self._get_detector(), small, name
        except TranscriptionError:
            raise
        except Exception as exc:   # detector unavailable: Base alone, as before (reported)
            logger.warning("Whisper language detector failed to load (%s)", type(exc).__name__)
            self._split_note = "detector_failed"
            return None

    def _split_transcribe(self, audio, models, allowed, prior, detection):
        detector, small, name = models

        def write(language):
            segments, _ = small.transcribe(audio, task="transcribe", language=language, beam_size=5, best_of=1,
                                           temperature=0.0, condition_on_previous_text=False, vad_filter=False)
            return " ".join(segment.text.strip() for segment in segments).strip()
        # Detection (CPU) runs WHILE Small (GPU) writes in the session's current language, which follows the last clearly
        # spoken question: usually the same language, so the two overlap (detection ~0.35 s, writing ~0.15 s).
        guess = prior if prior in allowed else None
        pool = getattr(self, "_detect_pool", None)
        if pool is None:
            from concurrent.futures import ThreadPoolExecutor
            pool = self._detect_pool = ThreadPoolExecutor(1, thread_name_prefix="whisper-detect")
        pending = pool.submit(detector.detect_language, audio)
        try:
            speculative = write(guess) if guess else None
        finally:
            detected, probability, probabilities = pending.result()
        probabilities = dict(probabilities or [])
        # The same rules as Base alone (choose_language): first without a transcript, then checked with Small's text.
        first = choose_language(detected, probabilities, "", prior, allowed) or guess or allowed[0]
        text = speculative if first == guess else write(first)
        detection["speculative"] = first == guess
        chosen = choose_language(detected, probabilities, text, prior, allowed) if text else first
        detection.update(whisper=detected, whisper_probability=round(float(probability or 0), 3),
                         supported={code: round(float(probabilities.get(code, 0.0)), 3) for code in allowed},
                         prior=prior, chosen=chosen, redecoded=False, detector="base-cpu", writer=name)
        if chosen and chosen != first:
            text = write(chosen) or text
            detection["redecoded"] = True
        return text, (chosen if text else None), name

    def on_gpu(self) -> bool:
        return self._model is not None and _device(self._model) == "cuda"

    def move_to_cpu(self) -> None:
        """Free the GPU for Qwen: later loads use the CPU (same model, about 1 s per question)."""
        with self._lock:
            _GPU_STATE["usable"] = False
            path = self._loaded
            self._release()
            self._wrappers.clear()
            if path is not None:
                try:
                    self._activate(path)
                except Exception as exc:
                    logger.warning("Whisper CPU reload failed: %s", type(exc).__name__)

    def status(self) -> dict:
        return {"model": None if self._loaded is None else self._loaded.name,
                "device": None if self._model is None else ("gpu" if _device(self._model) == "cuda" else "cpu"),
                "gpu_allowed": _GPU_STATE["usable"]}

    def nudge(self) -> None:
        """Run the resident model once on 0.5 s of silence if it is idle (wakes the GPU clocks).

        Never loads or swaps a model and never waits for a real transcription.
        """
        if self._model is None or not self._lock.acquire(blocking=False):
            return
        try:
            list(self._model.transcribe(np.zeros(SAMPLE_RATE // 2, dtype=np.float32), beam_size=1, best_of=1,
                                        temperature=0.0, condition_on_previous_text=False, vad_filter=False)[0])
        except Exception as exc:
            logger.warning("Whisper nudge failed: %s", type(exc).__name__)
        finally:
            self._lock.release()

    def warm(self, language: str | None = None) -> None:
        """Load the model the session will use and run it once on silence (first call is slower).

        Called when a live session starts, so the first question does not pay the load. An
        Arabic session warms the Arabic model (measured first load 5.1 s on the GPU).
        """
        silence = np.zeros(SAMPLE_RATE, dtype=np.float32)
        self.wanted = language  # the newest request wins, whatever order concurrent warm-ups run in
        with self._lock:
            language = getattr(self, "wanted", language)
            try:
                split = self._split_models()   # automatic mode on the GPU: Small writes, Base (CPU) detects
                if split is not None:
                    split[0].detect_language(silence)
                    model = split[1]
                else:
                    model = (self._get_arabic_model()[0] if language == "ar" and self.arabic is not None
                             else self._get_model())
                list(model.transcribe(silence, beam_size=1, best_of=1, temperature=0.0,
                                      condition_on_previous_text=False, vad_filter=False)[0])
            except Exception as exc:  # the first real question reports any error itself
                logger.warning("Whisper warm-up failed: %s", type(exc).__name__)
