"""Security/worker contracts plus opt-in real PostgreSQL integration.

Inference fixtures below are explicit mocks; they establish no model accuracy.
"""

import asyncio
from io import BytesIO
from datetime import datetime
import os
from pathlib import Path
import threading
import time
import unittest
from unittest.mock import AsyncMock, patch
from unittest.mock import MagicMock
import json
import subprocess
import sys

from fastapi import HTTPException
from fastapi.testclient import TestClient
import numpy as np
from PIL import Image

from backend.integration.service import IntegrationService, IntegrationSettings, SessionWorker
from backend.integration.storage import SessionDatabase
from backend.main import app
from backend.mira.testing import test_databases
from backend.mira.detectors import Detection
from backend.schemas import TranscriptionResponse
from ocr import OCRLine
from backend.integration.ocr_bridge import ProcessOCRExtractor


class OCRBridgeTests(unittest.TestCase):
    def test_reuses_process_and_sends_exact_bgr_pixels(self):
        process = MagicMock()
        process.stdout.readline.side_effect = [b'{"status":"ok"}\n',
            json.dumps({"status":"ok","lines":[{"text":"Room","confidence":.8,"coordinates":[[1,2],[3,2],[3,4],[1,4]]}]}).encode()+b'\n']
        process.poll.return_value = None
        bgr = np.array([[[1,2,3],[4,5,6]]],dtype=np.uint8)
        with patch("backend.integration.ocr_bridge.subprocess.Popen",return_value=process) as spawn:
            extractor = ProcessOCRExtractor(sys.executable,"en")
            extractor.initialize()
            lines = extractor.extract_text(bgr)
            self.assertEqual(lines[0].text,"Room")
            spawn.assert_called_once()
            self.assertIn(bgr.tobytes(),[call.args[0] for call in process.stdin.write.call_args_list])
            self.assertNotIn("PYTHONPATH",spawn.call_args.kwargs["env"])
            extractor.close()
            process.kill.assert_called_once()

    def test_child_rejects_bad_dimensions_without_loading_models_or_echoing_media(self):
        reply = subprocess.run([sys.executable,"-u","-m","backend.integration.ocr_process","en"],
                              input=b'{"command":"extract","shape":[0,1,3],"private":"do not echo"}\n',
                              capture_output=True,timeout=15)
        self.assertEqual(reply.returncode,0)
        self.assertEqual(json.loads(reply.stdout),{"status":"error"})
        self.assertNotIn(b"do not echo",reply.stderr)


class AdmissionTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancellation_keeps_admission_closed_until_native_job_finishes(self):
        entered, release = threading.Event(), threading.Event()
        class Worker:
            def block(self):
                entered.set()
                release.wait(5)
            def close(self):
                pass
        service = IntegrationService(IntegrationSettings("x"*32))
        service.worker = Worker()
        task = asyncio.create_task(service.call("block"))
        await asyncio.to_thread(entered.wait, 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        with self.assertRaises(HTTPException) as caught:
            await service.call("block")
        self.assertEqual(caught.exception.status_code, 429)
        release.set()
        await service.close()

    async def test_a_frame_waits_briefly_for_a_short_operation_but_never_queues(self):
        # 2026-11-23: frames arriving during a short control operation were rejected at once ("dropped" on the phone).
        release = threading.Event()
        class Worker:
            def short(self):
                release.wait(5)
            def ingest(self, *args):
                return {"processed": args}
            def close(self):
                pass
        service = IntegrationService(IntegrationSettings("x"*32))
        service.worker = Worker()
        try:
            busy = asyncio.create_task(service.call("short"))
            await asyncio.sleep(0.05)
            first = asyncio.create_task(service.frame("s", "t"))
            await asyncio.sleep(0.05)
            with self.assertRaises(HTTPException) as caught:      # a second frame never queues behind the first
                await service.frame("s", "t2")
            self.assertEqual(caught.exception.status_code, 429)
            release.set()
            self.assertEqual(await first, {"processed": ("s", "t")})
            await busy
            release.clear()
            busy = asyncio.create_task(service.call("short"))     # a long operation: the frame is dropped after the wait
            await asyncio.sleep(0.05)
            with self.assertRaises(HTTPException) as caught:
                await service.frame("s", "t3")
            self.assertEqual(caught.exception.status_code, 429)
            release.set()
            await busy
        finally:
            release.set()
            await service.close()

    async def test_failure_is_sanitized_and_worker_recovers(self):
        class Worker:
            def fail(self):
                raise RuntimeError("PRIVATE CREDENTIAL transcript")
            def ok(self):
                return "ok"
            def close(self):
                pass
        service = IntegrationService(IntegrationSettings("x"*32))
        service.worker = Worker()
        try:
            with self.assertRaises(HTTPException) as caught:
                await service.call("fail")
            self.assertNotIn("PRIVATE", caught.exception.detail)
            self.assertEqual(await service.call("ok"), "ok")
        finally:
            await service.close()


class ConfigurationTests(unittest.TestCase):
    def test_opt_in_requires_key_and_supported_detector(self):
        with patch.dict(os.environ, {"WOL_API_KEY":"", "WOL_DETECTOR":"none"}):
            with self.assertRaises(ValueError): IntegrationSettings.from_env()
        with patch.dict(os.environ, {"WOL_API_KEY":"x"*32, "WOL_DETECTOR":"cloud"}):
            with self.assertRaises(ValueError): IntegrationSettings.from_env()
        with patch.dict(os.environ, {"WOL_API_KEY":"x"*32, "WOL_DETECTOR":"none", "WOL_OCR_ENABLED":"typo"}):
            with self.assertRaises(ValueError): IntegrationSettings.from_env()

    def test_disabled_integration_does_not_open_database_or_models(self):
        with patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED":"0"}):
            with patch("backend.integration.storage.SessionDatabase.__init__", side_effect=AssertionError):
                with TestClient(app) as client:
                    self.assertEqual(client.get("/health").status_code, 200)
                    self.assertEqual(client.get("/sessions/example",headers={"Authorization":"Bearer x"}).status_code, 503)


class FixtureDetector:
    name = "unit-fixture-detector"
    def predict(self, bgr):
        return [Detection("chair", .8, [1., 2., 20., 30.])]


class FixturePrivacy:
    """Masks a known 'face' region so stored/served bytes can be checked (no model weights)."""
    pose = None
    def redact(self, bgr, persons=(), objects=(), **_):   # production also passes same-frame objects (object veto)
        from backend.integration.privacy import MASK_COLOUR, Redaction
        output = bgr.copy(); output[20:60, 30:90] = MASK_COLOUR
        return Redaction(output, [(30, 20, 90, 60, "face")], faces=1)


class FixtureOCR:
    def __init__(self, language): self.language = language
    def initialize(self): pass
    def extract_text(self, image):
        return [OCRLine("Room 204", .9, ((1.,2.),(20.,2.),(20.,10.),(1.,10.)))]


@unittest.skipUnless(os.environ.get("MIRA_TEST_DSN"), "Dedicated PostgreSQL test DSN required")
class PostgreSQLIntegrationTests(unittest.TestCase):
    def setUp(self):
        storage = self.enterContext(test_databases())
        class IsolatedDatabase(SessionDatabase):
            def __init__(self):
                self.connection = storage().connection
                self.connection.execute(Path("backend/integration/schema.sql").read_text())
        self.clock = time.time()
        self.worker_factory = lambda settings: SessionWorker(settings, database_factory=IsolatedDatabase,
                detector_factory=FixtureDetector, extractor_factory=FixtureOCR, clock=lambda:self.clock,
                privacy_factory=FixturePrivacy)
        original = IntegrationService
        self.enterContext(patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED":"1", "WOL_API_KEY":"k"*32,
                                                 "WOL_DETECTOR":"yolo26n", "WOL_OCR_ENABLED":"1"}))
        self.enterContext(patch("backend.integration.service.IntegrationService",
                               side_effect=lambda settings:original(settings, self.worker_factory)))
        self.client = self.enterContext(TestClient(app, base_url="https://testserver"))
        data = BytesIO()
        Image.fromarray(np.random.default_rng(2).integers(0,256,(160,240,3),dtype=np.uint8)).save(data,"JPEG")
        self.jpeg = data.getvalue()
        self.session = self.create()
        self.sid = self.session["id"]
        self.auth = {"Authorization":"Bearer "+self.session["token"]}
        self.prefix = "/sessions/"+self.sid

    def create(self):
        response = self.client.post("/sessions", headers={"Authorization":"Bearer "+"k"*32},
                                    json={"consent":True,"language":"en"})
        self.assertEqual(response.status_code,201,response.text)
        return response.json()

    def saved(self, sequence=1):
        """Ingest one frame, let background OCR finish, return the frame id it was saved under.

        Frames are no longer written on arrival: a new scene is saved once OCR read text on it
        (the fixture OCR always reads "Room 204") or as a periodic keyframe.
        """
        reply = self.ingest(sequence)
        self.assertEqual(reply.status_code, 200, reply.text)
        for _, _, future in self.client.app.state.integration.worker.ocr_pending:
            future.result(timeout=10)
        rows = self.client.get(self.prefix+"/frames",headers=self.auth).json()
        self.assertTrue(rows, "the candidate with readable text must have been saved")
        return reply, rows[0]["id"]

    def ingest(self, sequence=1):
        return self.client.post(self.prefix+"/frames", headers=self.auth,
               files={"image":("frame.jpg",self.jpeg,"image/jpeg")},
               data={"sequence":sequence,"sampled_at":self.clock})

    def test_actual_pipeline_persistence_ocr_coordinates_and_scoped_search(self):
        reply, fid = self.saved()
        self.assertEqual(reply.json()["reason"],"candidate_reading_text")  # not written on arrival
        rows = self.client.get(self.prefix+"/frames?text=room&objects=chair",headers=self.auth).json()
        self.assertEqual([r["id"] for r in rows],[fid])
        self.assertEqual(rows[0]["ocr_evidence"]["lines"][0]["coordinates"][0],[1.,2.])
        self.assertEqual(rows[0]["ocr_evidence"]["metadata"]["image_size"],{"width":240,"height":160})
        preview = self.client.get(self.prefix+f"/frames/{fid}/image",headers=self.auth)
        self.assertEqual(preview.status_code,200)
        self.assertEqual(preview.headers["cache-control"],"no-store")
        with Image.open(BytesIO(preview.content)) as image:
            self.assertEqual(image.size,(240,160))
            # The bytes actually saved in PostgreSQL and served are the redacted copy.
            masked = np.asarray(image.convert("RGB"))[25:55, 35:85].astype(int)
            self.assertLess(np.abs(masked - 110).mean(), 6)
        stored = self.client.get(self.prefix+"/live",headers=self.auth)
        with Image.open(BytesIO(stored.content)) as image:
            self.assertLess(np.abs(np.asarray(image.convert("RGB"))[25:55, 35:85].astype(int) - 110).mean(), 6)
        self.assertEqual(reply.json()["privacy"]["status"],"redacted")

    def test_ownership_and_tls_consent_limits_and_duplicate_sequences(self):
        self.assertEqual(self.client.get("http://testserver"+self.prefix,headers=self.auth).status_code,400)
        self.assertEqual(self.client.post("/sessions",headers={"Authorization":"Bearer "+"k"*32},json={"consent":False}).status_code,422)
        self.assertEqual(self.ingest().status_code,200)
        self.assertEqual(self.ingest().status_code,409)
        other = self.create()
        wrong = {"Authorization":"Bearer "+other["token"]}
        for suffix in ("", "/frames", "/live", "/questions", "/frames/1/image"):
            self.assertEqual(self.client.get(self.prefix+suffix,headers=wrong).status_code,401)
        self.assertEqual(self.client.post("/ask",files={"image":("x",self.jpeg,"image/jpeg")},data={"question":"What?"}).status_code,401)
        self.assertEqual(self.client.post(self.prefix+"/frames",headers={**self.auth,"Content-Length":str(22*1024*1024)}).status_code,413)

    def test_current_and_historical_provider_use_existing_speech_vision_workflow(self):
        _, fid = self.saved()
        transcript = TranscriptionResponse(text="What did the sign say?",language="en",transcription_seconds=.1)
        with patch("backend.speech.transcriber.SpeechTranscriber.transcribe",return_value=transcript):
            with patch("backend.ai.ollama_client.VisualAssistant.answer",new_callable=AsyncMock,return_value="Fixture answer") as answer:
                result = self.client.post(self.prefix+"/assistant/ask",headers=self.auth,
                         files={"audio":("a.wav",b"mock speech","audio/wav")},data={"mode":"historical","frame_id":fid})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(result.json()["evidence_mode"],"historical")
                self.assertIn("historical",answer.call_args.args[1])
                history = self.client.get(self.prefix+"/questions",headers=self.auth).json()[0]
                self.assertEqual(history["frame_id"],fid)
                self.assertEqual(history["response"]["sampled_at"],result.json()["sampled_at"])
                current = self.client.post(self.prefix+"/assistant/ask",headers=self.auth,files={"audio":("a.wav",b"mock speech","audio/wav")})
                self.assertEqual(current.status_code,200,current.text)
                self.clock += 6
                stale = self.client.post(self.prefix+"/assistant/ask",headers=self.auth,files={"audio":("a.wav",b"mock speech","audio/wav")})
                self.assertEqual(stale.status_code,404,stale.text)

    def test_rejection_is_acknowledged_and_cleanup_revokes_all_access(self):
        self.assertEqual(self.ingest().status_code,200)
        self.clock += 1
        rejected = self.ingest(2)
        self.assertEqual(rejected.status_code,200)
        self.assertFalse(rejected.json()["stored"])
        self.assertEqual(rejected.json()["reason"],"duplicate")
        self.assertEqual(self.client.get(self.prefix+"/live",headers=self.auth).headers["x-wol-sequence"],"2")
        self.assertEqual(self.client.delete(self.prefix,headers=self.auth).status_code,204)
        self.assertEqual(self.client.get(self.prefix+"/frames",headers=self.auth).status_code,401)
        worker = self.client.app.state.integration.worker
        self.assertEqual(worker.db.connection.execute("SELECT count(*) AS n FROM frames").fetchone()["n"],0)
        self.assertEqual(worker.db.connection.execute("SELECT count(*) AS n FROM wol_ocr").fetchone()["n"],0)

    def test_failed_evidence_storage_rolls_back_and_retry_has_no_stale_selector_state(self):
        worker = self.client.app.state.integration.worker
        # Pipeline.add has already inserted frame/objects and advanced its selector;
        # a later OCR-evidence write must roll back SQL and discard that selector.
        # Saving now happens after OCR, off the live path: a failing write is rolled back and
        # logged by type only; live frames, warnings and later saves continue.
        with patch.object(worker.db, 'add', side_effect=RuntimeError('PRIVATE recording details')):
            failed = self.ingest()
            for _, _, future in worker.ocr_pending:
                future.result(timeout=10)
            self.assertEqual(self.client.get(self.prefix+'/frames',headers=self.auth).json(),[])
        self.assertEqual(failed.status_code,200)
        self.assertNotIn('PRIVATE',failed.text)
        self.assertEqual(self.client.get(self.prefix+'/live',headers=self.auth).status_code,200)
        self.clock += 2
        retried = self.ingest(2)  # same pixels: a duplicate for memory, but live processing continues
        self.assertEqual(retried.status_code,200,retried.text)
        self.assertEqual(retried.json()["awareness"]["status"],"active")

    def test_failed_background_ocr_storage_rolls_back_without_blocking_ingestion(self):
        worker = self.client.app.state.integration.worker
        self.ingest()
        for _, _, future in worker.ocr_pending:
            future.result(timeout=10)
        # The candidate is saved together with its OCR evidence. A failing evidence write rolls
        # back the whole save (no frame without its evidence) and must not block later frames.
        with patch.object(worker.db, 'save_evidence', side_effect=RuntimeError('PRIVATE recording details')):
            rows = self.client.get(self.prefix+'/frames',headers=self.auth)
        self.assertEqual(rows.status_code,200)
        self.assertEqual(rows.json(),[])
        self.assertEqual(worker.ocr_pending,[])
        self.clock += 2
        self.assertEqual(self.ingest(2).status_code,200)

    def test_a_phone_clock_45_s_ahead_streams_and_stale_frames_are_still_refused(self):
        post = lambda sequence, at: self.client.post(self.prefix+'/frames', headers=self.auth,
            files={'image':('frame.jpg',self.jpeg,'image/jpeg')}, data={'sequence':sequence,'sampled_at':at})
        first = post(1, self.clock + 45)
        self.assertEqual(first.status_code, 200, first.text)               # was 422 on every frame
        self.assertEqual(first.json()['clock_offset_s'], -45.5)
        self.clock += 0.5
        second = post(2, self.clock + 45)
        self.assertEqual(second.status_code, 200, second.text)
        self.assertAlmostEqual(datetime.fromisoformat(second.json()['sampled_at']).timestamp(), self.clock + 45, places=3)   # phone's own time (ISO keeps microseconds)
        self.clock += 30
        self.assertEqual(post(3, self.clock + 45 - 20).status_code, 422)  # 20 s old on the phone's clock: still refused

    def test_invalid_timestamp_encoding_and_chunked_body_are_bounded(self):
        response = self.client.post(self.prefix+'/frames',headers=self.auth,
            files={'image':('x.jpg',self.jpeg,'image/jpeg')},data={'sequence':1,'sampled_at':'nan'})
        self.assertEqual(response.status_code,422)
        png = BytesIO(); Image.new('RGB',(16,16)).save(png,'PNG')
        response = self.client.post(self.prefix+'/frames',headers=self.auth,
            files={'image':('x.jpg',png.getvalue(),'image/jpeg')},data={'sequence':1,'sampled_at':self.clock})
        self.assertEqual(response.status_code,415)
        chunks = (b'x'*1024*1024 for _ in range(22))
        response = self.client.post(self.prefix+'/frames',headers=self.auth,content=chunks)
        self.assertEqual(response.status_code,413)

    def test_expiry_abstains_and_sweep_deletes_only_integration_owned_data(self):
        self.saved()
        worker = self.client.app.state.integration.worker
        # A standalone teammate observation must survive session cleanup.
        worker.db.connection.execute("UPDATE frames SET stream='standalone' WHERE stream=%s",(self.sid,))
        self.clock += 901
        self.assertEqual(self.client.get(self.prefix,headers=self.auth).status_code,401)
        self.client.portal.call(self.client.app.state.integration.call,"sweep")
        self.assertEqual(worker.db.connection.execute("SELECT count(*) AS n FROM frames WHERE stream='standalone'").fetchone()["n"],1)
