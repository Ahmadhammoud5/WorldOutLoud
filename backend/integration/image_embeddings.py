"""Image embeddings for visual memory search (CLIP ViT-B/32, int8 ONNX, laptop CPU; 2026-11-28).

What it adds to the multimedia database: every STORED keyframe (already face-redacted, already chosen by Mira's
sharpness / brightness / duplicate selection, already within the session's storage limits) gets one 512-dimensional
CLIP image vector in Mira's ``embeddings`` table. Questions and the Memory screen can then find stored views by
their appearance ("a red chair", "une porte ouverte", "سيارة بيضاء") or by similarity to another view. Live
frames are never embedded; nothing is computed from raw, unredacted pixels.

Models (provisioned separately by ``tools/integration/provision_assistive_models.py``; never downloaded here):
* image: OpenAI CLIP ViT-B/32 vision tower, int8 ONNX export (``Xenova/clip-vit-base-patch32``, MIT);
* text (English, French, Arabic): ``sentence-transformers/clip-ViT-B-32-multilingual-v1`` (Apache-2.0), a
  multilingual DistilBERT trained to map sentences into the SAME space as CLIP ViT-B/32's text tower; mean pooling
  + its 768 -> 512 dense layer are applied here (NumPy, no new package). Measured: as good as CLIP's own English
  text tower for English (hybrid top-1 0.92 both), far better for French/Arabic, and one encoder instead of two
  saves 52 MB of RAM (docs/evaluation/VISUAL_EMBEDDINGS.md).
Never compare these vectors with E5 vectors (different models, different spaces): E5 stays the sign-text search.

Resource rules (docs/evaluation/VISUAL_EMBEDDINGS.md): CPU only (ONNX Runtime, 1 thread, below-normal thread priority), at most
one image job at a time from a bounded queue, deferred while the user speaks, a question is answered, an urgent
warning was just raised, frame processing falls behind, the CPU is saturated or free RAM is low. Results are written
by the session worker thread (single database connection), never by this module. Disabled with
``WOL_IMAGE_EMBEDDINGS=0``; a missing model, a failed load or a failed job only reduces search coverage.
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
import json
import logging
import os
from pathlib import Path
import struct
import threading
import time
from typing import Callable

import numpy as np

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2] / "models" / "embeddings"
CLIP_DIR = ROOT / "clip-vit-b32"
IMAGE_MODEL = CLIP_DIR / "vision_model_quantized.onnx"
MULTI_DIR = ROOT / "clip-b32-multilingual"
MULTI_MODEL = MULTI_DIR / "model_quint8_avx2.onnx"
MULTI_TOKENIZER = MULTI_DIR / "tokenizer.json"
MULTI_DENSE = MULTI_DIR / "dense_model.safetensors"

# Stored with every vector; search only compares vectors of exactly this model and revision.
MODEL_ID = "openai-clip-vit-b32-int8"
REVISION = "xenova-6b7c5237"   # Hugging Face revision of the image export (data/runtime/visual-embedding-sources.json)
NORMALIZATION = "l2"
DIMENSIONS = 512
SIZE = 224
MEAN = np.array([0.48145466, 0.4578275, 0.40821073], np.float32)
STD = np.array([0.26862954, 0.26130258, 0.27577711], np.float32)
MULTI_TOKENS = 128

QUEUE_LIMIT = 24          # stored frames waiting for an embedding (older ones are re-found later by the backfill)
# The job thread already runs at the LOWEST priority, so the OS gives live work the CPU first; these gates only stop
# it when the machine is saturated. Measured 2026-11-28: with 85% / one slow frame (300 ms) the indexer almost never
# ran on this laptop (live sessions sit at 75-95% CPU): 1 of 41 stored views embedded in 2.5 minutes.
CPU_BUSY = 97.0           # % whole-machine CPU over the last sampling interval: defer
MIN_FREE_RAM = 500 * 1024 * 1024   # bytes available: defer below this (the image model needs ~84 MB)
FRAME_BEHIND_MS = 500.0   # median of the last 5 live frames above this (the camera path is falling behind): defer
SPEAKING_HOLD = 8.0       # s after the phone reported speech start (/prepare)
URGENT_HOLD = 3.0         # s after an urgent warning
IDLE_UNLOAD = 60.0        # s without image jobs before the image model is released (RAM; measured fully returned)
TEXT_IDLE_UNLOAD = 300.0  # s without a visual query before the text encoder is released
WARM_FREE_RAM = 1024 * 1024 * 1024   # pre-load the text encoder (+128 MB) only with this much RAM free


def enabled() -> bool:
    return os.environ.get("WOL_IMAGE_EMBEDDINGS", "1").strip().lower() not in ("0", "false", "off", "no")


def available() -> bool:
    """Image embeddings can be produced here (feature on and the image model provisioned)."""
    return enabled() and IMAGE_MODEL.is_file()


def text_available(language: str | None = None) -> bool:
    """Descriptions can be searched (English, French, Arabic and others share the multilingual encoder)."""
    return available() and MULTI_MODEL.is_file() and MULTI_TOKENIZER.is_file() and MULTI_DENSE.is_file()


# --- Image preprocessing ----------------------------------------------------------------------------------------
def views(bgr: np.ndarray) -> np.ndarray:
    """Square 224 x 224 RGB views (uint8, n x 224 x 224 x 3) covering the WHOLE frame.

    CLIP's standard centre crop drops 44% of a 16:9 frame (objects at the sides of the view). A landscape or
    portrait frame is therefore covered by two overlapping squares (one at each end); a near-square frame by one.
    The frame's vector is the normalized mean of its view vectors (docs/evaluation/VISUAL_EMBEDDINGS.md, measured against the
    centre crop and a squashed resize). Area interpolation (anti-aliased shrinking)."""
    import cv2
    height, width = bgr.shape[:2]
    side = min(height, width)
    longer = max(height, width)
    offsets = [0] if longer <= 1.15 * side else [0, longer - side]
    out = []
    for offset in offsets:
        crop = bgr[:, offset:offset + side] if width >= height else bgr[offset:offset + side, :]
        small = cv2.resize(crop, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        out.append(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
    return np.stack(out)


def tensor(rgb: np.ndarray) -> np.ndarray:
    """uint8 n x H x W x 3 RGB -> CLIP's normalized float32 n x 3 x H x W."""
    return ((rgb.astype(np.float32) / 255.0 - MEAN) / STD).transpose(0, 3, 1, 2).copy()


def normalized(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, np.float32)
    return vectors / np.maximum(np.linalg.norm(vectors, axis=-1, keepdims=True), 1e-9)


def frame_vector(per_view: np.ndarray) -> np.ndarray:
    """One L2-normalized vector for a frame from its view vectors."""
    return normalized(normalized(per_view).mean(axis=0))


def read_safetensors(path: Path) -> dict[str, np.ndarray]:
    """Minimal reader for the dense layer's float32 tensors (no extra package)."""
    raw = Path(path).read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    header = json.loads(raw[8:8 + size])
    base, tensors = 8 + size, {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        if info["dtype"] != "F32":
            raise ValueError("Unsupported dense dtype")
        start, end = info["data_offsets"]
        tensors[name] = np.frombuffer(raw[base + start:base + end], np.float32).reshape(info["shape"])
    return tensors


def _session(path: Path, threads: int):
    import onnxruntime
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads   # 1: inference runs on the calling (low-priority) thread
    options.inter_op_num_threads = 1
    # No memory arena: measured +84 MB instead of +108 MB for the image model, the same speed, and ALL of it is
    # returned when the session is released (the arena kept 23 MB). RAM is the laptop's tightest resource.
    options.enable_cpu_mem_arena = False
    return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class ImageEncoder:
    """CLIP ViT-B/32 image tower (int8 ONNX, CPU). Thread-safe; loaded on first use."""

    def __init__(self, path: Path = IMAGE_MODEL, threads: int | None = None):
        self.path = Path(path)
        self.threads = threads or int(os.environ.get("WOL_IMAGE_EMBEDDING_THREADS", "1"))
        self.session = None
        self.lock = threading.Lock()
        self.used = time.monotonic()

    def encode(self, rgb_views: np.ndarray) -> np.ndarray:
        """n square RGB uint8 views -> one normalized 512-d frame vector."""
        with self.lock:
            if self.session is None:
                self.session = _session(self.path, self.threads)
            output = self.session.run(None, {"pixel_values": tensor(rgb_views)})[0]
            self.used = time.monotonic()
        return frame_vector(output)

    def release_if_idle(self, idle: float = IDLE_UNLOAD) -> bool:
        with self.lock:
            if self.session is not None and time.monotonic() - self.used >= idle:
                self.session = None
                return True
        return False


class TextEncoder:
    """Descriptions -> CLIP ViT-B/32 space with the multilingual student (any language). Thread-safe; loaded
    lazily and released after TEXT_IDLE_UNLOAD seconds without a query (RAM)."""

    def __init__(self, threads: int = 2):
        self.threads = threads
        self.lock = threading.Lock()
        self.multi = None
        self.used = time.monotonic()

    def loaded(self, language: str | None = None) -> bool:
        return self.multi is not None

    def release_if_idle(self, idle: float = TEXT_IDLE_UNLOAD) -> bool:
        with self.lock:
            if self.multi is not None and time.monotonic() - self.used >= idle:
                self.multi = None
                return True
        return False

    def _load(self):
        if self.multi is None:
            from tokenizers import Tokenizer
            tokenizer = Tokenizer.from_file(str(MULTI_TOKENIZER))
            tokenizer.enable_truncation(MULTI_TOKENS)
            dense = read_safetensors(MULTI_DENSE)
            session = _session(MULTI_MODEL, self.threads)
            self.multi = (session, tokenizer, dense["linear.weight"], dense.get("linear.bias"),
                          {i.name for i in session.get_inputs()})
        return self.multi

    def encode(self, text: str, language: str | None = None) -> np.ndarray:
        with self.lock:
            self.used = time.monotonic()
            session, tokenizer, weight, bias, inputs = self._load()
            encoded = tokenizer.encode(text)
            ids = np.array([encoded.ids], np.int64)
            mask = np.array([encoded.attention_mask], np.int64)
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = session.run(None, feed)[0]
        pooled = (hidden * mask[:, :, None]).sum(axis=1) / np.maximum(mask.sum(axis=1, keepdims=True), 1)
        return normalized(pooled[0] @ weight.T + (0 if bias is None else bias))


# --- Bounded background indexing ---------------------------------------------------------------------------------
def _lower_priority():
    """This thread below normal priority (Windows), so any live work wins the CPU."""
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        kernel.SetThreadPriority(kernel.GetCurrentThread(), -2)   # THREAD_PRIORITY_LOWEST
    except Exception:
        pass


class Indexer:
    """At most one image-embedding job at a time, from a bounded queue, only while ``busy()`` returns None.

    ``busy() -> str | None``: the reason to wait (conversation, speech, urgent warning, CPU, RAM, camera), measured
    by the caller. ``pump()`` is called from the session worker: it returns finished (sid, frame_id, vector, ms)
    results for the worker to store, and starts the next job when allowed."""

    def __init__(self, busy: Callable[[], str | None], encoder: ImageEncoder | None = None, limit: int = QUEUE_LIMIT):
        self.busy, self.limit = busy, limit
        self.encoder = encoder or shared_image_encoder()
        self.queue: deque = deque()
        self.running: tuple[str, int, Future] | None = None
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-image-embedding",
                                           initializer=_lower_priority)
        self.stats = {"queued": 0, "embedded": 0, "failed": 0, "dropped_full": 0, "dropped_deleted": 0,
                      "deferred": {}, "job_ms": []}
        self.last_reason: str | None = None

    def enqueue(self, sid: str, frame_id: int, bgr: np.ndarray) -> bool:
        """Queue one stored, redacted frame. Prepares its small views now (~1 ms) so no full frame is kept."""
        if any(item[1] == frame_id for item in self.queue) or (self.running and self.running[1] == frame_id):
            return False
        if len(self.queue) >= self.limit:
            self.queue.popleft()           # the oldest waits for the backfill instead; never block the live path
            self.stats["dropped_full"] += 1
        self.queue.append((sid, frame_id, views(bgr)))
        self.stats["queued"] += 1
        return True

    def forget(self, sid: str):
        """Session stopped or deleted: its waiting jobs are discarded (a running one is discarded on completion)."""
        before = len(self.queue)
        self.queue = deque(item for item in self.queue if item[0] != sid)
        self.stats["dropped_deleted"] += before - len(self.queue)

    def discard(self, frame_ids: set[int]):
        """Frames pruned from rolling memory: their waiting jobs are dropped."""
        if frame_ids:
            before = len(self.queue)
            self.queue = deque(item for item in self.queue if item[1] not in frame_ids)
            self.stats["dropped_deleted"] += before - len(self.queue)

    def idle(self) -> bool:
        return self.running is None and not self.queue

    def pump(self) -> list[tuple[str, int, np.ndarray, float]]:
        finished = []
        if self.running is not None and self.running[2].done():
            sid, frame_id, future = self.running
            self.running = None
            try:
                vector, ms = future.result()
                finished.append((sid, frame_id, vector, ms))
                self.stats["embedded"] += 1
                self.stats["job_ms"] = (self.stats["job_ms"] + [ms])[-200:]
            except Exception as exc:   # type only: never private content
                self.stats["failed"] += 1
                logger.error("Image embedding failed: %s", type(exc).__name__)
        if self.running is None and self.queue:
            reason = self.busy()
            self.last_reason = reason
            if reason is not None:
                self.stats["deferred"][reason] = self.stats["deferred"].get(reason, 0) + 1
                if reason == "memory":   # the machine is short of RAM: give the image model back at once
                    self.encoder.release_if_idle(0)
                    if _text is not None:
                        _text.release_if_idle(0)
            else:
                sid, frame_id, pixels = self.queue.popleft()
                self.running = (sid, frame_id, self.executor.submit(self._run, pixels))
        elif self.running is None:
            self.encoder.release_if_idle()
            if _text is not None:
                _text.release_if_idle()
        return finished

    def _run(self, pixels: np.ndarray):
        started = time.perf_counter()
        vector = self.encoder.encode(pixels)
        return vector, round((time.perf_counter() - started) * 1000, 1)

    def report(self) -> dict:
        ms = sorted(self.stats["job_ms"])
        return {"waiting": len(self.queue), "running": self.running is not None, "queued": self.stats["queued"],
                "embedded": self.stats["embedded"], "failed": self.stats["failed"],
                "dropped_full": self.stats["dropped_full"], "dropped_deleted": self.stats["dropped_deleted"],
                "deferred": dict(self.stats["deferred"]), "last_wait_reason": self.last_reason,
                "job_ms_median": ms[len(ms) // 2] if ms else None, "job_ms_max": ms[-1] if ms else None,
                "model_loaded": self.encoder.session is not None}

    def close(self):
        self.queue.clear()
        self.executor.shutdown(wait=False, cancel_futures=True)


# --- Process-wide state shared with the HTTP routes ---------------------------------------------------------------
_speech_started = -1e9
_text: TextEncoder | None = None
_image: ImageEncoder | None = None
_text_lock = threading.Lock()


def shared_image_encoder() -> ImageEncoder:
    """One image session per process (background indexer and "similar to my current view" share it)."""
    global _image
    with _text_lock:
        if _image is None:
            _image = ImageEncoder()
        return _image


def encoder_kind(language: str | None = None) -> str:
    """The query encoder (one for every language; kept as a name so thresholds stay tied to the model)."""
    return "multilingual"


def speech_started():
    """The phone reported that the user started speaking (POST /prepare): image jobs wait meanwhile."""
    global _speech_started
    _speech_started = time.monotonic()


def user_speaking(now: float | None = None) -> bool:
    return (time.monotonic() if now is None else now) - _speech_started < SPEAKING_HOLD


def text_encoder() -> TextEncoder | None:
    """Process-wide text encoder, or None when no text tower is provisioned."""
    global _text
    if not text_available():
        return None
    with _text_lock:
        if _text is None:
            _text = TextEncoder()
        return _text


def warm_text(language: str | None):
    """Load the query encoder for ``language`` in the background (first load ~1 s must not stall a question)."""
    encoder = text_encoder()
    if encoder is None or encoder.loaded(language) or not text_available(language):
        return
    if free_ram() is not None and free_ram() < WARM_FREE_RAM:
        return   # short of RAM: load on the first appearance question instead (that question uses object/time rules)

    def load():
        try:
            encoder.encode("warm", language)
        except Exception as exc:
            logger.error("Image-search text encoder warm-up failed: %s", type(exc).__name__)
    threading.Thread(target=load, name="wol-image-text-warmup", daemon=True).start()


def free_ram() -> int | None:
    try:
        import psutil
    except ImportError:
        return None
    return psutil.virtual_memory().available


def system_pressure() -> str | None:
    """'cpu' or 'memory' when the machine is under pressure, else None (psutil when importable)."""
    try:
        import psutil
    except ImportError:
        return None
    if psutil.virtual_memory().available < MIN_FREE_RAM:
        return "memory"
    if psutil.cpu_percent(interval=None) > CPU_BUSY:
        return "cpu"
    return None
