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
from backend.mira.pipeline import Pipeline
from backend.mira.processing import Config, FrameSelector

logger = logging.getLogger(__name__)
OCR_MAX_PENDING = 2  # stored frames waiting for background OCR; more are kept without text


def run_ocr(extractor, image):
    """Background OCR for one stored frame: (searchable text, full evidence)."""
    from ocr import build_evidence
    started = time.perf_counter()
    lines = extractor.extract_text(image)
    evidence = build_evidence(lines, language=extractor.language, image_size=(image.shape[1], image.shape[0]),
                              processing_seconds=time.perf_counter() - started)
    # Preserve all raw lines/polygons/confidences in the evidence payload.
    # Low-confidence hypotheses must not become searchable factual text.
    return ' '.join(line.text for line in lines if line.confidence >= OCR_MIN_CONFIDENCE), evidence
from backend.integration.storage import SessionDatabase
from backend.integration.selection import CalibratedFrameSelector

# Current-view questions use the newest quality-checked live camera frame this old
# or younger (capture time), whether or not visual memory selected it for storage.
CURRENT_MAX_AGE = 5.0
# Visual memory: new scenes are stored as Mira selects them; an unchanged scene is
# re-stored at most this often. Live questions no longer depend on this heartbeat.
MEMORY_HEARTBEAT = 10.0
# Rolling per-session memory; oldest frames not referenced by a question are pruned.
MEMORY_FRAMES = 100
OCR_MIN_CONFIDENCE = 0.7  # Summary/search policy, not a calibrated accuracy claim.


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
        self.current = {}  # sid -> newest quality-checked live frame (memory only)
        self.awareness = {}  # sid -> AwarenessTracker (live obstacle alerts, memory only)
        self.ocr_pending = []  # (sid, frame_id, future): background OCR for stored frames
        self.ocr_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-ocr-background")
        self.alerts = {}  # sid -> recent server-generated alert texts for speech, bounded
        self.alert_audio = {}  # (text, language) -> synthesized WAV, bounded
        self.synthesizer = None
        self.detector = None
        self.extractor_factory = extractor_factory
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
        for sid, item in list(self.current.items()):
            if now - item["captured_at"] > CURRENT_MAX_AGE:
                del self.current[sid]
        self.release_unused_ocr()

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
        if language not in available_voices():
            return
        try:
            if self.synthesizer is None:
                self.synthesizer = LocalSpeech()
            key = (NOTICES['restored'][language], language)
            if key not in self.alert_audio:
                self.alert_audio[key] = self.synthesizer.synthesize(*key)
        except Exception as exc:  # warm-up only; real requests report their own errors
            logger.error("Speech warm-up failed: %s", type(exc).__name__)

    def set_language(self,sid,token,language):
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

    def delete(self, sid):
        self.db.delete_session(sid)
        self.pipelines.pop(sid, None)
        self.latest.pop(sid, None)
        self.current.pop(sid, None)
        self.awareness.pop(sid, None)
        self.alerts.pop(sid, None)
        self.ocr_pending = [item for item in getattr(self, "ocr_pending", []) if item[0] != sid]

    def ingest(self, sid, token, image, sequence, captured_at, facing="unknown"):
        row = self.authorize(sid, token)
        now = self.clock()
        if sequence <= row["last_sequence"] or captured_at <= row["last_capture"]:
            raise HTTPException(409, "Sequence and sampling time must increase. Start a new session after capture resets.")
        if not now - 10 <= captured_at <= now + 2:
            raise HTTPException(422, "Sampling time must be within ten seconds past and two seconds future of server time.")
        validate_image(image)
        # Physically normalize EXIF before CV/OCR; stored boxes refer to prepared pixels.
        with Image.open(BytesIO(image)) as decoded:
            if decoded.format != "JPEG":
                raise HTTPException(415, "Streaming requires actual JPEG bytes.")
            bgr = np.asarray(ImageOps.exif_transpose(decoded).convert("RGB"))[:, :, ::-1].copy()
        submitted = None

        def recognize(prepared):
            nonlocal submitted
            if getattr(pipeline.selector, "last_reason", None) == "heartbeat":
                # Unchanged scene re-saved for memory: its first ("new") frame already has the
                # text; no text is copied, so no evidence is fabricated for this frame.
                return ''
            if len(self.ocr_pending) >= OCR_MAX_PENDING:
                return ''  # OCR busy: never stall obstacle analysis; this frame keeps no text
            # OCR (1.5-3.7 s CPU, measured) runs beside the worker, not on it: obstacle
            # analysis of the next frames continues. Text/evidence are applied afterwards.
            submitted = self.ocr_executor.submit(run_ocr, self.extractors[row["language"]], prepared.copy())
            return ''

        # Integration-only policy: Mira's selector with webcam-calibrated sharpness
        # (see selection.py). New scenes are evaluated every second; an unchanged
        # sharp scene is re-stored for memory every MEMORY_HEARTBEAT seconds.
        if sid not in self.pipelines:
            self.pipelines[sid] = Pipeline(self.db, self.detector,
                selector=CalibratedFrameSelector(Config(max_interval=MEMORY_HEARTBEAT)))
        pipeline = self.pipelines[sid]
        self.drain_ocr()
        pipeline.ocr = recognize if self.settings.ocr else None
        try:
            with self.db.connection.transaction():
                outcome = pipeline.ingest(bgr, captured_at, stream=sid)
                if outcome["stored"]:
                    # Rolling memory instead of refusing frames: keep the newest
                    # MEMORY_FRAMES; never prune evidence cited by a saved answer.
                    deleted=self.db.prune_memory(sid,MEMORY_FRAMES)
                    if outcome['id'] in deleted:
                        # All slots are cited by retained answers. Current live
                        # pixels still work; don't acknowledge nonexistent memory.
                        outcome={'stored':False,'reason':'memory_full'}
                self.db.connection.execute(
                    "UPDATE wol_sessions SET last_sequence=%s,last_capture=%s WHERE id=%s",
                    (sequence, captured_at, sid))
        except BaseException:
            self.pipelines.pop(sid, None)  # Outer commit failed: selector must not advance.
            raise
        finally:
            pipeline.ocr = None  # Do not retain frame-specific OCR closure/results.
        if submitted is not None:
            if outcome.get("stored"):
                self.ocr_pending.append((sid, outcome["id"], submitted))
            else:
                submitted.cancel()
        # Retain the bounded original JPEG for preview, even on selection rejection.
        # Re-encoding a <=10 MiB source at a higher quality could exceed that cap.
        # Stored CV/OCR pixels are separately normalized/prepared by the pipeline.
        quality = getattr(pipeline.selector, "last_quality", None)
        self.latest[sid] = {"image": image, "sequence": sequence,
                            "sampled_at": iso(captured_at), "received_at": iso(now),
                            "received_epoch": now, "frame_id": outcome.get("id"),
                            "issue": quality and quality["issue"]}
        awareness, live_objects = self.observe(sid, row, bgr, captured_at, quality, facing)
        if quality and quality["usable"]:
            # Real validated pixels for current-view questions, even when memory
            # selection skipped them as a duplicate/interval sample.
            self.current[sid] = {"image": image, "sequence": sequence, "captured_at": captured_at,
                                 "sampled_at": iso(captured_at), "frame_id": outcome.get("id"),
                                 "objects": live_objects, "facing": facing}
        return {**outcome, "sequence": sequence, "sampled_at": iso(captured_at),
                "received_at": iso(now), "acknowledgment": "processed",
                "quality": quality, "current_ready": bool(quality and quality["usable"]),
                "awareness": awareness}

    def observe(self, sid, row, bgr, captured_at, quality, facing):
        """Live obstacle awareness for exactly this frame (see awareness.py)."""
        from backend.integration.awareness import (AwarenessTracker, DEFAULT_CONFIDENCE, DETECT_CONFIDENCE, LABELS,
                                                   MIN_CONFIDENCE, direction, in_path, normalized_box)
        tracker = self.awareness.setdefault(sid, AwarenessTracker())
        if self.detector is None:
            return {"status": "unavailable", "reason": "no_detector", "obstacles": [], "alerts": [], "candidates": []}, None
        if not (quality and quality["usable"]):
            return tracker.unusable(captured_at, quality and quality["issue"]), None
        started = time.perf_counter()
        detections = self.awareness_detections(bgr)
        detector_ms = round((time.perf_counter() - started) * 1000, 1)
        height, width = bgr.shape[:2]
        result = tracker.update(detections, width, height, captured_at,
                                language=row["language"], forward=facing == "forward")
        result["detector_ms"] = detector_ms
        recent = self.alerts.setdefault(sid, {})
        for alert in result["alerts"]:
            recent[alert["id"]] = {"text": alert["text"], "language": alert["language"], "at": captured_at}
        for stale in sorted(recent)[:-16]:
            recent.pop(stale)  # bounded; ids only ever reference recent server text
        objects = []
        for detection in detections:
            # Questions see only detections that pass the same per-class floors as alerts.
            floor = MIN_CONFIDENCE.get(detection.label, DEFAULT_CONFIDENCE) if detection.label in LABELS else 0.5
            if float(detection.confidence) < floor:
                continue
            box = normalized_box(detection.box, width, height)
            objects.append({"label": detection.label, "confidence": round(float(detection.confidence), 2),
                            "position": direction(box), "lower_centre": in_path(box),
                            "box": [round(v, 3) for v in box],
                            "obstacle_class": detection.label in LABELS})
        return result, objects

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
            try:
                text, evidence = future.result()
            except Exception as exc:  # type only: messages may contain private details
                logger.error("Background OCR failed: %s", type(exc).__name__)
                continue
            if sid not in self.pipelines:
                continue  # session stopped or deleted meanwhile
            with self.db.connection.transaction():
                updated = self.db.connection.execute(
                    "UPDATE frames SET ocr_text=%s WHERE id=%s AND stream=%s", (text, frame_id, sid)).rowcount
                if updated:  # the frame may have been pruned from rolling memory meanwhile
                    self.db.save_evidence(frame_id, evidence)
        self.ocr_pending = keep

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

    def select(self, sid, token, mode, frame_id):
        """Return (frame, stored frame id or None, capture time, provenance)."""
        self.authorize(sid, token)
        now = self.clock()
        if mode == "current":
            # The newest real camera pixels that passed decoding, sequence/time and
            # quality checks. Never an older or rejected frame, never a fabrication.
            item = self.current.get(sid)
            if item is None or now - item["captured_at"] > CURRENT_MAX_AGE:
                latest = self.latest.get(sid)
                if latest and now - latest["received_epoch"] <= CURRENT_MAX_AGE and latest.get("issue"):
                    problem = {"dark": "too dark", "blur": "too blurry",
                               "motion_blur": "blurred by motion"}.get(latest["issue"], "unusable")
                    raise HTTPException(404, f"The current camera view is {problem}. Hold the camera steady "
                                             "on the scene with enough light, then ask again.")
                raise HTTPException(404, "No usable camera frame from the last five seconds. "
                                         "Check that the camera is running, then ask again.")
            provenance = {"source": "live", "sequence": item["sequence"],
                          "age_seconds": round(max(0.0, now - item["captured_at"]), 3), "perception": None,
                          # Same-frame live detections (may be wrong); None without a detector.
                          "live_objects": item.get("objects"), "facing": item.get("facing", "unknown")}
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
        try:return self.select(sid,token,'current',None)
        except HTTPException as error:
            if error.status_code!=404:raise
        rows=self.frames(sid,token,limit=1)
        if not rows:raise HTTPException(404,'No camera or visual memory evidence is available.')
        return self.select(sid,token,'historical',rows[0]['id'])

    def recall(self,sid,token,question):
        from backend.integration.memory import choose
        rows=self.frames(sid,token,start=self.clock()-900,end=self.clock()+2,limit=100)
        row=choose(rows,question,self.clock())
        if row is None:raise HTTPException(404,'No matching historical evidence in this session. Browse visual memory or ask about a specific saved frame.')
        result=self.select(sid,token,'historical',row['id'])
        result[3]['retrieval_method']='scoped time/text/object lookup'
        return result

    def save_question(self, sid, token, response, mode, frame_id):
        self.authorize(sid, token)  # Recheck expiry/revocation after model await.
        with self.db.connection.transaction():
            question_id = self.db.connection.execute(
                "INSERT INTO wol_questions (session_id,received_at,frame_id,evidence_mode,response) "
                "VALUES (%s,%s,%s,%s,%s::jsonb) RETURNING id",
                (sid, self.clock(), frame_id, mode, json.dumps(response, ensure_ascii=False))).fetchone()["id"]
            self.db.connection.execute(
                "DELETE FROM wol_questions WHERE session_id=%s AND id NOT IN "
                "(SELECT id FROM wol_questions WHERE session_id=%s ORDER BY id DESC LIMIT 100)", (sid, sid))
        return question_id

    def speech(self, sid, token, question_id, alert_id=None, phrase=None):
        row_session = self.authorize(sid, token)
        from backend.integration.speech import LocalSpeech
        if self.synthesizer is None:self.synthesizer=LocalSpeech()
        if phrase is not None:
            from backend.integration.awareness import NOTICES
            if phrase not in NOTICES:raise HTTPException(422,'Unknown phrase.')
            language=row_session['language'] if row_session['language'] in NOTICES[phrase] else 'en'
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
            self.awareness.clear()
            self.alerts.clear()
            self.ocr_pending = []
            self.ocr_executor.shutdown(wait=False, cancel_futures=True)
            self.pipelines.clear()
            self.synthesizer=None
            self.db.close()


class IntegrationService:
    def __init__(self, settings, worker_factory=SessionWorker):
        self.settings, self.worker_factory = settings, worker_factory
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="wol-session")
        self.busy = False
        self.active = None
        self.worker = None
        self.control_waiters = 0
        self.question_busy = False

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
