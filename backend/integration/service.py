"""One serialized model/database owner with bounded admission and explicit scope."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import time
from uuid import uuid4

import numpy as np
from fastapi import HTTPException
from PIL import Image, ImageOps
from io import BytesIO

from backend.assistant.frames import VisualFrame
from backend.images import validate_image
from backend.mira.detectors import Detection
from backend.mira.pipeline import Pipeline
from backend.mira.processing import Config, FrameSelector

logger = logging.getLogger(__name__)
OCR_MAX_PENDING = 2  # stored frames waiting for background OCR; more are kept without text


def read_region(extractor, image, crop):
    """OCR lines of one object region (pixel box) enlarged up to READ_SCALE so its long side reaches READ_LONG px,
    with coordinates mapped back to the full image. A label on a hand-held bottle covers ~10-20% of a 960-pixel
    phone frame: its letters are a few pixels high there, readable once enlarged (2026-11-23)."""
    import cv2
    from ocr import OCRLine
    x1, y1, x2, y2 = (int(round(v)) for v in crop)
    x1, y1 = max(0, x1), max(0, y1)
    region = image[y1:max(y1, y2), x1:max(x1, x2)]
    if region.size == 0:
        return extractor.extract_text(image)
    scale = min(READ_SCALE, max(1.0, READ_LONG / max(region.shape[:2])))
    source = cv2.resize(region, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1.0 else region.copy()
    return [OCRLine(line.text, line.confidence, tuple((x / scale + x1, y / scale + y1) for x, y in line.coordinates))
            for line in extractor.extract_text(source)]


def run_ocr(extractor, image, doors=None, embedder=None, objects=(), crop=None):
    """Background memory path for one stored (redacted) frame: (searchable text, evidence, extras).

    ``crop``: pixel box of a readable object (bottle, book...) read enlarged instead of the whole frame.

    Only when OCR found reliable text: door boxes (``None`` = no door detector), the object the text is
    written on (``carrier``: bottle, box, door, label... from one YOLOE pass plus this frame's YOLO26n
    ``objects``) and a text embedding for event retrieval. Nothing here blocks the live obstacle loop.
    """
    from ocr import build_evidence
    from backend.integration.events import DOOR_CLASSES_FOR_EVENTS, carrier_of, sign_text
    started = time.perf_counter()
    lines = read_region(extractor, image, crop) if crop is not None else extractor.extract_text(image)
    evidence = build_evidence(lines, language=extractor.language, image_size=(image.shape[1], image.shape[0]),
                              processing_seconds=time.perf_counter() - started)
    extras = {"doors": None, "vector": None, "vector_model": None, "carrier": None}
    sign, _, kept = sign_text(evidence)
    if sign:
        found = [(d.label, float(d.confidence), tuple(float(v) for v in d.box), "yolo26n") for d in objects]
        if doors is not None:
            try:
                prompt_free = doors.objects(image)
                extras["doors"] = [box for name, _, box, _ in prompt_free if name.lower() in DOOR_CLASSES_FOR_EVENTS]
                found += prompt_free
            except Exception as exc:  # optional enrichment: the relation stays "unknown"
                logger.error("Door detection failed: %s", type(exc).__name__)
        extras["carrier"] = carrier_of(kept, found, (image.shape[1], image.shape[0]))
        if embedder is not None:
            try:
                from backend.integration.events import classify
                carrier = (extras["carrier"] or {}).get("label")
                prefix = f"{carrier} " if carrier else ""
                extras["vector"] = embedder.embed([f"{prefix}{classify(sign)[0].replace('_', ' ')}: {sign}"])[0]
                extras["vector_model"] = "multilingual-e5-small-int8"
            except Exception as exc:
                logger.error("Text embedding failed: %s", type(exc).__name__)
    # Preserve all raw lines/polygons/confidences in the evidence payload.
    # Low-confidence hypotheses must not become searchable factual text.
    return ' '.join(line.text for line in lines if line.confidence >= OCR_MIN_CONFIDENCE), evidence, extras
from backend.integration.storage import SessionDatabase
from backend.integration.selection import CalibratedFrameSelector

# Current-view questions use the newest quality-checked live camera frame this old
# or younger (capture time), whether or not visual memory selected it for storage.
# The user's turn (speaking / question in progress) holds ordinary obstacle warnings: from speech start at most
# this long without a question (a discarded short sound), and a question at most QUESTION_TURN_MAX.
USER_TURN_HOLD = 10.0
QUESTION_TURN_MAX = 20.0
CURRENT_MAX_AGE = 3.0  # s; frames arrive every ~0.5 s, so an older "current" frame means a stalled stream
FRAME_WAIT = 0.6   # s a frame may wait for a short worker operation before it is dropped
CLOCK_SKEW_LIMIT = 600.0   # s; a phone/laptop clock difference up to this is measured on the first frame (clock_offset)
FIRST_FRAME_AGE = 0.5      # s; age assumed for that first frame (one upload)
SEVERE_BLUR_CONFIDENCE = 0.5   # detections kept from a frame below the absolute sharpness floor
QUESTION_HOLD = 30.0   # s; a question's arrival time anchors frame freshness for at most this long
# Visual memory: new scenes are stored as Mira selects them; an unchanged scene is
# re-stored at most this often. Live questions no longer depend on this heartbeat.
MEMORY_HEARTBEAT = 10.0
# Rolling per-session memory; oldest frames not referenced by a question are pruned.
MEMORY_FRAMES = 100
# Text-free scenes are saved at most this often (object history such as "where was the chair?").
KEYFRAME_INTERVAL = float(os.environ.get("WOL_KEYFRAME_INTERVAL", "20"))  # audits may lower it
NEW_SCENE_GAP = 6.0  # s: a view with new objects or a new scene is stored this soon after the last view (not 20 s)
MEMORY_OBJECT_CONFIDENCE = 0.5  # objects saved with memory frames (Mira's detector threshold)
OCR_MIN_CONFIDENCE = 0.7  # Summary/search policy, not a calibrated accuracy claim.
# Targeted reading of objects that carry text (2026-11-23 iPhone test: a bottle label shown to the camera was never
# remembered). Memory OCR used to run only on the FIRST frame of each new scene, usually blurred while the bottle was
# being raised; the following steady frames were "duplicates" and never read, and generic new views could replace
# it in the OCR queue. Now a steady view of one of these objects is read (its region, enlarged) with priority.
READABLE = {"bottle", "cup", "book", "cell phone", "laptop", "tv", "remote", "wine glass", "vase", "keyboard"}
READ_MIN_AREA = 0.015     # of the frame: smaller objects are too far to read
READ_MIN_CONFIDENCE = 0.35
READ_REPEAT = 3.0         # s between targeted reads of the same object view (bounded OCR work)
READ_DETAIL = 2.5         # s the phone sends full-detail (1280 px) frames after a readable object was seen
READ_LONG, READ_SCALE = 960, 2.5
STEADY_DIFF = 6.0         # mean |difference| (grey levels) of consecutive brightness-normalised 48-px views


def decode_jpeg(data):
    """BGR pixels of an upright JPEG. OpenCV decoding is used unless the file carries an EXIF
    orientation (phones), which PIL applies physically; browser canvas JPEGs carry none."""
    with Image.open(BytesIO(data)) as decoded:
        if decoded.format != "JPEG":
            raise HTTPException(415, "Streaming requires actual JPEG bytes.")
        orientation = decoded.getexif().get(0x0112, 1)
        if orientation not in (None, 1):
            return np.asarray(ImageOps.exif_transpose(decoded).convert("RGB"))[:, :, ::-1].copy()
    import cv2
    bgr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if bgr is None:
        raise HTTPException(415, "Streaming requires actual JPEG bytes.")
    return bgr


def iso(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


@dataclass(frozen=True)
class IntegrationSettings:
    key: str
    detector: str = "yolo26n"
    ocr: bool = True
    lifetime: int = 900

    @classmethod
    def from_env(cls):
        key = os.environ.get("WOL_API_KEY", "")
        if len(key) < 32:
            raise ValueError("WOL_API_KEY requires at least 32 characters")
        detector = os.environ.get("WOL_DETECTOR", "yolo26n")
        if detector not in {"yolo26n", "none"}:
            raise ValueError("WOL_DETECTOR must be yolo26n or none")
        ocr = os.environ.get("WOL_OCR_ENABLED", "1")
        if ocr not in {"0", "1"}:
            raise ValueError("WOL_OCR_ENABLED must be 0 or 1")
        return cls(key, detector, ocr == "1")


class SessionWorker:
    """All methods, including construction/close, run on the same worker thread."""
    visual = None   # image_embeddings.Indexer when provisioned (class default: also safe for partially built workers)
    def __init__(self, settings, database_factory=SessionDatabase, detector_factory=None,
                 extractor_factory=None, clock=time.time, privacy_factory=None):
        self.settings, self.clock = settings, clock
        self.db = database_factory()
        self.pipelines, self.latest, self.extractors = {}, {}, {}
        self.current = {}  # sid -> newest quality-checked live frame (memory only)
        # self.pinned (property): sid -> the live frame pinned when the user paused in a question (memory
        # only; same redacted bytes as `current`). Qwen pre-encodes it: the answer skips ~1.6-2.0 s.
        self.awareness = {}  # sid -> AwarenessTracker (live obstacle alerts, memory only)
        self.motion = {}  # sid -> CameraMotion (previous small grayscale frame only, memory only)
        self.expansion = {}  # sid -> ExpansionEstimator (previous small grayscale frame only, memory only)
        self.privacy_stats = {}  # sid -> counters of redacted / refused frames (no pixels)
        self.memory_stats = {}  # sid -> what the memory path saved and why (counts/bytes only)
        self.ocr_pending = []  # (sid, frame_id, future): background OCR for stored frames
        self.ocr_waiting = {}  # sid -> (language, candidate): newest new view waiting for a free OCR slot
        self.ocr_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-ocr-background")
        # Fast path: object detection, face detection and pose are independent and release the
        # GIL, so they run in parallel (measured 87 -> 59 ms median per frame, docs/evaluation/PERFORMANCE.md).
        self.fast_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="wol-fast")
        threads = os.environ.get("WOL_TORCH_THREADS")
        if threads:  # optional: fewer PyTorch threads leave CPU for Whisper/OCR (docs/evaluation/PERFORMANCE.md)
            import torch
            torch.set_num_threads(int(threads))
        self.alerts = {}  # sid -> recent server-generated alert texts for speech, bounded
        self.alert_audio = {}  # (text, language) -> synthesized WAV, bounded
        self.synthesizer = None
        self.detector = None
        self.extractor_factory = extractor_factory
        self.visual = None  # image_embeddings.Indexer (background image embeddings of stored keyframes) or None
        try:
            # Session credentials intentionally do not survive a server restart.
            # Remove only observations owned by recorded integration sessions.
            for row in self.db.connection.execute("SELECT id FROM wol_sessions").fetchall():
                self.db.delete_session(row["id"])
            if settings.detector != "none":
                if detector_factory is None:
                    os.environ.setdefault("YOLO_CONFIG_DIR", str(Path("data/runtime/ultralytics").resolve()))
                    # No Ultralytics usage analytics or runtime fetches from a private assistant.
                    os.environ["YOLO_OFFLINE"] = "1"
                    from backend.mira.detectors import Detector
                    if not Path("yolo26n.pt").is_file():
                        raise ValueError("Provision local yolo26n.pt before integration startup")
                    detector_factory = lambda: Detector("yolo26n", device="cpu", confidence=0.5)
                self.detector = detector_factory()
            # Face privacy is mandatory for live frames (fail closed: missing models stop startup).
            if privacy_factory is None:
                from backend.integration.privacy import FaceRedactor
                privacy_factory = FaceRedactor
            self.redactor = privacy_factory()
            self.warm_models()
            # Image embeddings of stored keyframes (optional; WOL_IMAGE_EMBEDDINGS=0 disables). Nothing is loaded
            # until the first stored frame; a missing model only means no appearance search.
            from backend.integration import image_embeddings
            if image_embeddings.available():
                self.visual = image_embeddings.Indexer(self.visual_wait)
        except BaseException:
            self.db.close()
            raise

    def warm_models(self):
        """One dummy frame through detection, face detection and pose at startup: their first call
        took ~2.4 s (measured), which would otherwise stall the first live frames and warnings."""
        from backend.integration.privacy import FaceRedactor
        if not isinstance(self.redactor, FaceRedactor):
            return  # test fixtures
        dummy = np.full((720, 1280, 3), 127, np.uint8)
        try:
            self.analyse(dummy)
        except Exception as exc:  # the first real frame reports its own error
            logger.error("Model warm-up failed: %s", type(exc).__name__)

    def sweep(self):
        now = self.clock()
        for row in self.db.connection.execute(
            "SELECT id FROM wol_sessions WHERE expires_at <= %s", (now,)
        ).fetchall():
            self.delete(row["id"])
        for sid, item in list(self.latest.items()):
            if now - item["received_epoch"] > 5:
                del self.latest[sid]
        for sid, item in list(self.current.items()):
            if now - item["captured_at"] > CURRENT_MAX_AGE:
                del self.current[sid]
        for sid, item in list(self.pinned.items()):
            if now - item["captured_at"] > CURRENT_MAX_AGE:
                del self.pinned[sid]
        self.release_unused_ocr()
        self.pump_visual()

    def create(self, language):
        self.sweep()
        count = self.db.connection.execute("SELECT count(*) AS n FROM wol_sessions").fetchone()["n"]
        if count >= 4:
            raise HTTPException(429, "At most four demo sessions may be active.")
        self.warm_ocr(language)
        self.warm_speech(language)
        sid, token = str(uuid4()), secrets.token_urlsafe(32)
        expires = self.clock() + self.settings.lifetime
        self.db.connection.execute(
            "INSERT INTO wol_sessions (id, token_hash, expires_at, language) VALUES (%s,%s,%s,%s)",
            (sid, hashlib.sha256(token.encode()).hexdigest(), expires, language))
        self.release_unused_ocr()
        return {"id": sid, "token": token, "expires_at": iso(expires), "protocol": "1.0"}

    def warm_ocr(self,language):
        # Reuse Karim's language-specific extractor, including on live changes.
        if self.settings.ocr and language not in self.extractors:
            if self.extractor_factory:
                extractor = self.extractor_factory(language)
            elif os.environ.get("WOL_OCR_PYTHON"):
                from backend.integration.ocr_bridge import ProcessOCRExtractor
                extractor = ProcessOCRExtractor(os.environ["WOL_OCR_PYTHON"], language)
            else:
                from ocr import OCRExtractor
                extractor = OCRExtractor(language=language)
            extractor.initialize()
            self.extractors[language] = extractor

    def release_unused_ocr(self):
        # Each Paddle OCR subprocess holds ~300 MB. Keep only languages that a
        # live session still uses; a later switch back re-warms on demand.
        now = self.clock()
        used = {row["language"] for row in self.db.connection.execute(
            "SELECT DISTINCT language FROM wol_sessions WHERE expires_at > %s", (now,)).fetchall()}
        for language in [name for name in self.extractors if name not in used]:
            extractor = self.extractors.pop(language)
            close = getattr(extractor, "close", None)
            if close:
                with suppress(Exception):
                    close()

    def warm_speech(self, language):
        """Load the offline voice before the first warning (first synthesis measured 3-4 s)."""
        from backend.integration.awareness import NOTICES
        from backend.integration.speech import LocalSpeech, available_voices
        self.warm_natural_voice(language)
        if language not in available_voices():
            return
        try:
            if self.synthesizer is None:
                self.synthesizer = LocalSpeech()
            key = (NOTICES['restored'][language], language)
            if key not in self.alert_audio:
                self.alert_audio[key] = self.synthesize_locked(*key)
        except Exception as exc:  # warm-up only; real requests report their own errors
            logger.error("Speech warm-up failed: %s", type(exc).__name__)

    def warm_natural_voice(self, language):
        """Load the natural voice (Kokoro, ~200 MB RAM) in the background for English/French sessions (the first
        answer in it took 6.1 s instead of ~1.6 s when the model loaded on the answer's path), then pre-generate
        this language's warnings and notices once (disk cache; voice_cache.py)."""
        from backend.integration import kokoro
        phrases = self.natural_phrases
        if language not in kokoro.available() or phrases is None:
            return
        import threading
        from backend.integration.speech import LocalSpeech
        if self.synthesizer is None:   # created here, once, so the warm-up thread and the worker share it
            self.synthesizer = LocalSpeech()

        def warm():
            try:
                if getattr(self.synthesizer, "kokoro", None) is None:
                    self._synthesize("Ready.", language, "natural")
                phrases.prefetch(language)
            except Exception as exc:  # warm-up only
                logger.error("Natural voice warm-up failed: %s", type(exc).__name__)
        threading.Thread(target=warm, name="wol-natural-voice-warmup", daemon=True).start()

    @property
    def natural_phrases(self):
        """Natural-voice warnings/notices (voice_cache.NaturalPhrases), or None without Kokoro. One per process."""
        from backend.integration import kokoro
        if not kokoro.available():
            return None
        cache = self.__dict__.get("_natural_phrases")
        if cache is None:
            from backend.integration.voice_cache import NaturalPhrases
            voice = lambda language: (f"kokoro-{kokoro.VOICES[language][0]}-v1"
                                      if language in kokoro.available() else None)
            cache = self.__dict__["_natural_phrases"] = NaturalPhrases(
                lambda text, language: self._synthesize(text, language, "natural"), voice, self.voice_idle)
        return cache

    def voice_idle(self):
        """Background voice work may run: no question in progress and no answer spoken in the last 3 s."""
        now = time.monotonic()
        if now - self.__dict__.get("speech_activity", -1e9) < 3:
            return False
        asked = self.__dict__.get("asked", {})
        return not any(0 <= self.clock() - at <= 20 for at in asked.values())

    def spoken_language(self, sid, row):
        """Language of automatic warnings and notices: the session language, or in automatic (several languages) mode
        the language the user's last question clearly established (set_spoken_language). Background noise or an
        uncertain transcription never changes it; a warning keeps the language it was created in."""
        return self.__dict__.get("spoken_languages", {}).get(sid) or row["language"]

    def set_spoken_language(self, sid, token, language):
        self.authorize(sid, token)
        if language in ("en", "fr", "ar"):
            self.__dict__.setdefault("spoken_languages", {})[sid] = language
        return language

    def set_language(self,sid,token,language):
        self.__dict__.get("spoken_languages", {}).pop(sid, None)   # an explicit choice replaces the automatic one
        self.authorize(sid,token);self.warm_ocr(language);self.warm_speech(language);self.authorize(sid,token)
        self.db.connection.execute('UPDATE wol_sessions SET language=%s WHERE id=%s',(language,sid))
        self.release_unused_ocr()
        return {'language':language,'ocr_enabled':self.settings.ocr}

    def authorize(self, sid, token):
        row = self.db.connection.execute("SELECT * FROM wol_sessions WHERE id = %s", (sid,)).fetchone()
        if (row is None or row["expires_at"] <= self.clock() or
                not secrets.compare_digest(row["token_hash"], hashlib.sha256(token.encode()).hexdigest())):
            raise HTTPException(401, "Session is unavailable or unauthorized.")
        return row

    def clock_offset(self, sid, row, captured_at, now):
        """Seconds to add to this session's phone timestamps to get laptop time; measured once, on the first frame.

        Every frame must be at most 10 s old and 2 s in the future by the laptop's clock. A phone and a laptop whose
        clocks disagree by more than that (this laptop's Windows clock was found never synchronised, 2026-11-26) had
        EVERY frame rejected (422): the phone stopped its camera and showed no preview. A first frame outside that
        window but within CLOCK_SKEW_LIMIT is taken as just captured; later frames are checked as before, so stale
        or replayed frames are still refused."""
        offsets = self.__dict__.setdefault("clock_offsets", {})
        if sid not in offsets:
            gap = now - captured_at
            skewed = row["last_sequence"] < 0 and not -2 <= gap <= 10 and abs(gap) <= CLOCK_SKEW_LIMIT
            offsets[sid] = gap - FIRST_FRAME_AGE if skewed else 0.0
            if skewed:
                logger.warning("Phone and laptop clocks differ by %.1f s; this session's frame times are corrected", gap)
        return offsets[sid]

    def delete(self, sid):
        self.db.delete_session(sid)
        self.__dict__.get("spoken_languages", {}).pop(sid, None)
        self.__dict__.get("clock_offsets", {}).pop(sid, None)
        self.pipelines.pop(sid, None)
        self.__dict__.get("ocr_waiting", {}).pop(sid, None)
        self.latest.pop(sid, None)
        self.current.pop(sid, None)
        self.pinned.pop(sid, None)
        self.__dict__.get("asked", {}).pop(sid, None)
        self.__dict__.get("speaking_at", {}).pop(sid, None)
        self.awareness.pop(sid, None)
        self.motion.pop(sid, None)
        self.__dict__.get("expansion", {}).pop(sid, None)
        self.__dict__.get("steady_views", {}).pop(sid, None)
        self.__dict__.get("object_reads", {}).pop(sid, None)
        self.privacy_stats.pop(sid, None)
        self.memory_stats.pop(sid, None)
        self.alerts.pop(sid, None)
        self.ocr_pending = [item for item in getattr(self, "ocr_pending", []) if item[0] != sid]
        if getattr(self, "visual", None) is not None:
            self.visual.forget(sid)

    def ingest(self, sid, token, image, sequence, captured_at, facing="unknown", device=None):
        """``device``: optional phone motion-sensor readings for this sample ({'pitch': camera elevation in degrees,
        'moving': bool}); None when the browser has no sensor or permission (decisions then use the image only)."""
        row = self.authorize(sid, token)
        now = self.clock()
        phone_time = captured_at                       # echoed back: the phone compares it with its own clock
        offset = self.clock_offset(sid, row, captured_at, now)
        captured_at += offset                          # laptop time from here on (freshness, memory, answers)
        if sequence <= row["last_sequence"] or captured_at <= row["last_capture"]:
            raise HTTPException(409, "Sequence and sampling time must increase. Start a new session after capture resets.")
        if not now - 10 <= captured_at <= now + 2:
            raise HTTPException(422, "Sampling time must be within ten seconds past and two seconds future of server time.")
        timings, mark = {}, time.perf_counter()

        def lap(name):
            nonlocal mark
            now_ = time.perf_counter()
            timings[name] = round((now_ - mark) * 1000, 1)
            mark = now_
        from backend.integration.awareness import view_factor
        validate_image(image)
        bgr = decode_jpeg(image)
        del image  # the raw upload is never kept; only redacted pixels leave this method
        lap("decode")
        # Raw pixels serve only this frame's obstacle detection (in memory). Everything kept,
        # shown, searched or sent to the VLM is the redacted copy (privacy.py, fail closed).
        detections, faces, poses_found = self.analyse(bgr)
        detector_ms = timings["models"] = round((time.perf_counter() - mark) * 1000, 1)
        mark = time.perf_counter()
        safe, safe_jpeg, privacy, poses = self.protect(sid, bgr, detections, faces, poses_found)
        lap("redact_encode")
        if safe is None:
            refused = self.ingest_unprotected(sid, row, bgr, sequence, captured_at, now, facing, detections, privacy)
            return {**refused, "sampled_at": iso(phone_time)}
        # Memory path (docs/evaluation/VISUAL_MEMORY.md "What is saved"): only Mira's selection runs here and
        # nothing is written to PostgreSQL now. A selected NEW scene becomes an in-memory candidate;
        # background OCR reads it and drain_ocr() saves it only if text was read, or as a periodic
        # keyframe for object history. Unchanged scenes are no longer re-saved.
        if sid not in self.pipelines:
            self.pipelines[sid] = Pipeline(self.db, self.detector,
                selector=CalibratedFrameSelector(Config(max_interval=MEMORY_HEARTBEAT)))
        pipeline = self.pipelines[sid]
        self.drain_ocr()
        lap("prepare")
        outcome = self.select_candidate(sid, row, pipeline.selector, safe, captured_at, detections)
        self.db.connection.execute("UPDATE wol_sessions SET last_sequence=%s,last_capture=%s WHERE id=%s",
                                   (sequence, captured_at, sid))
        lap("memory_store")
        # Preview and current-view evidence are the REDACTED pixels, re-encoded (which also
        # drops upload metadata such as EXIF/GPS). Stored pixels are prepared by the pipeline.
        quality = getattr(pipeline.selector, "last_quality", None)
        surface = None
        if quality and quality["issue"] != "dark":
            from backend.integration.surface import analyse
            surface = analyse(bgr)
            # A wall/door filling the view is featureless, not blurred (it used to be announced as "My view is
            # blurry"), and a dazzled camera is not blurred either: name the real reason (same usability).
            relabel = {"plain": "plain", "overexposed": "bright"}.get(surface["view"])
            if relabel and quality["issue"] in ("blur", "motion_blur"):
                quality = {**quality, "issue": relabel}
            lap("surface")
        self.latest[sid] = {"image": safe_jpeg, "sequence": sequence,
                            "sampled_at": iso(captured_at), "received_at": iso(now),
                            "received_epoch": now, "frame_id": outcome.get("id"),
                            "issue": quality and quality["issue"]}
        awareness, live_objects = self.observe(sid, row, bgr, captured_at, quality, facing,
                                               detections=detections, poses=poses, detector_ms=detector_ms,
                                               surface=surface, device=device)
        lap("awareness")
        preview = self.preview(safe)
        lap("preview")
        timings["total"] = round(sum(timings.values()), 1)
        self.recent_frame_ms = (self.__dict__.get("recent_frame_ms", []) + [timings["total"]])[-5:]
        self.pump_visual()
        if quality and quality["usable"]:
            # Real validated (redacted) pixels for current-view questions, even when memory
            # selection skipped them as a duplicate/interval sample.
            self.current[sid] = {"image": safe_jpeg, "sequence": sequence, "captured_at": captured_at,
                                 "sampled_at": iso(captured_at), "frame_id": outcome.get("id"),
                                 "objects": live_objects, "facing": facing,
                                 "factor": view_factor(bgr.shape[1], bgr.shape[0])}
        return {**outcome, "sequence": sequence, "sampled_at": iso(phone_time),
                **({"clock_offset_s": round(offset, 1)} if offset else {}),
                "received_at": iso(now), "acknowledgment": "processed",
                "quality": quality, "current_ready": bool(quality and quality["usable"]),
                "awareness": awareness, "privacy": privacy, "preview": preview, "timings_ms": timings,
                # Text was seen but not read confidently: the phone sends its next samples at full resolution.
                "detail_wanted": self.detail_wanted(pipeline, captured_at)}

    @staticmethod
    def detail_wanted(pipeline, captured_at):
        """True while OCR's re-read window is open (text seen, not yet read confidently). 2026-11-23: the phone
        normally sends 960-pixel frames (less encoding heat, smaller uploads) and full 1280-pixel frames only then."""
        selector = getattr(pipeline, "selector", None)
        retry = getattr(selector, "retry", None)
        if captured_at <= getattr(selector, "detail_until", 0.0):
            return True   # a readable object (bottle, book...) is in view: full detail without waiting for a read
        return bool(retry) and captured_at <= retry.get("until", 0) and retry.get("left", 0) > 0

    def analyse(self, bgr):
        """Object detection, face detection and pose for one frame, in parallel.

        Returns (detections, faces, poses); faces/poses are an exception object when that model
        failed, so privacy fails closed in protect() while obstacle detection still works.
        """
        pool = getattr(self, "fast_pool", None)
        detect = (lambda: self.awareness_detections(bgr)) if self.detector is not None else (lambda: [])
        def guarded(function):
            try:
                return function(bgr)
            except Exception as exc:  # reported by protect() as a privacy failure (type only)
                return exc
        faces_fn = getattr(self.redactor, "faces", None)
        poses_fn = getattr(self.redactor, "poses", None) if getattr(self.redactor, "pose", None) is not None else None
        if pool is None or faces_fn is None:
            return detect(), None, None
        jobs = [pool.submit(guarded, faces_fn), pool.submit(guarded, poses_fn) if poses_fn else None]
        detections = detect()
        faces = jobs[0].result()
        poses = jobs[1].result() if jobs[1] is not None else None
        return detections, faces, poses

    def select_candidate(self, sid, row, selector, safe, captured_at, detections):
        """Mira's selection only; candidates go to background OCR (or keyframe check)."""
        image, meta = selector.prepare(safe, captured_at)
        stats = self.memory_stats.setdefault(sid, {"candidates": 0, "saved_with_text": 0, "saved_keyframes": 0,
                                                   "not_saved": 0, "bytes_written": 0, "last_keyframe": None,
                                                   "write_ms": []})
        quality = getattr(selector, "last_quality", None) or {}
        target = self.readable_target(detections, safe.shape) if quality.get("usable") else None
        steady = self.steady_view(sid, safe)
        if target is not None:
            # Do not wait for a low-resolution read to succeed: ask the phone for full detail at once.
            selector.detail_until = captured_at + READ_DETAIL
        reads = self.__dict__.setdefault("object_reads", {})
        if (target is not None and steady and self.settings.ocr and row["language"] in self.extractors
                and captured_at - reads.get(sid, -1e9) >= READ_REPEAT):
            reads[sid] = captured_at
            if image is not None:
                selector.commit(captured_at, meta)
            prepared = image if image is not None else safe.copy()
            scale = prepared.shape[1] / safe.shape[1]
            x1, y1, x2, y2 = (v * scale for v in target.box)
            pad_x, pad_y = 0.15 * (x2 - x1), 0.1 * (y2 - y1)
            candidate = {"image": prepared, "captured_at": captured_at, "priority": True,
                         "meta": {"blur_score": quality.get("sharpness", 0.0), "brightness": quality.get("brightness", 0.0),
                                  "enhanced": bool(meta.get("enhanced")) if image is not None else False,
                                  "reason": "read_object", "object": target.label},
                         "crop": (x1 - pad_x, y1 - pad_y, x2 + pad_x, y2 + pad_y),
                         "objects": [Detection(d.label, d.confidence, [v * scale for v in d.box]) for d in detections
                                     if float(d.confidence) >= MEMORY_OBJECT_CONFIDENCE or d is target]}
            stats["candidates"] += 1
            stats["object_reads"] = stats.get("object_reads", 0) + 1
            if len(self.ocr_pending) < OCR_MAX_PENDING:
                self.submit_ocr(sid, row["language"], candidate)
                return {"stored": False, "reason": "reading_object_text"}
            self.__dict__.setdefault("ocr_waiting", {})[sid] = (row["language"], candidate)   # priority over new views
            return {"stored": False, "reason": "object_text_waiting_for_ocr"}
        if image is None:
            return {"stored": False, "reason": meta["reason"]}
        selector.commit(captured_at, meta)
        if meta["reason"] == "heartbeat":
            return {"stored": False, "reason": "unchanged_scene"}
        stats["candidates"] += 1
        scale_x, scale_y = image.shape[1] / safe.shape[1], image.shape[0] / safe.shape[0]
        objects = [Detection(d.label, d.confidence, [d.box[0] * scale_x, d.box[1] * scale_y, d.box[2] * scale_x,
                                                     d.box[3] * scale_y])
                   for d in detections if float(d.confidence) >= MEMORY_OBJECT_CONFIDENCE]
        candidate = {"image": image, "meta": meta, "captured_at": captured_at, "objects": objects}
        if meta.get("text_retry") and self.ocr_pending:
            # A re-read of an unreadable view never takes an OCR slot from a new view (it waits for an idle queue).
            stats["not_saved"] += 1
            return {"stored": False, "reason": "text_retry_skipped_busy"}
        if self.settings.ocr and row["language"] in self.extractors and len(self.ocr_pending) < OCR_MAX_PENDING:
            # OCR (1.5-3.7 s CPU) runs beside the worker; the decision to save waits for it.
            self.submit_ocr(sid, row["language"], candidate)
            return {"stored": False, "reason": "candidate_reading_text"}
        if self.settings.ocr and row["language"] in self.extractors and not meta.get("text_retry"):
            # Both OCR slots busy: this newest new view waits for the next free slot (it replaces an older waiting
            # one), so text seen while OCR was busy is still read. Previously it skipped OCR entirely.
            waiting = self.__dict__.setdefault("ocr_waiting", {})
            if waiting.get(sid) and waiting[sid][1].get("priority"):
                stats["not_saved"] += 1   # a waiting object read (bottle label) is never displaced by a generic view
                return {"stored": False, "reason": "not_saved_object_read_waiting"}
            waiting[sid] = (row["language"], candidate)
            return {"stored": False, "reason": "candidate_waiting_for_ocr"}
        frame_id = self.save_candidate(sid, candidate) if self.keyframe_due(sid, captured_at, candidate) else None
        if frame_id is None:
            stats["not_saved"] += 1
            return {"stored": False, "reason": "not_saved_no_new_information"}
        return {"stored": True, "id": frame_id, "reason": "keyframe"}

    @staticmethod
    def readable_target(detections, shape):
        """The largest confident text-carrying object (bottle, book, phone...) big enough to read, else None."""
        height, width = shape[:2]
        best = None
        for d in detections or ():
            x1, y1, x2, y2 = d.box
            area = max(0.0, x2 - x1) * max(0.0, y2 - y1) / float(width * height)
            if d.label in READABLE and float(d.confidence) >= READ_MIN_CONFIDENCE and area >= READ_MIN_AREA:
                if best is None or area > best[0]:
                    best = (area, d)
        return None if best is None else best[1]

    def steady_view(self, sid, safe):
        """True when this view barely differs from the previous sample (camera held still on it)."""
        import cv2
        gray = cv2.cvtColor(safe, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape
        size = (48, max(1, round(48 * height / width))) if width <= height else (max(1, round(48 * width / height)), 48)
        tiny = cv2.resize(gray, size, interpolation=cv2.INTER_AREA).astype(np.float32)
        tiny -= tiny.mean()
        views = self.__dict__.setdefault("steady_views", {})
        previous, views[sid] = views.get(sid), tiny
        return previous is not None and previous.shape == tiny.shape and float(np.abs(tiny - previous).mean()) < STEADY_DIFF

    def keyframe_due(self, sid, captured_at, candidate=None):
        """A view without text is stored every KEYFRAME_INTERVAL, and sooner (after NEW_SCENE_GAP) when it shows a new
        kind of object or a different scene than the last stored view. 2026-11-29 diagnosis: a plant shown for 22 s was
        stored only 20 s after the previous view, at the end of its 22 s; a shorter look would have been lost."""
        last = self.memory_stats.get(sid, {}).get("last_keyframe")
        if last is None or captured_at - last >= KEYFRAME_INTERVAL:
            return True
        if candidate is None or captured_at - last < NEW_SCENE_GAP:
            return False
        return self.new_observation(sid, candidate)

    @staticmethod
    def view_signature(candidate):
        """(object labels, 9x8 gradient hash) of a candidate view, as the frame selector compares scenes."""
        import cv2
        labels = {getattr(o, "label", None) or (o.get("label") if isinstance(o, dict) else None)
                  for o in candidate.get("objects") or ()} - {None}
        image = candidate.get("image")
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image is not None and image.ndim == 3 else image
        tiny = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16) if gray is not None else None
        return labels, (tiny[:, 1:] > tiny[:, :-1]) if tiny is not None else None

    def new_observation(self, sid, candidate):
        """New object kinds, or a scene change (selection.SCENE_CHANGE_BITS), compared with the last stored view."""
        from backend.integration.selection import SCENE_CHANGE_BITS
        previous = self.memory_stats.get(sid, {}).get("last_view")
        if previous is None:
            return True
        labels, scene = self.view_signature(candidate)
        old_labels, old_scene = previous
        if labels - old_labels:
            return True
        return scene is not None and old_scene is not None and int(np.count_nonzero(scene != old_scene)) > SCENE_CHANGE_BITS

    def save_candidate(self, sid, candidate, text="", evidence=None, extras=None):
        """Persist one redacted candidate (+ OCR evidence and sign event) and keep memory bounded."""
        stats = self.memory_stats.setdefault(sid, {"candidates": 0, "saved_with_text": 0, "saved_keyframes": 0,
                                                   "not_saved": 0, "bytes_written": 0, "last_keyframe": None,
                                                   "write_ms": []})
        started = time.perf_counter()
        name = getattr(self.detector, "name", "none") if self.detector is not None else "none"
        with self.db.connection.transaction():
            frame_id = self.db.add(candidate["image"], candidate["captured_at"], sid, candidate["meta"],
                                   candidate["objects"], name, text)
            if text and evidence is not None:
                self.db.save_evidence(frame_id, evidence)
                self.record_event(sid, frame_id, evidence, extras)
            deleted = self.db.prune_memory(sid, MEMORY_FRAMES)
        if self.visual is not None:
            self.visual.discard(deleted)
            if frame_id not in deleted:
                self.visual.enqueue(sid, frame_id, candidate["image"])
        stats["write_ms"] = (stats["write_ms"] + [round((time.perf_counter() - started) * 1000, 1)])[-200:]
        stats["bytes_written"] += getattr(self.db, "last_bytes", 0)
        if frame_id not in deleted:
            stats["last_view"] = self.view_signature(candidate)   # what the newest stored view shows (new_observation)
        if text:
            stats["saved_with_text"] += 1
        else:
            stats["saved_keyframes"] += 1
            stats["last_keyframe"] = candidate["captured_at"]
        return None if frame_id in deleted else frame_id

    def protect(self, sid, bgr, detections, faces=None, poses_found=None):
        """(redacted array, redacted JPEG, privacy report, poses) or (None, None, report, None) on failure."""
        from backend.integration.privacy import PrivacyError, encode_jpeg
        stats = self.privacy_stats.setdefault(sid, {"redacted_frames": 0, "refused_frames": 0, "regions": 0})
        height, width = bgr.shape[:2]
        persons = [(d.box, float(d.confidence)) for d in detections if d.label == "person"]
        # Same-frame objects: a "face" inside a detected clock/pizza/sink without a person is that object.
        objects = [(d.box, d.label, float(d.confidence)) for d in detections if d.label != "person"]
        try:
            if isinstance(faces, Exception) or isinstance(poses_found, Exception):
                raise PrivacyError(type(faces if isinstance(faces, Exception) else poses_found).__name__)
            if faces is not None or poses_found is not None:
                result = self.redactor.redact(bgr, persons, faces=faces, poses=poses_found, objects=objects)
            else:
                result = self.redactor.redact(bgr, persons, objects=objects)
            safe_jpeg = encode_jpeg(result.image)
        except PrivacyError as exc:
            stats["refused_frames"] += 1
            logger.error("Face privacy processing failed: %s", exc)
            return None, None, {"status": "failed", "stored": False, **stats}, None
        stats["redacted_frames"] += 1
        stats["regions"] += len(result.regions)
        # Persons are verified with the pose pass; without a pose model they fall back to
        # detector confidence (None). No detector person means no pose was needed ([]).
        poses = result.poses if (result.pose_ran or not persons) else None
        if getattr(self.redactor, "pose", None) is None:
            poses = None
        return result.image, safe_jpeg, {**result.summary(width, height), **stats}, poses

    def ingest_unprotected(self, sid, row, bgr, sequence, captured_at, now, facing, detections, privacy):
        """Privacy processing failed: nothing is stored or exposed; warnings still run in memory."""
        self.db.connection.execute("UPDATE wol_sessions SET last_sequence=%s,last_capture=%s WHERE id=%s",
                                   (sequence, captured_at, sid))
        self.latest.pop(sid, None)
        self.current.pop(sid, None)  # never fall back to an older frame as current evidence
        self.pinned.pop(sid, None)
        from backend.integration.selection import DARK_FLOOR, SHARPNESS_FLOOR, measure
        sharpness, brightness = measure(bgr)
        issue = "dark" if brightness < DARK_FLOOR else "blur" if sharpness < SHARPNESS_FLOOR else None
        quality = {"usable": issue is None, "issue": issue}
        awareness, _ = self.observe(sid, row, bgr, captured_at, quality, facing, detections=detections, poses=None)
        return {"stored": False, "reason": "privacy_failed", "sequence": sequence, "sampled_at": iso(captured_at),
                "received_at": iso(now), "acknowledgment": "processed", "quality": quality,
                "current_ready": False, "awareness": awareness, "privacy": privacy, "preview": None}

    @staticmethod
    def preview(safe):
        """Small redacted JPEG (base64) for the supervisor preview; the dashboard shows no raw video."""
        import base64
        import cv2
        height, width = safe.shape[:2]
        scale = min(1.0, 480 / width)
        small = (cv2.resize(safe, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
                 if scale < 1 else safe)
        ok, encoded = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 70])
        return base64.b64encode(encoded.tobytes()).decode() if ok else None

    def protect_image(self, data):
        """Redact a supplied snapshot (legacy /ask, snapshot questions) before the VLM sees it."""
        from backend.integration.privacy import PrivacyError, encode_jpeg
        validate_image(data)
        with Image.open(BytesIO(data)) as decoded:
            bgr = np.asarray(ImageOps.exif_transpose(decoded).convert("RGB"))[:, :, ::-1].copy()
        detections = self.awareness_detections(bgr) if self.detector is not None else []
        try:
            result = self.redactor.redact(bgr, [(d.box, float(d.confidence)) for d in detections if d.label == "person"],
                                          objects=[(d.box, d.label, float(d.confidence)) for d in detections if d.label != "person"])
            return encode_jpeg(result.image)
        except PrivacyError:
            raise HTTPException(503, "Face privacy processing failed; the image was not analysed.") from None

    def observe(self, sid, row, bgr, captured_at, quality, facing, detections=None, poses=None, detector_ms=None,
                surface=None, device=None):
        """Live obstacle awareness for exactly this frame (see awareness.py).

        ``poses``: pose-model people of this frame (person verification); None = unavailable.
        ``surface``: surface.analyse() of this frame; ``device``: phone tilt/motion readings (both optional).
        """
        result, objects = self._observe(sid, row, bgr, captured_at, quality, facing, detections, poses, detector_ms)
        tracker = self.awareness.get(sid)
        if tracker is not None and surface is not None and result.get("status") in ("active", "unavailable"):
            device = device or {}
            plain_alerts, plain_state = tracker.plain_surface(
                captured_at, surface, pitch=device.get("pitch"), moving=device.get("moving"),
                forward=facing == "forward", language=self.spoken_language(sid, row))
            if plain_alerts and not result["alerts"]:
                result["alerts"] = plain_alerts
                result["stats"] = dict(tracker.stats)
                self._remember_alerts(sid, result, captured_at)
                result.setdefault("hazard", {})["alerts"] = [a["id"] for a in plain_alerts]
            result.setdefault("hazard", {})["surface"] = {**{k: surface[k] for k in ("view", "plain_share", "saturated")},
                                                         "pitch": device.get("pitch"), "state": plain_state}
        return result, objects

    def _observe(self, sid, row, bgr, captured_at, quality, facing, detections=None, poses=None, detector_ms=None):
        from backend.integration.awareness import (AwarenessTracker, DEFAULT_CONFIDENCE, DETECT_CONFIDENCE, LABELS,
                                                   MIN_CONFIDENCE, direction, in_path, normalized_box, view_factor)
        from backend.integration.motion import CameraMotion
        tracker = self.awareness.setdefault(sid, AwarenessTracker())
        if self.detector is None:
            return {"status": "unavailable", "reason": "no_detector", "obstacles": [], "alerts": [], "candidates": []}, None
        from backend.integration.motion import ExpansionEstimator
        forward = facing == "forward"
        # Whole-view expansion is measured on every bright frame, usable or not (a wall filling the view is
        # low-texture and fails the sharpness check). Objects in this frame do not decide it (a held bottle).
        expansion = None
        if isinstance(bgr, np.ndarray) and not (quality and quality.get("issue") == "dark"):
            height, width = bgr.shape[:2]
            started = time.perf_counter()
            # The whole view is measured (masking moving object boxes destroyed the correlation: peaks 0.14-0.17
            # instead of 0.7-0.8, measured). Inspecting a held object is recognised instead, below.
            expansion = self.__dict__.setdefault("expansion", {}).setdefault(sid, ExpansionEstimator()).update(bgr, captured_at)
            expansion["milliseconds"] = round((time.perf_counter() - started) * 1000, 1)
            # Bringing a bottle, cup, phone or book close to read it also expands the view: a large, central
            # non-obstacle object means "inspecting", not walking into something.
            expansion["inspecting"] = any(
                d.label not in LABELS and (b := normalized_box(d.box, width, height)) and (b[2] - b[0]) * (b[3] - b[1]) >= 0.12
                and 0.25 <= (b[0] + b[2]) / 2 <= 0.75 and float(d.confidence) >= 0.35 for d in (detections or []))
        issue = quality and quality.get("issue")
        # Only darkness stops object analysis. A blurred but bright frame (handheld walking) is still analysed:
        # the detector already ran on it, and skipping it lost named warnings while walking (2026-11-23).
        if quality and not quality["usable"] and (issue == "dark" or detections is None and not isinstance(bgr, np.ndarray)):
            result = tracker.unusable(captured_at, issue, expansion=expansion, forward=forward,
                                      language=self.spoken_language(sid, row))
            self._remember_alerts(sid, result, captured_at)
            return result, None
        degraded = issue if quality and not quality["usable"] else None
        if degraded in ("blur", "plain", "bright") and detections:
            # Below the absolute sharpness floor only confident detections count (a smeared shape is not named).
            detections = [d for d in detections if float(d.confidence) >= SEVERE_BLUR_CONFIDENCE]
        if detections is None:
            started = time.perf_counter()
            detections = self.awareness_detections(bgr)
            detector_ms = round((time.perf_counter() - started) * 1000, 1)
        height, width = bgr.shape[:2]
        motion = None
        if isinstance(bgr, np.ndarray):
            objects = [normalized_box(d.box, width, height) for d in detections if d.label in LABELS]
            started = time.perf_counter()
            motion = self.motion.setdefault(sid, CameraMotion()).update(bgr, captured_at, objects)
            motion["milliseconds"] = round((time.perf_counter() - started) * 1000, 1)
        from backend.integration import doors
        detector = doors.shared() if isinstance(bgr, np.ndarray) else None
        # Conditional inference: the door/wall model (~200 ms CPU) runs only when the forward view looms.
        cache = {}

        def analysed():   # one prompt-free pass per frame at most, and only when a check is needed
            if "result" not in cache:
                cache["result"] = detector.analyse(bgr)
            return cache["result"]
        namer = (lambda: detector.surface_ahead(bgr, analysed())) if detector is not None else None
        floor_check = (lambda box: detector.floor_under(bgr, box, analysed())) if detector is not None else None
        tracker.user_turn = self.user_turn(sid)
        result = tracker.update(detections, width, height, captured_at,
                                language=self.spoken_language(sid, row), forward=forward, poses=poses, motion=motion,
                                namer=namer, floor_check=floor_check, expansion=expansion, degraded=degraded)
        result["detector_ms"] = detector_ms
        self._remember_alerts(sid, result, captured_at)
        objects = []
        for detection in detections:
            # Questions see only detections that pass the same per-class floors as alerts.
            floor = MIN_CONFIDENCE.get(detection.label, DEFAULT_CONFIDENCE) if detection.label in LABELS else 0.5
            if float(detection.confidence) < floor:
                continue
            box = normalized_box(detection.box, width, height)
            factor = view_factor(width, height)
            objects.append({"label": detection.label, "confidence": round(float(detection.confidence), 2),
                            "position": direction(box, factor), "lower_centre": in_path(box, factor),
                            "box": [round(v, 3) for v in box],
                            "obstacle_class": detection.label in LABELS})
        return result, objects

    def mention(self, sid, token, objects):
        """A path answer named these live objects [(label, normalized box)]: the obstacle tracker keeps watching them
        as already told (no repeat; a measured approach is announced as "getting closer")."""
        self.authorize(sid, token)
        tracker = self.awareness.get(sid)
        if tracker is not None:
            for label, box in objects[:2]:
                tracker.mention(label, box, self.clock())
        return True

    def spatial(self, sid, token, target):
        """Spatial evidence for one explicit distance question about the CURRENT live view (spatial.py).

        Same cues as the warnings: the object's box on the newest checked frame, its tracker history
        (approaching = grew with its base moving down over steady frames) and whole-view looming. Doors and
        walls come from one YOLOE pass on that (redacted) frame, run only for such a question."""
        from backend.integration.awareness import AwarenessTracker, LABELS
        from backend.integration.spatial import SAME, proximity_level
        self.authorize(sid, token)
        current = self.current.get(sid)
        now = self.clock()
        asked = self.__dict__.get("asked", {}).get(sid)   # only questions call this: same anchor as select()
        reference = asked if asked is not None and 0 <= now - asked <= QUESTION_HOLD else now
        if current is None or reference - current["captured_at"] > CURRENT_MAX_AGE:
            return {"status": "no_view"}
        forward = current.get("facing") == "forward"
        tracker = self.awareness.get(sid)
        wanted = SAME.get(target, {target})
        items = []
        for obj in current.get("objects") or []:
            if target == "obstacle" and not obj.get("obstacle_class"):
                continue
            if target != "obstacle" and obj["label"] not in wanted:
                continue
            box = tuple(obj["box"])
            level, basis = proximity_level(box, forward, obj["label"], current.get("factor", 1.0))
            approaching = False
            if tracker is not None:
                from backend.integration.awareness import iou
                for track in tracker.tracks:
                    if track.label == obj["label"] and iou(track.box, box) >= 0.3:
                        approaching = AwarenessTracker._approaching(track)
            items.append({"label": obj["label"], "box": box, "level": level, "basis": basis, "approaching": approaching,
                          "source": "yolo26n"})
        if target in ("door", "wall") and isinstance(current.get("image"), (bytes, bytearray)):
            from backend.integration import doors
            detector = doors.shared()
            if detector is not None:
                bgr = decode_jpeg(current["image"])
                height, width = bgr.shape[:2]
                kinds = {"door": {"door", "glass door", "screen door", "elevator door", "bathroom door", "garage door", "doorway"},
                         "wall": {"wall", "tile wall", "wood wall", "glass wall"}}[target]
                for name, confidence, (x1, y1, x2, y2), _ in detector.objects(bgr):
                    if name.lower() in kinds and confidence >= 0.3:
                        box = (x1 / width, y1 / height, x2 / width, y2 / height)
                        level, basis = proximity_level(box, forward, target, current.get("factor", 1.0))
                        items.append({"label": target, "box": box, "level": level, "basis": basis, "approaching": False,
                                      "source": "yoloe"})
        looming = {"recent": False}
        if tracker is not None and tracker.loom and self.clock() - tracker.loom[-1][0] <= 1.5:
            looming = {"recent": True, "frames": len(tracker.loom)}
        return {"status": "ok", "forward": forward, "items": items, "looming": looming}

    def memory_first(self, sid, token, question):
        """True when a PRESENT-tense text question names an object ("What is written on the bottle?", "شو مكتوب
        عالقنينة؟") that is not in the current fresh view while visual memory holds text read on it. 2026-11-23: such
        questions went to the current view, so a label read a minute earlier was not found once the camera had moved
        on. With the object in view the current frame is still used (it may be a different bottle)."""
        from backend.integration.events import CARRIER_OF, PRODUCTS
        from backend.integration.memory import explicit_text, normalized, rank_events, wanted_carrier
        self.authorize(sid, token)
        carrier = wanted_carrier(normalized(question))
        # Only a question about WRITING on the object: "Is there a bottle on the table?" is about the current view
        # (2026-11-29: any question naming a bottle could be answered from a label read earlier).
        if carrier is None or not explicit_text(question):
            return False
        current = self.current.get(sid)
        fresh = current is not None and self.clock() - current["captured_at"] <= CURRENT_MAX_AGE
        visible = {CARRIER_OF.get(o["label"]) for o in (current or {}).get("objects") or []} if fresh else set()
        if carrier in visible or (carrier in ("product", "label") and visible & PRODUCTS):
            return False
        events = self.events(sid, token)
        if not events:
            return False
        ranked = rank_events(events, question, self.clock())
        # Only text actually read ON that object: "What is written on the paper on the table?" with no paper in view was
        # answered from unrelated earlier text of unknown origin (fresh evaluation, 2026-11-29).
        return ranked.get("choice") is not None and not ranked.get("carrier_unconfirmed")

    def _remember_alerts(self, sid, result, captured_at):
        """Server-owned alert texts the client may ask /speech to synthesize (by id only)."""
        recent = self.alerts.setdefault(sid, {})
        phrases = self.natural_phrases if result["alerts"] else None
        for alert in result["alerts"]:
            recent[alert["id"]] = {"text": alert["text"], "language": alert["language"], "at": captured_at}
            if alert.get("closer") or alert.get("kind") in ("near_field", "looming"):
                self.urgent_alert_at = time.monotonic()   # background image embeddings wait (image_embeddings.URGENT_HOLD)
            if phrases is not None:
                # Start the natural voice now (enqueue only): ready by the time the client has played the tone.
                phrases.request(alert["text"], alert["language"], urgent=True)
        for stale in sorted(recent)[:-16]:
            recent.pop(stale)  # bounded; ids only ever reference recent server text

    def awareness_detections(self, bgr):
        """One YOLO pass at the awareness floor, reusing the loaded model (no second model)."""
        from backend.integration.awareness import DETECT_CONFIDENCE
        from backend.mira.detectors import Detection
        model = getattr(self.detector, "model", None)
        if getattr(self.detector, "name", None) == "yolo26n" and model is not None:
            result = model.predict(bgr, conf=DETECT_CONFIDENCE, device="cpu", verbose=False)[0]
            return [Detection(result.names[int(b.cls.item())], float(b.conf.item()), b.xyxy[0].cpu().tolist())
                    for b in result.boxes]
        return self.detector.predict(bgr)

    def drain_ocr(self):
        """Apply finished background OCR to its stored frame (worker thread: DB stays single-threaded)."""
        keep = []
        for sid, frame_id, future in self.ocr_pending:
            if not future.done():
                keep.append((sid, frame_id, future))
                continue
            if isinstance(frame_id, dict):  # an in-memory candidate: decide whether to save it now
                self.finish_candidate(sid, frame_id, future)
                continue
            try:
                text, evidence, *extras = future.result()
            except Exception as exc:  # type only: messages may contain private details
                logger.error("Background OCR failed: %s", type(exc).__name__)
                continue
            if sid not in self.pipelines:
                continue  # session stopped or deleted meanwhile
            try:
                with self.db.connection.transaction():
                    updated = self.db.connection.execute(
                        "UPDATE frames SET ocr_text=%s WHERE id=%s AND stream=%s", (text, frame_id, sid)).rowcount
                    if updated:  # the frame may have been pruned from rolling memory meanwhile
                        self.db.save_evidence(frame_id, evidence)
                        self.record_event(sid, frame_id, evidence, extras[0] if extras else None)
            except Exception as exc:  # rolled back: this frame keeps no text; ingestion continues
                logger.error("Storing background OCR failed: %s", type(exc).__name__)
        self.ocr_pending = keep
        # A view that arrived while both OCR slots were busy is read now (newest first, one per session).
        waiting = self.__dict__.setdefault("ocr_waiting", {})
        for sid in list(waiting):
            if len(self.ocr_pending) >= OCR_MAX_PENDING:
                break
            language, candidate = waiting.pop(sid)
            if sid in self.pipelines and language in self.extractors:
                self.submit_ocr(sid, language, candidate)

    def submit_ocr(self, sid, language, candidate):
        from backend.integration import doors, embeddings
        future = self.ocr_executor.submit(run_ocr, self.extractors[language], candidate["image"].copy(),
                                          doors.shared(), embeddings.shared(), candidate["objects"], candidate.get("crop"))
        self.ocr_pending.append((sid, candidate, future))

    def finish_candidate(self, sid, candidate, future):
        from backend.integration.events import sign_text
        stats = self.memory_stats.get(sid)
        try:
            text, evidence, *extras = future.result()
        except Exception as exc:  # type only: messages may contain private details
            logger.error("Background OCR failed: %s", type(exc).__name__)
            text, evidence, extras = "", None, []
        if sid not in self.pipelines:
            return  # session stopped or deleted meanwhile: the candidate is simply dropped
        try:
            readable = evidence is not None and sign_text(evidence)[0]
            # Text seen but not read confidently (far, blurred, partly visible): let the next few frames of the
            # same view through to OCR, up to 6 s / 3 frames. The best reading is kept by event merging.
            hinted = evidence is not None and not readable and any(
                0.3 <= float(line.get("confidence", 0)) and len(line.get("text", "").strip()) >= 2
                for line in evidence.get("lines", []))
            pipeline = self.pipelines.get(sid)
            if hinted and pipeline is not None and not candidate["meta"].get("text_retry"):
                pipeline.selector.retry = {"until": candidate["captured_at"] + 6.0, "left": 3}
                if stats is not None:
                    stats["text_retries"] = stats.get("text_retries", 0) + 1
            if readable and self.repeated_reading(sid, candidate["captured_at"], evidence):
                # The same sign read again, no clearer (the camera is still on it): its time is updated and no new
                # frame is stored. 2026-11-29 diagnosis: 41 of 45 views stored in 3 minutes were repeats of 4 texts, which
                # pushed older views without text (a chair) towards the 100-frame limit.
                with self.db.connection.transaction():
                    self.record_event(sid, None, evidence, extras[0] if extras else None, captured=candidate["captured_at"])
                if stats is not None:
                    stats["repeat_readings"] = stats.get("repeat_readings", 0) + 1
            elif readable:
                self.save_candidate(sid, candidate, text, evidence, extras[0] if extras else None)
            elif self.keyframe_due(sid, candidate["captured_at"], candidate):
                self.save_candidate(sid, candidate)
            elif stats is not None:
                stats["not_saved"] += 1
        except Exception as exc:  # rolled back: nothing partial is kept; ingestion continues
            logger.error("Saving a memory candidate failed: %s", type(exc).__name__)

    def merge_target(self, sid, sign, captured):
        """The recent event a reading of ``sign`` at ``captured`` merges into (same rule as record_event), or None."""
        from backend.integration.events import MERGE_SECONDS, similar
        for event in self.db.connection.execute(
                "SELECT id,text,confidence,last_seen,details FROM wol_events WHERE session_id=%s "
                "ORDER BY last_seen DESC LIMIT 3", (sid,)).fetchall():
            if captured - event["last_seen"] <= MERGE_SECONDS and similar(event["text"], sign):
                return event
        return None

    def repeated_reading(self, sid, captured, evidence):
        """True when this OCR reading only repeats a recent sign event and is not clearer than its best reading."""
        from backend.integration.events import sign_text
        sign, confidence, _ = sign_text(evidence)
        event = self.merge_target(sid, sign, captured) if sign else None
        return event is not None and confidence <= float(event["confidence"])

    def record_event(self, sid, frame_id, evidence, extras=None, captured=None):
        """Create or merge a sign event from this frame's real OCR evidence (inside drain's transaction).

        ``frame_id`` None (with ``captured``): a repeated reading whose frame is not stored; it only extends the event
        it merges into and never creates an event or becomes the event's frame."""
        from backend.integration.events import EVENT_LIMIT, classify, door_relation, sign_text
        sign, confidence, lines = sign_text(evidence)
        if not sign:
            return None
        from backend.integration.events import PRODUCTS, label_facts
        extras = extras or {}
        kind, numbers = classify(sign)
        relation = door_relation(lines, extras.get("doors"))
        carrier = extras.get("carrier")
        if carrier and carrier.get("label") == "door" and relation != "text_on_door":
            relation = "text_on_door"   # the text lies inside a detected door box (same evidence, one pass)
        if kind in ("text", "room_sign") and carrier and carrier.get("label") in PRODUCTS:
            # Bottle/box/can... labels: answered as "written on the bottle", never as a room sign. Measured 2026-11-23 on
            # a real mineral-water label: its analysis figures ("45", "42", "165") matched the room-number pattern.
            kind, numbers = "product_text", []
        if captured is None:
            captured = self.db.connection.execute("SELECT captured_at FROM frames WHERE id=%s", (frame_id,)).fetchone()["captured_at"]
        details = {"room_numbers": numbers, "door": relation, "kind_basis": "text_pattern",
                   "carrier": carrier, "facts": label_facts(sign),
                   "lines": [{"text": line["text"], "confidence": round(float(line["confidence"]), 3)} for line in lines][:12]}
        vector = extras.get("vector")
        blob = None if vector is None else np.asarray(vector, np.float32).tobytes()
        language = (evidence or {}).get("language", "en")
        event = self.merge_target(sid, sign, captured)
        if event is not None:
            if confidence > event["confidence"] and frame_id is not None:  # keep the clearer reading and its frame
                if relation == "unknown":
                    details["door"] = event["details"].get("door", "unknown")
                if not details["carrier"] and event["details"].get("carrier"):
                    details["carrier"] = event["details"]["carrier"]   # what it was written on, from the earlier view
                    if kind in ("text", "room_sign") and details["carrier"].get("label") in PRODUCTS:
                        kind, details["room_numbers"] = "product_text", []
                self.db.connection.execute(
                    "UPDATE wol_events SET text=%s,confidence=%s,frame_id=%s,kind=%s,details=%s::jsonb,"
                    "vector=COALESCE(%s,vector),vector_model=COALESCE(%s,vector_model),"
                    "last_seen=GREATEST(last_seen,%s) WHERE id=%s",
                    (sign, confidence, frame_id, kind, json.dumps(details, ensure_ascii=False), blob,
                     extras.get("vector_model"), captured, event["id"]))
            else:
                self.db.connection.execute("UPDATE wol_events SET last_seen=GREATEST(last_seen,%s) WHERE id=%s",
                                           (captured, event["id"]))
                if carrier and not event["details"].get("carrier"):
                    # The earlier, clearer reading had no object; this view showed what it is written on.
                    merged = {**event["details"], "carrier": carrier}
                    merged_kind = "product_text" if carrier.get("label") in PRODUCTS and classify(event["text"])[0] == "text" else None
                    self.db.connection.execute("UPDATE wol_events SET details=%s::jsonb, kind=COALESCE(%s,kind) WHERE id=%s",
                                               (json.dumps(merged, ensure_ascii=False), merged_kind, event["id"]))
            return event["id"]
        if frame_id is None:
            return None   # a repeated reading never creates an event without its frame
        event_id = self.db.connection.execute(
            "INSERT INTO wol_events (session_id,frame_id,first_seen,last_seen,kind,text,confidence,language,details,"
            "vector,vector_model) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s) RETURNING id",
            (sid, frame_id, captured, captured, kind, sign, confidence, language,
             json.dumps(details, ensure_ascii=False), blob, extras.get("vector_model"))).fetchone()["id"]
        self.db.trim_events(sid, EVENT_LIMIT)
        return event_id

    def events(self, sid, token, since=None):
        """This session's sign events (newest first), with vectors decoded; never another session's."""
        self.authorize(sid, token)
        self.drain_ocr()
        rows = self.db.connection.execute(
            "SELECT id,frame_id,first_seen,last_seen,kind,text,confidence,language,details,vector "
            "FROM wol_events WHERE session_id=%s AND last_seen>=%s ORDER BY last_seen DESC LIMIT 100",
            (sid, since if since is not None else 0.0)).fetchall()
        return [{**row, "vector": None if row["vector"] is None else np.frombuffer(bytes(row["vector"]), np.float32)}
                for row in rows]

    def frames(self, sid, token, text="", objects=(), start=None, end=None, limit=100):
        self.authorize(sid, token)
        self.drain_ocr()
        rows = self.db.search(stream=sid, text=text, objects=objects, start=start, end=end, limit=limit)
        return [{**r, "sampled_at": iso(r["captured_at"]), "ocr_evidence": self.db.evidence(r["id"])} for r in rows]

    def image(self, sid, token, frame_id):
        self.authorize(sid, token)
        encoded = self.db.encoded(sid, frame_id)
        if encoded is None:
            raise HTTPException(404, "Frame is unavailable in this session.")
        validate_image(encoded)
        return encoded

    def live(self, sid, token):
        self.authorize(sid, token)
        item = self.latest.get(sid)
        if item is None or self.clock() - item["received_epoch"] > 5:
            self.latest.pop(sid, None)
            raise HTTPException(404, "No recent camera frame. Start the phone sender.")
        return item.copy()

    @staticmethod
    def perception(row):
        """Detector/OCR output recorded for exactly this stored frame."""
        return {"objects": [{"label": o["label"], "confidence": o["confidence"]} for o in row.get("objects", [])],
                "ocr_text": row.get("ocr_text", ""), "detector": row.get("detector")}

    def user_speaking(self, sid, token):
        """The phone reported that the user started speaking (POST /prepare): their turn begins."""
        self.authorize(sid, token)
        self.__dict__.setdefault("speaking_at", {})[sid] = self.clock()

    def user_turn(self, sid):
        """The user is speaking (speech started within USER_TURN_HOLD s) or their question is being answered (until
        save_question). Ordinary obstacle warnings wait meanwhile (awareness.AwarenessTracker.user_turn)."""
        now = self.clock()
        spoke = self.__dict__.get("speaking_at", {}).get(sid)
        asked = self.__dict__.get("asked", {}).get(sid)
        return ((spoke is not None and 0 <= now - spoke <= USER_TURN_HOLD)
                or (asked is not None and 0 <= now - asked <= QUESTION_TURN_MAX))

    def question_arrived(self, sid):
        """Remember when a question reached the worker (memory only, cleared when it is saved)."""
        self.__dict__.setdefault("asked", {})[sid] = self.clock()

    def select(self, sid, token, mode, frame_id, arrival=False, question=False):
        """Return (frame, stored frame id or None, capture time, provenance)."""
        self.authorize(sid, token)
        now = self.clock()
        if arrival:
            self.question_arrived(sid)
        if mode == "current":
            # Freshness is judged at the moment the question arrived: frames that queue behind the
            # question's own work (model loading after a language switch was measured at 2-8 s) must not
            # turn the view the user asked about into "no camera frame". The newest frame still wins.
            asked = self.__dict__.get("asked", {}).get(sid)
            reference = asked if question and asked is not None and 0 <= now - asked <= QUESTION_HOLD else now
            # The newest real camera pixels that passed decoding, sequence/time and
            # quality checks. Never an older or rejected frame, never a fabrication.
            item = self.current.get(sid)
            pinned = self.pinned.get(sid)
            # Diagnostics: was a view pre-encoded at a pause, and was it still fresh enough to answer from?
            pin = "none" if pinned is None else "used"
            if pinned is not None and reference - pinned["captured_at"] <= CURRENT_MAX_AGE:
                # The frame from the moment the user paused in the question, already encoded by Qwen.
                item = pinned
            elif pinned is not None:
                pin = f"expired ({reference - pinned['captured_at']:.1f} s old)"
            if item is None or reference - item["captured_at"] > CURRENT_MAX_AGE:
                latest = self.latest.get(sid)
                if latest and now - latest["received_epoch"] <= CURRENT_MAX_AGE and latest.get("issue"):
                    problem = {"dark": "too dark", "blur": "too blurry", "motion_blur": "blurred by motion",
                               "plain": "only a plain surface", "bright": "too bright"}.get(latest["issue"], "unusable")
                    raise HTTPException(404, f"The current camera view is {problem}. Hold the camera steady "
                                             "on the scene with enough light, then ask again.")
                raise HTTPException(404, "No usable camera frame from the last three seconds. "
                                         "Check that the camera is running, then ask again.")
            provenance = {"source": "live", "sequence": item["sequence"],
                          "age_seconds": round(max(0.0, now - item["captured_at"]), 3), "perception": None,
                          # Same-frame live detections (may be wrong); None without a detector.
                          "live_objects": item.get("objects"), "facing": item.get("facing", "unknown"),
                          "prepared": item is self.pinned.get(sid), "pin": pin}
            if item["frame_id"] is not None:
                rows = self.db.search(stream=sid, start=item["captured_at"], end=item["captured_at"], limit=5)
                row = next((r for r in rows if r["id"] == item["frame_id"]), None)
                if row is not None:
                    provenance["perception"] = self.perception(row)
            return VisualFrame(item["image"], "image/jpeg"), item["frame_id"], item["sampled_at"], provenance
        if frame_id is None:
            raise HTTPException(422, "Historical questions require an explicit frame_id from session search.")
        image = self.image(sid, token, frame_id)
        rows = self.frames(sid, token)
        row = next((r for r in rows if r["id"] == frame_id), None)
        if row is None:
            raise HTTPException(404, "Frame is unavailable.")
        provenance = {"source": "stored", "sequence": None,
                      "age_seconds": round(max(0.0, now - row["captured_at"]), 3),
                      "perception": self.perception(row)}
        return VisualFrame(image, "image/jpeg"), frame_id, row["sampled_at"], provenance

    def question_seed(self,sid,token):
        """Real pixels for initial validation; final mode is decided after STT."""
        self.question_arrived(sid)
        try:return self.select(sid,token,'current',None)
        except HTTPException as error:
            if error.status_code!=404:raise
        rows=self.frames(sid,token,limit=1)
        if not rows:raise HTTPException(404,'No camera or visual memory evidence is available.')
        return self.select(sid,token,'historical',rows[0]['id'])

    # --- Image embeddings (image_embeddings.py, docs/evaluation/VISUAL_EMBEDDINGS.md) ---------------------------------------
    def visual_wait(self):
        """Why background image embeddings must wait now (None = may run): live work always comes first."""
        from backend.integration import image_embeddings as ie
        if ie.user_speaking():
            return "user_speaking"
        if not self.voice_idle():
            return "conversation"
        if time.monotonic() - self.__dict__.get("urgent_alert_at", -1e9) < ie.URGENT_HOLD:
            return "urgent_warning"
        recent = sorted(self.__dict__.get("recent_frame_ms", []))
        if recent and recent[len(recent) // 2] > ie.FRAME_BEHIND_MS:
            return "camera_behind"
        return ie.system_pressure()

    def pump_visual(self):
        """Store finished image embeddings (worker thread: one DB connection) and start the next job when allowed.
        A vector is written only while its frame still exists in its session, so a stopped session, an expired
        one or a pruned frame never gets an embedding back."""
        from backend.integration import image_embeddings as ie
        if self.visual is None:
            return
        for sid, frame_id, vector, _ in self.visual.pump():
            if sid not in self.pipelines:
                self.visual.stats["dropped_deleted"] += 1
                continue
            try:
                with self.db.connection.transaction():
                    self.db.connection.execute(
                        "INSERT INTO embeddings (frame_id,model,vector,dimensions,revision,normalization) "
                        "SELECT %s,%s,%s,%s,%s,%s WHERE EXISTS (SELECT 1 FROM frames WHERE id=%s AND stream=%s) "
                        "ON CONFLICT (frame_id) DO UPDATE SET model=EXCLUDED.model,vector=EXCLUDED.vector,"
                        "dimensions=EXCLUDED.dimensions,revision=EXCLUDED.revision,normalization=EXCLUDED.normalization",
                        (frame_id, ie.MODEL_ID, np.asarray(vector, np.float32).tobytes(), ie.DIMENSIONS, ie.REVISION,
                         ie.NORMALIZATION, frame_id, sid))
            except Exception as exc:   # type only; the frame simply stays without a vector (coverage shows it)
                logger.error("Storing an image embedding failed: %s", type(exc).__name__)
                continue
        # The text encoder (+128 MB) is NOT pre-loaded (measured 2026-11-28: the laptop is RAM-bound); the route loads
        # it outside the worker when an appearance question actually arrives (routes.ScopedProvider.retrieve).
        self.visual_backfill()

    def visual_backfill(self):
        """At most every 5 s, when idle: queue one stored frame of a live session that has no current vector yet
        (frames that waited while the queue was full, or stored while image embeddings were off)."""
        from backend.integration import image_embeddings as ie
        now = time.monotonic()
        if not self.visual.idle() or now - self.__dict__.get("visual_backfill_at", -1e9) < 5 or not self.pipelines:
            return
        self.visual_backfill_at = now
        if self.visual_wait() is not None:
            return
        skip = self.__dict__.setdefault("visual_skip", set())
        row = self.db.connection.execute(
            "SELECT f.id, f.stream FROM frames f JOIN wol_sessions s ON s.id=f.stream "
            "LEFT JOIN embeddings e ON e.frame_id=f.id AND e.model=%s AND e.revision=%s "
            "WHERE e.frame_id IS NULL AND NOT (f.id = ANY(%s)) ORDER BY f.captured_at DESC LIMIT 1",
            (ie.MODEL_ID, ie.REVISION, list(skip))).fetchone()
        if row is None or row["stream"] not in self.pipelines:
            return
        skip.add(row["id"])   # one attempt per frame: a frame that fails is not retried forever
        encoded = self.db.encoded(row["stream"], row["id"])
        image = None if encoded is None else decode_jpeg(encoded)
        if image is not None:
            self.visual.enqueue(row["stream"], row["id"], image)

    def visual_coverage(self, sid):
        from backend.integration import image_embeddings as ie
        row = self.db.connection.execute(
            "SELECT count(*) AS stored, count(e.frame_id) AS embedded FROM frames f LEFT JOIN embeddings e "
            "ON e.frame_id=f.id AND e.model=%s AND e.revision=%s WHERE f.stream=%s", (ie.MODEL_ID, ie.REVISION, sid)).fetchone()
        waiting = sum(1 for item in self.visual.queue if item[0] == sid) if self.visual is not None else 0
        return {"stored_views": row["stored"], "embedded": row["embedded"], "waiting": waiting}

    def visual_vectors(self, sid):
        """(frame ids, n x 512 matrix) of this session's embedded views (current model only)."""
        from backend.integration import image_embeddings as ie
        rows = self.db.connection.execute(
            "SELECT e.frame_id, e.vector FROM embeddings e JOIN frames f ON f.id=e.frame_id "
            "WHERE f.stream=%s AND e.model=%s AND e.revision=%s", (sid, ie.MODEL_ID, ie.REVISION)).fetchall()
        if not rows:
            return [], None
        return [r["frame_id"] for r in rows], np.stack([np.frombuffer(bytes(r["vector"]), np.float32) for r in rows])

    def visual_similarities(self, sid, question, language=None):
        """Appearance similarity of the question to every embedded stored view, or None when this question is not
        a visual description, image embeddings are off/unprovisioned, or the query encoder is still loading (then
        the existing time/object lookup answers and the encoder loads in the background)."""
        from backend.integration import image_embeddings as ie
        from backend.integration.memory import VISUAL_ACCEPT, visual_query
        if self.visual is None:
            return None
        phrase = visual_query(question)
        language = language if language in ("en", "fr", "ar") else None
        encoder = ie.text_encoder()
        if not phrase or encoder is None or not ie.text_available(language):
            return None
        if not encoder.loaded(language):
            ie.warm_text(language)
            return None
        ids, matrix = self.visual_vectors(sid)
        if matrix is None:
            return None
        started = time.perf_counter()
        scores = matrix @ encoder.encode(phrase, language)
        kind = ie.encoder_kind(language)
        return {"query": phrase, "scores": dict(zip(ids, (float(s) for s in scores))), "encoder": kind,
                "accept": VISUAL_ACCEPT[kind], "coverage": self.visual_coverage(sid),
                "ms": round((time.perf_counter() - started) * 1000, 1)}

    def visual_rank(self, sid, token, vector, limit=5, exclude=None, query=None, encoder=None):
        """Stored views of this session ranked by cosine similarity to ``vector`` (a CLIP text or image vector).
        Returns frame metadata and scores only (no pixels, no vectors)."""
        from backend.integration.memory import LABEL_BONUS, VISUAL_ACCEPT, query_labels, visual_scores
        self.authorize(sid, token)
        if self.visual is None:
            raise HTTPException(503, "Image search is not available (image embeddings are off or not provisioned).")
        ids, matrix = self.visual_vectors(sid)
        coverage = self.visual_coverage(sid)
        if matrix is None:
            return {"query": query, "results": [], "coverage": coverage, "answered": False}
        rows = {r["id"]: r for r in self.db.search(stream=sid, limit=100)}
        scores = matrix @ np.asarray(vector, np.float32)
        labels = query_labels(query) if query else []
        if labels:
            scores = visual_scores(scores, [[o["label"] for o in rows.get(i, {}).get("objects", [])] for i in ids], labels)
        order = [i for i in np.argsort(-scores) if ids[i] != exclude and ids[i] in rows][:limit]
        accept = VISUAL_ACCEPT.get(encoder) if encoder else None
        results = [{"frame_id": ids[i], "similarity": round(float(scores[i]), 3), "sampled_at": iso(rows[ids[i]]["captured_at"]),
                    "objects": sorted({o["label"] for o in rows[ids[i]].get("objects", [])}),
                    "ocr_text": rows[ids[i]].get("ocr_text", "")} for i in order]
        return {"query": query, "encoder": encoder, "accept": accept, "label_bonus": LABEL_BONUS if labels else 0.0,
                "results": results, "coverage": coverage,
                "answered": bool(results) and (accept is None or results[0]["similarity"] >= accept)}

    def visual_frame_vector(self, sid, token, frame_id):
        """The stored vector of one of this session's frames (for "similar views"), or 404/409."""
        from backend.integration import image_embeddings as ie
        self.authorize(sid, token)
        if self.visual is None:
            raise HTTPException(503, "Image search is not available (image embeddings are off or not provisioned).")
        row = self.db.connection.execute(
            "SELECT e.vector FROM embeddings e JOIN frames f ON f.id=e.frame_id WHERE f.stream=%s AND f.id=%s "
            "AND e.model=%s AND e.revision=%s", (sid, frame_id, ie.MODEL_ID, ie.REVISION)).fetchone()
        if row is None:
            exists = self.db.connection.execute("SELECT 1 FROM frames WHERE stream=%s AND id=%s", (sid, frame_id)).fetchone()
            raise HTTPException(409 if exists else 404, "This view has no image embedding yet." if exists else
                                "Frame is unavailable in this session.")
        return np.frombuffer(bytes(row["vector"]), np.float32)

    def visual_current(self, sid, token):
        """The newest privacy-checked live view (redacted JPEG) for "find views like what I see now"."""
        self.authorize(sid, token)
        item = self.current.get(sid)
        if item is None or self.clock() - item["captured_at"] > CURRENT_MAX_AGE:
            raise HTTPException(404, "No fresh camera view. Start the camera first.")
        return item["image"]

    def visual_status(self, sid, token):
        self.authorize(sid, token)
        from backend.integration import image_embeddings as ie
        return {"enabled": ie.enabled(), "available": self.visual is not None, "model": ie.MODEL_ID, "revision": ie.REVISION,
                "dimensions": ie.DIMENSIONS, "coverage": self.visual_coverage(sid) if self.visual is not None else None,
                "indexer": self.visual.report() if self.visual is not None else None,
                "text_languages": [l for l in ("en", "fr", "ar") if ie.text_available(l)]}

    def distinct_scenes(self, sid, ids, limit=3, same=0.9):
        """The first ``limit`` candidate views that show DIFFERENT scenes: a view whose stored CLIP image vector is
        closer than ``same`` (cosine) to an already chosen one is the same scene and is skipped. 2026-11-29 diagnosis: all
        three Qwen checks for « une grande roue » went to views of one bicycle-wheel scene, so the ferris wheel stored
        earlier was never examined. Views without a vector keep their place."""
        try:
            frame_ids, matrix = self.visual_vectors(sid)
        except Exception:
            return ids[:limit]
        vectors = {} if matrix is None else dict(zip(frame_ids, matrix))
        chosen = []
        for frame_id in ids:
            vector = vectors.get(frame_id)
            if vector is not None and any(vectors.get(c) is not None and float(vector @ vectors[c]) >= same for c in chosen):
                continue
            chosen.append(frame_id)
            if len(chosen) == limit:
                break
        return chosen

    def before_current_scene(self, sid, rows):
        """``rows`` without the newest stored views that show the scene still in front of the camera.

        Same scene test as the frame selector's (selection.SCENE_CHANGE_BITS on a 9x8 gradient hash: the same scene
        shifted or re-encoded <= 16 bits apart, different COCO scenes >= 18, measured). Walks newest first and stops at
        the first different scene, so only a few stored JPEGs are decoded. No fresh live view: rows unchanged."""
        import cv2
        from backend.integration.selection import SCENE_CHANGE_BITS
        item = self.current.get(sid)
        if item is None or self.clock() - item["captured_at"] > CURRENT_MAX_AGE:
            return rows

        def gradient_hash(data):
            gray = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_4)
            if gray is None:
                return None
            tiny = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
            return tiny[:, 1:] > tiny[:, :-1]
        live = gradient_hash(item["image"])
        if live is None:
            return rows
        same = set()
        for row in sorted(rows, key=lambda r: -r["captured_at"]):
            encoded = self.db.encoded(sid, row["id"])
            stored = gradient_hash(encoded) if encoded is not None else None
            if stored is None or np.count_nonzero(stored != live) > SCENE_CHANGE_BITS:
                break
            same.add(row["id"])
        return [row for row in rows if row["id"] not in same]

    def recall(self,sid,token,question,anchor=None,language=None):
        """Historical evidence: sign events first (hybrid ranking), else Mira's frame lookup."""
        from backend.integration.memory import (choose, explicit_text, object_memory_question, object_place_question,
                                                rank_events, specific_terms, text_question, visual_candidates, _folded_question)
        now=self.clock()
        from backend.integration.memory import list_intent
        # Sign memory first for text questions; a question that only names a door ("What was next to the blue door?")
        # falls back to the object/appearance search when no sign matches. "Where did I see X" (2026-11-28), "Did I see a
        # bottle?" and "What was next to the bottle?" (2026-11-29) go there directly: they ask about the view, not the label.
        textual = ((text_question(question) and not object_place_question(question) and not object_memory_question(question))
                   or list_intent(question))
        event = None
        if textual:
            events=self.events(sid,token,since=now-900)
            if list_intent(question):
                # "What signs did we pass?": every recorded sign of the last 15 minutes, newest first.
                if not events:
                    raise HTTPException(404,'No matching sign was recorded in this session.')
                keys=('id','frame_id','first_seen','last_seen','kind','text','confidence','language','details')
                listed=[{**{k:e[k] for k in keys},'others':e.get('others',[])} for e in sorted(events,key=lambda e:-e['last_seen'])]
                result=self.select(sid,token,'historical',listed[0]['frame_id'])
                result[3]['memory']={'event':listed[0],'alternatives':[],'ambiguous':False,'list':listed,
                                     'reasons':['list of recorded signs'],'semantic':False,'embedding_ms':None,
                                     'events_considered':len(events)}
                result[3]['retrieval_method']='event memory: all recorded signs'
                return result
            if anchor is None:
                cited=self.db.connection.execute(
                    "SELECT response->'memory'->>'event_id' AS event FROM wol_questions WHERE session_id=%s "
                    "AND response->'memory'->>'event_id' IS NOT NULL ORDER BY id DESC LIMIT 1",(sid,)).fetchone()
                anchor=int(cited['event']) if cited else None
            vector=None
            from backend.integration import embeddings
            embedder=embeddings.shared()
            if events and embedder is not None and specific_terms(_folded_question(question)):
                started=time.perf_counter()
                vector=embedder.embed([question],'query')[0]
                embed_ms=round((time.perf_counter()-started)*1000,1)
            else:embed_ms=None
            ranked=rank_events(events,question,now,anchor=anchor,query_vector=vector)
            event=ranked['choice']
            if event is None and explicit_text(question):
                raise HTTPException(404,'No matching sign was recorded in this session.')
        if textual and event is not None:
            result=self.select(sid,token,'historical',event['frame_id'])
            public=lambda e:{**{k:e[k] for k in ('id','frame_id','first_seen','last_seen','kind','text','confidence','language','details')},'others':e.get('others',[])}
            result[3]['memory']={'event':public(event),'alternatives':[public(e) for e in ranked['alternatives']],
                                 'ambiguous':ranked['ambiguous'],'reasons':ranked['reasons'],'semantic':ranked['semantic'],
                                 'fact':ranked.get('fact'),'carrier':ranked.get('carrier'),
                                 'carrier_unconfirmed':ranked.get('carrier_unconfirmed',False),
                                 'embedding_ms':embed_ms,'events_considered':len(events)}
            result[3]['retrieval_method']='event memory: time/exact text/type/semantic/sequence'
            return result
        rows=self.frames(sid,token,start=self.clock()-900,end=self.clock()+2,limit=100)
        from backend.integration.memory import earlier_view_question
        if earlier_view_question(question):
            # "What was in front of me earlier?": stored views of the scene still in front of the camera are not "earlier".
            rows=self.before_current_scene(sid,rows)
        visual=self.visual_similarities(sid,question,language)
        row=choose(rows,question,self.clock(),visual=visual)
        if row is None and visual is not None:
            # No view reaches the acceptance score: the best few candidates go to a yes/no check by Qwen
            # (routes.ScopedProvider.verify_candidates) instead of an immediate "no saved view".
            ids=self.distinct_scenes(sid,visual_candidates(rows,question,self.clock(),visual,limit=12))
            if ids:
                ranked=sorted(visual['scores'].values(),reverse=True)
                return {'verify':ids,'visual':{'query':visual['query'],'encoder':visual['encoder'],'accept':visual['accept'],
                                               'coverage':visual['coverage'],'query_ms':visual['ms'],'views_compared':len(ranked),
                                               'scores':{i:round(visual['scores'][i],3) for i in ids},
                                               'ranks':{i:ranked.index(visual['scores'][i])+1 for i in ids}}}
        if row is None:
            if visual is not None:
                from backend.integration.memory import VISUAL_MISS
                raise HTTPException(404,VISUAL_MISS+' Views are saved only now and then, so it may still have been there.')
            raise HTTPException(404,'No matching historical evidence in this session. Browse visual memory or ask about a specific saved frame.')
        via_visual=bool(row.pop('_via_visual',False)); weak=bool(row.pop('_weak',False))
        result=self.select(sid,token,'historical',row['id'])
        if via_visual:
            ranked=sorted(visual['scores'].values(),reverse=True)
            result[3]['visual']={'query':visual['query'],'similarity':round(visual['scores'][row['id']],3),
                                 'rank':ranked.index(visual['scores'][row['id']])+1,'views_compared':len(ranked),
                                 'encoder':visual['encoder'],'accept':visual['accept'],'coverage':visual['coverage'],
                                 'query_ms':visual['ms'],'weak_match_in_time_window':weak}
            result[3]['retrieval_method']='visual memory: image embeddings + objects + time'
        else:
            result[3]['retrieval_method']='scoped time/text/object lookup'
        return result

    @property
    def pinned(self):
        """sid -> pinned live frame (created lazily, so partially constructed test workers have it too)."""
        return self.__dict__.setdefault("_pinned", {})

    @pinned.setter
    def pinned(self, value):
        self.__dict__["_pinned"] = value

    def pin_current(self, sid, token, follow_up=False):
        """The user paused inside a question: pin the newest checked live frame and return its (redacted)
        bytes for pre-encoding, or None when there is no fresh frame. Memory only; cleared like `current`.

        ``follow_up``: a re-pin after an earlier pause of the same question was encoded. Refused once that
        question has reached the worker (it already chose its frame) or when the newest frame is the pin."""
        self.authorize(sid, token)
        now = self.clock()
        item = self.current.get(sid)
        if item is None or now - item["captured_at"] > CURRENT_MAX_AGE:
            return None
        pinned_at = self.__dict__.setdefault("pinned_at", {})
        if follow_up:
            asked = self.__dict__.get("asked", {}).get(sid)
            if (asked is not None and asked >= pinned_at.get(sid, 0.0)) or item is self.pinned.get(sid):
                return None
        self.pinned[sid] = item
        pinned_at[sid] = now
        return item["image"]

    def save_question(self, sid, token, response, mode, frame_id):
        self.authorize(sid, token)  # Recheck expiry/revocation after model await.
        self.pinned.pop(sid, None)  # the next question pins its own view
        self.__dict__.get("asked", {}).pop(sid, None)
        self.__dict__.get("speaking_at", {}).pop(sid, None)   # the user's turn is over: warnings may be said again
        with self.db.connection.transaction():
            question_id = self.db.connection.execute(
                "INSERT INTO wol_questions (session_id,received_at,frame_id,evidence_mode,response) "
                "VALUES (%s,%s,%s,%s,%s::jsonb) RETURNING id",
                (sid, self.clock(), frame_id, mode, json.dumps(response, ensure_ascii=False))).fetchone()["id"]
            self.db.connection.execute(
                "DELETE FROM wol_questions WHERE session_id=%s AND id NOT IN "
                "(SELECT id FROM wol_questions WHERE session_id=%s ORDER BY id DESC LIMIT 100)", (sid, sid))
        return question_id

    def recent_turns(self, sid, token, window=180.0, limit=3):
        """The last few questions/answers of THIS session (oldest first), for follow-up questions.

        Only text the session already stored (its own answers); bounded in number and age so an
        old exchange is never treated as context. Each turn says where its answer came from."""
        self.authorize(sid, token)
        now = self.clock()
        rows = self.db.connection.execute(
            "SELECT received_at, response FROM wol_questions WHERE session_id=%s ORDER BY id DESC LIMIT %s",
            (sid, limit)).fetchall()
        turns = []
        for row in reversed(rows):
            response, age = row["response"] or {}, now - float(row["received_at"])
            if age > window or not response.get("question") or not response.get("answer"):
                continue
            memory = response.get("memory") or {}
            turns.append({"question": str(response["question"])[:300], "answer": str(response["answer"])[:400],
                          "age_seconds": round(max(0.0, age), 1), "evidence_mode": response.get("evidence_mode"),
                          "source": response.get("answer_source"), "event_id": memory.get("event_id")})
        return turns

    def recall_event(self, sid, token, event_id):
        """The stored frame of one sign event of this session (a follow-up to the answer that cited it)."""
        now = self.clock()
        event = next((e for e in self.events(sid, token, since=now - 900) if e["id"] == event_id), None)
        if event is None:
            raise HTTPException(404, "That sign is no longer in this session's memory.")
        result = self.select(sid, token, "historical", event["frame_id"])
        public = {**{k: event[k] for k in ("id", "frame_id", "first_seen", "last_seen", "kind", "text", "confidence",
                                           "language", "details")}, "others": event.get("others", [])}
        result[3]["memory"] = {"event": public, "alternatives": [], "ambiguous": False,
                               "reasons": ["follow-up to the previous answer"], "semantic": False,
                               "embedding_ms": None, "events_considered": 1}
        result[3]["follow_up"] = True
        result[3]["retrieval_method"] = "follow-up: the sign cited by the previous answer"
        return result

    def speech(self, sid, token, question_id, alert_id=None, phrase=None):
        row_session = self.authorize(sid, token)
        from backend.integration.speech import LocalSpeech
        if self.synthesizer is None:self.synthesizer=LocalSpeech()
        if phrase is not None:
            from backend.integration.awareness import NOTICES
            if phrase not in NOTICES:raise HTTPException(422,'Unknown phrase.')
            spoken=self.spoken_language(sid,row_session)
            language=spoken if spoken in NOTICES[phrase] else 'en'
            key=(NOTICES[phrase][language],language)
            if key not in self.alert_audio:
                self.alert_audio[key]=self.synthesizer.synthesize(*key)
                while len(self.alert_audio)>32:self.alert_audio.pop(next(iter(self.alert_audio)))
            return self.alert_audio[key]
        if alert_id is not None:
            # Only server-generated alert text from this session, never client text.
            alert=self.alerts.get(sid,{}).get(alert_id)
            if alert is None or self.clock()-alert['at']>30:raise HTTPException(404,'Alert unavailable in this session.')
            key=(alert['text'],alert['language'])
            if key not in self.alert_audio:
                self.alert_audio[key]=self.synthesizer.synthesize(*key)
                while len(self.alert_audio)>32:self.alert_audio.pop(next(iter(self.alert_audio)))
            self.authorize(sid,token)
            return self.alert_audio[key]
        row=self.db.connection.execute('SELECT response FROM wol_questions WHERE session_id=%s AND id=%s',
                                       (sid,question_id)).fetchone()
        if row is None:raise HTTPException(404,'Answer unavailable in this session.')
        audio,voice=self.synthesizer.synthesize(row['response']['answer'],row['response']['language'])
        self.authorize(sid,token)
        return audio,voice

    def speech_plan(self, sid, token, question_id, alert_id=None, phrase=None, voice='piper'):
        """Worker part of /speech: authorize and resolve the text (never client text); cached audio if any."""
        row_session = self.authorize(sid, token)
        if phrase is not None:
            from backend.integration.awareness import NOTICES
            if phrase not in NOTICES:
                raise HTTPException(422, 'Unknown phrase.')
            spoken = self.spoken_language(sid, row_session)
            language = spoken if spoken in NOTICES[phrase] else 'en'
            text, cache = NOTICES[phrase][language], True
        elif alert_id is not None:
            alert = self.alerts.get(sid, {}).get(alert_id)
            if alert is None or self.clock() - alert['at'] > 30:
                raise HTTPException(404, 'Alert unavailable in this session.')
            text, language, cache = alert['text'], alert['language'], True
        else:
            row = self.db.connection.execute('SELECT response FROM wol_questions WHERE session_id=%s AND id=%s',
                                              (sid, question_id)).fetchone()
            if row is None:
                raise HTTPException(404, 'Answer unavailable in this session.')
            text, language, cache = row['response']['answer'], row['response']['language'], False
        # Piper audio keeps its original cache key; the natural voice has its own (never mixed).
        key = (text, language) if voice == 'piper' else (text, language, voice)
        cached = self.alert_audio.get(key) if cache else None
        return {"text": text, "language": language, "cache": cache, "audio": cached, "voice": voice, "key": key}

    def synthesize_locked(self, text, language, engine='piper'):
        """Offline synthesis for a request (answer, replay): marks voice activity (background work pauses)."""
        self.__dict__["speech_activity"] = time.monotonic()
        return self._synthesize(text, language, engine)

    def _synthesize(self, text, language, engine='piper'):
        """Offline synthesis outside the worker thread (one synthesis at a time; espeak-ng is process-global)."""
        import threading
        from backend.integration.speech import LocalSpeech
        lock = self.__dict__.setdefault("speech_lock", threading.Lock())
        with lock:
            if self.synthesizer is None:
                self.synthesizer = LocalSpeech()
            if engine == 'piper':
                return self.synthesizer.synthesize(text, language)
            kokoro = self.synthesizer.kokoro_voice(language)
            if kokoro is None:
                return self.synthesizer.synthesize(text, language, engine)   # natural Arabic = Piper
            phonemes = kokoro.phonemes(text, language)                       # espeak-ng: milliseconds, locked
        # Neural inference (~0.3-1 s per sentence on the CPU) outside the lock: a Piper warning is never queued
        # behind an answer sentence.
        return kokoro.render(phonemes, language)

    def speech_deliver(self, sid, token, plan):
        """Recheck access after synthesis (expiry/revocation), cache server phrases, return audio."""
        self.authorize(sid, token)
        if plan["cache"]:
            self.alert_audio[plan.get("key") or (plan["text"], plan["language"])] = plan["audio"]
            while len(self.alert_audio) > 32:
                self.alert_audio.pop(next(iter(self.alert_audio)))
        return plan["audio"]

    def questions(self, sid, token):
        self.authorize(sid, token)
        return self.db.connection.execute(
            "SELECT id,received_at,frame_id,evidence_mode,response FROM wol_questions "
            "WHERE session_id=%s ORDER BY id DESC LIMIT 100", (sid,)).fetchall()

    def close(self):
        try:
            for row in self.db.connection.execute("SELECT id FROM wol_sessions").fetchall():
                self.delete(row["id"])
        finally:
            for extractor in self.extractors.values():
                close = getattr(extractor, "close", None)
                if close:
                    with suppress(Exception):
                        close()
            self.latest.clear()
            self.current.clear()
            self.pinned.clear()
            self.awareness.clear()
            self.motion.clear()
            self.expansion.clear()
            self.privacy_stats.clear()
            self.alerts.clear()
            self.ocr_pending = []
            self.ocr_waiting.clear()
            self.ocr_executor.shutdown(wait=False, cancel_futures=True)
            if getattr(self, "visual", None) is not None:
                self.visual.close()
            if getattr(self, "fast_pool", None):
                self.fast_pool.shutdown(wait=False, cancel_futures=True)
            self.pipelines.clear()
            self.synthesizer=None
            self.db.close()


class SameFrameDetections:
    """Detector stand-in for Mira's pipeline: this frame's awareness detections at 0.5."""
    def __init__(self, detector, detections, shape):
        self.detector, self.detections, self.shape = detector, detections, shape[:2]
        self.name = detector.name
        self.confidence = getattr(detector, "confidence", 0.5)

    def predict(self, image):
        if image.shape[:2] != self.shape:  # resized by the selector: run the real detector
            return self.detector.predict(image)
        return [d for d in self.detections if float(d.confidence) >= self.confidence]


class IntegrationService:
    def __init__(self, settings, worker_factory=SessionWorker):
        self.settings, self.worker_factory = settings, worker_factory
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-session")
        self.busy = False
        self.active = None
        self.worker = None
        self.control_waiters = 0
        self.question_busy = False
        self.frame_waiting = False

    async def control(self, name, *args):
        """Bounded wait for small control/SQL operations; frames never queue here.

        Freshness is checked on the worker at execution, never at admission time.
        Native inference stays single-threaded; at most eight 10s waiters exist.
        """
        if self.control_waiters >= 8:
            raise HTTPException(429, "Control requests are busy. Retry later.")
        self.control_waiters += 1
        deadline = asyncio.get_running_loop().time()+10
        try:
            while True:
                remaining = deadline-asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise HTTPException(429, "Processing is busy. Retry later.")
                if self.active is not None and not self.active.done():
                    try:
                        await asyncio.wait_for(asyncio.shield(self.active), remaining)
                    except TimeoutError:
                        raise HTTPException(429, "Processing is busy. Retry later.") from None
                    except HTTPException:
                        pass
                    except Exception:
                        pass
                try:
                    return await self.call(name, *args)
                except HTTPException as exc:
                    if exc.status_code != 429 or self.active is None or self.active.done():
                        raise
        finally:
            self.control_waiters -= 1

    async def frame(self, *args):
        """Admit one camera frame. A frame that arrives while a SHORT operation runs (an SQL lookup, a speech
        plan, a question's frame selection) waits up to FRAME_WAIT instead of being rejected at once: measured
        on the phone as "dropped frames" (2026-11-23). At most one frame waits; a second one, or a longer wait,
        is still rejected with 429, so no queue of stale frames can build up."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + FRAME_WAIT
        while self.active is not None and not self.active.done():
            remaining = deadline - loop.time()
            if remaining <= 0 or getattr(self, "frame_waiting", False):
                raise HTTPException(429, "Processing is busy. Drop this sample or retry later.", headers={"Retry-After": "1"})
            self.frame_waiting = True
            try:
                await asyncio.wait_for(asyncio.shield(self.active), remaining)
            except TimeoutError:
                raise HTTPException(429, "Processing is busy. Drop this sample or retry later.", headers={"Retry-After": "1"}) from None
            except Exception:
                pass   # the other operation's own failure is reported to its own caller
            finally:
                self.frame_waiting = False
        return await self.call("ingest", *args)

    async def start(self):
        try:
            self.worker = await asyncio.get_running_loop().run_in_executor(
                self.executor, self.worker_factory, self.settings)
        except Exception:
            self.executor.shutdown(wait=False, cancel_futures=True)
            raise RuntimeError("Integration startup failed. Check PostgreSQL, dependencies and local detection weights.") from None

    async def call(self, name, *args):
        if self.active is not None and not self.active.done():
            raise HTTPException(429, "Processing is busy. Drop this sample or retry later.", headers={"Retry-After": "1"})
        self.busy = True
        future = asyncio.get_running_loop().run_in_executor(self.executor, getattr(self.worker, name), *args)
        self.active = future
        # Timeout/cancellation cannot stop native inference or an in-flight SQL call.
        # Keep admission closed until it really finishes; no hidden queue/fallback.
        def finished(done):
            if self.active is done:
                self.busy = False
                self.active = None
            if not done.cancelled():
                done.exception()  # Retrieve late errors without logging private diagnostics.
        future.add_done_callback(finished)
        try:
            return await asyncio.wait_for(asyncio.shield(future), timeout=120)
        except TimeoutError:
            raise HTTPException(504, "Processing timed out. Check session state before retrying.") from None
        except HTTPException:
            raise
        except Exception as exc:
            # Operation and exception TYPE only: messages may contain private media/text details.
            logger.error("Integration worker operation %s failed: %s", name, type(exc).__name__)
            raise HTTPException(503, "Integration service failed. Check local dependencies and configuration.") from None

    async def close(self):
        # Queued behind any surviving native operation, never block the event loop.
        try:
            if self.worker:
                future = asyncio.get_running_loop().run_in_executor(self.executor, self.worker.close)
                await asyncio.wait_for(asyncio.shield(future), 15)
        finally:
            self.executor.shutdown(wait=False, cancel_futures=False)
