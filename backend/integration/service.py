"""One serialized model/database owner with bounded admission and explicit scope."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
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
from backend.mira.pipeline import Pipeline
from backend.integration.storage import SessionDatabase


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
    def __init__(self, settings, database_factory=SessionDatabase, detector_factory=None,
                 extractor_factory=None, clock=time.time):
        self.settings, self.clock = settings, clock
        self.db = database_factory()
        self.pipelines, self.latest, self.extractors = {}, {}, {}
        self.detector = None
        self.extractor_factory = extractor_factory
        try:
            # Session credentials intentionally do not survive a server restart.
            # Remove only observations owned by recorded integration sessions.
            for row in self.db.connection.execute("SELECT id FROM wol_sessions").fetchall():
                self.db.delete_session(row["id"])
            if settings.detector != "none":
                if detector_factory is None:
                    from backend.mira.detectors import Detector
                    if not Path("yolo26n.pt").is_file():
                        raise ValueError("Provision local yolo26n.pt before integration startup")
                    detector_factory = lambda: Detector("yolo26n", device="cpu", confidence=0.5)
                self.detector = detector_factory()
        except BaseException:
            self.db.close()
            raise

    def sweep(self):
        now = self.clock()
        for row in self.db.connection.execute(
            "SELECT id FROM wol_sessions WHERE expires_at <= %s", (now,)
        ).fetchall():
            self.delete(row["id"])
        for sid, item in list(self.latest.items()):
            if now - item["received_epoch"] > 5:
                del self.latest[sid]

    def create(self, language):
        self.sweep()
        count = self.db.connection.execute("SELECT count(*) AS n FROM wol_sessions").fetchone()["n"]
        if count >= 4:
            raise HTTPException(429, "At most four demo sessions may be active.")
        # Warm language-specific local OCR before accepting any private frames.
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
        sid, token = str(uuid4()), secrets.token_urlsafe(32)
        expires = self.clock() + self.settings.lifetime
        self.db.connection.execute(
            "INSERT INTO wol_sessions (id, token_hash, expires_at, language) VALUES (%s,%s,%s,%s)",
            (sid, hashlib.sha256(token.encode()).hexdigest(), expires, language))
        return {"id": sid, "token": token, "expires_at": iso(expires), "protocol": "1.0"}

    def authorize(self, sid, token):
        row = self.db.connection.execute("SELECT * FROM wol_sessions WHERE id = %s", (sid,)).fetchone()
        if (row is None or row["expires_at"] <= self.clock() or
                not secrets.compare_digest(row["token_hash"], hashlib.sha256(token.encode()).hexdigest())):
            raise HTTPException(401, "Session is unavailable or unauthorized.")
        return row

    def delete(self, sid):
        self.db.delete_session(sid)
        self.pipelines.pop(sid, None)
        self.latest.pop(sid, None)

    def ingest(self, sid, token, image, sequence, captured_at):
        row = self.authorize(sid, token)
        now = self.clock()
        if sequence <= row["last_sequence"] or captured_at <= row["last_capture"]:
            raise HTTPException(409, "Sequence and sampling time must increase. Start a new session after capture resets.")
        if not now - 10 <= captured_at <= now + 2:
            raise HTTPException(422, "Sampling time must be within ten seconds past and two seconds future of server time.")
        if len(self.db.search(stream=sid, limit=101)) >= 100:
            raise HTTPException(429, "Demo storage limit reached. Delete this session and start another.")
        validate_image(image)
        # Physically normalize EXIF before CV/OCR; stored boxes refer to prepared pixels.
        with Image.open(BytesIO(image)) as decoded:
            if decoded.format != "JPEG":
                raise HTTPException(415, "Streaming requires actual JPEG bytes.")
            bgr = np.asarray(ImageOps.exif_transpose(decoded).convert("RGB"))[:, :, ::-1].copy()
        evidence = None

        def recognize(prepared):
            nonlocal evidence
            from ocr import build_evidence
            extractor = self.extractors[row["language"]]
            started = time.perf_counter()
            evidence = build_evidence(extractor.extract_text(prepared), language=extractor.language,
                                      image_size=(prepared.shape[1], prepared.shape[0]),
                                      processing_seconds=time.perf_counter() - started)
            return evidence["text"]

        pipeline = self.pipelines.setdefault(sid, Pipeline(self.db, self.detector))
        pipeline.ocr = recognize if self.settings.ocr else None
        try:
            with self.db.connection.transaction():
                outcome = pipeline.ingest(bgr, captured_at, stream=sid)
                if evidence is not None and outcome["stored"]:
                    self.db.save_evidence(outcome["id"], evidence)
                self.db.connection.execute(
                    "UPDATE wol_sessions SET last_sequence=%s,last_capture=%s WHERE id=%s",
                    (sequence, captured_at, sid))
        except BaseException:
            self.pipelines.pop(sid, None)  # Outer commit failed: selector must not advance.
            raise
        finally:
            pipeline.ocr = None  # Do not retain frame-specific OCR closure/results.
        # Retain the bounded original JPEG for preview, even on selection rejection.
        # Re-encoding a <=10 MiB source at a higher quality could exceed that cap.
        # Stored CV/OCR pixels are separately normalized/prepared by the pipeline.
        self.latest[sid] = {"image": image, "sequence": sequence,
                            "sampled_at": iso(captured_at), "received_at": iso(now),
                            "received_epoch": now, "frame_id": outcome.get("id")}
        return {**outcome, "sequence": sequence, "sampled_at": iso(captured_at),
                "received_at": iso(now), "acknowledgment": "processed"}

    def frames(self, sid, token, text="", objects=(), start=None, end=None, limit=100):
        self.authorize(sid, token)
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

    def select(self, sid, token, mode, frame_id):
        if mode == "current":
            self.live(sid, token)
            # Current answers use Mira-selected stored pixels, never rejected raw
            # samples. A duplicate/blur rejection cannot refresh old evidence.
            rows = self.frames(sid, token, start=self.clock()-5, end=self.clock()+2, limit=1)
            if not rows:
                raise HTTPException(404, "No sufficiently recent sampled frame.")
            row = rows[0]
            return VisualFrame(self.image(sid, token, row["id"]), "image/jpeg"), row["id"], row["sampled_at"]
        if frame_id is None:
            raise HTTPException(422, "Historical questions require an explicit frame_id from session search.")
        image = self.image(sid, token, frame_id)
        rows = self.frames(sid, token)
        row = next((r for r in rows if r["id"] == frame_id), None)
        if row is None:
            raise HTTPException(404, "Frame is unavailable.")
        return VisualFrame(image, "image/jpeg"), frame_id, row["sampled_at"]

    def save_question(self, sid, token, response, mode, frame_id):
        self.authorize(sid, token)  # Recheck expiry/revocation after model await.
        with self.db.connection.transaction():
            self.db.connection.execute(
                "INSERT INTO wol_questions (session_id,received_at,frame_id,evidence_mode,response) "
                "VALUES (%s,%s,%s,%s,%s::jsonb)",
                (sid, self.clock(), frame_id, mode, json.dumps(response, ensure_ascii=False)))
            self.db.connection.execute(
                "DELETE FROM wol_questions WHERE session_id=%s AND id NOT IN "
                "(SELECT id FROM wol_questions WHERE session_id=%s ORDER BY id DESC LIMIT 100)", (sid, sid))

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
            self.pipelines.clear()
            self.db.close()


class IntegrationService:
    def __init__(self, settings, worker_factory=SessionWorker):
        self.settings, self.worker_factory = settings, worker_factory
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-session")
        self.busy = False
        self.active = None
        self.worker = None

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
        except Exception:
            raise HTTPException(503, "Integration service failed. Check local dependencies and configuration.") from None

    async def close(self):
        # Queued behind any surviving native operation, never block the event loop.
        try:
            if self.worker:
                future = asyncio.get_running_loop().run_in_executor(self.executor, self.worker.close)
                await asyncio.wait_for(asyncio.shield(future), 15)
        finally:
            self.executor.shutdown(wait=False, cancel_futures=False)
