"""Image embeddings for visual memory (backend/integration/image_embeddings.py): preprocessing, the bounded
background indexer, appearance ranking in memory.choose, and the PostgreSQL integration (opt-in DSN).
No model weights are needed: encoders are fakes with the real interfaces."""
from io import BytesIO
import json
import os
from pathlib import Path
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

import numpy as np

from backend.integration import image_embeddings as ie
from backend.integration.memory import (LABEL_BONUS, VISUAL_ACCEPT, choose, query_labels, visual_query,
                                        visual_scores)


class FakeImageEncoder:
    """Deterministic 512-d vectors from the mean colour of the views (red views point one way, blue another)."""
    def __init__(self, delay=0.0):
        self.session, self.delay, self.calls = None, delay, 0

    def encode(self, views):
        self.calls += 1
        time.sleep(self.delay)
        vector = np.zeros(ie.DIMENSIONS, np.float32)
        vector[:3] = views.reshape(-1, 3).mean(axis=0)
        vector[3] = 1.0
        return ie.normalized(vector)

    def release_if_idle(self, idle=0):
        return False


def wait(indexer, timeout=5.0):
    deadline, finished = time.time() + timeout, []
    while time.time() < deadline:
        finished += indexer.pump()
        if indexer.idle():
            return finished
        time.sleep(0.01)
    raise AssertionError("indexer did not finish")


class PreprocessingTests(unittest.TestCase):
    def test_views_cover_the_whole_frame(self):
        self.assertEqual(ie.views(np.zeros((720, 1280, 3), np.uint8)).shape, (2, 224, 224, 3))   # landscape: 2 squares
        self.assertEqual(ie.views(np.zeros((1280, 720, 3), np.uint8)).shape, (2, 224, 224, 3))   # portrait
        self.assertEqual(ie.views(np.zeros((500, 520, 3), np.uint8)).shape, (1, 224, 224, 3))    # near square
        # Left and right ends of a landscape frame are both represented (an object at the side is not cropped away).
        frame = np.zeros((360, 640, 3), np.uint8)
        frame[:, :50] = (0, 0, 255)       # red strip at the far left (BGR)
        frame[:, -50:] = (255, 0, 0)      # blue strip at the far right
        left, right = ie.views(frame)
        self.assertGreater(left[:, :10, 0].mean(), 200)    # RGB: red channel high on the left view's left edge
        self.assertGreater(right[:, -10:, 2].mean(), 200)  # blue on the right view's right edge

    def test_tensor_normalisation_and_frame_vector(self):
        views = np.full((2, 224, 224, 3), 255, np.uint8)
        x = ie.tensor(views)
        self.assertEqual(x.shape, (2, 3, 224, 224))
        np.testing.assert_allclose(x[0, :, 0, 0], (1 - ie.MEAN) / ie.STD, rtol=1e-5)
        vector = ie.frame_vector(np.array([[3, 4] + [0] * 510, [3, 4] + [0] * 510], np.float32))
        self.assertAlmostEqual(float(np.linalg.norm(vector)), 1.0, places=5)

    def test_safetensors_reader(self):
        weight = np.arange(6, dtype=np.float32).reshape(2, 3)
        header = json.dumps({"linear.weight": {"dtype": "F32", "shape": [2, 3], "data_offsets": [0, 24]}}).encode()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dense.safetensors"
            path.write_bytes(struct.pack("<Q", len(header)) + header + weight.tobytes())
            np.testing.assert_array_equal(ie.read_safetensors(path)["linear.weight"], weight)

    def test_feature_flag(self):
        with patch.dict(os.environ, {"WOL_IMAGE_EMBEDDINGS": "0"}):
            self.assertFalse(ie.enabled())
            self.assertFalse(ie.available())
        with patch.dict(os.environ, {"WOL_IMAGE_EMBEDDINGS": "1"}), patch.object(ie, "IMAGE_MODEL", Path("missing.onnx")):
            self.assertFalse(ie.available())   # an unprovisioned model is simply "not available", never an error


class IndexerTests(unittest.TestCase):
    def setUp(self):
        self.reason = None
        self.encoder = FakeImageEncoder()
        self.indexer = ie.Indexer(lambda: self.reason, encoder=self.encoder, limit=3)
        self.addCleanup(self.indexer.close)
        self.frame = np.zeros((90, 160, 3), np.uint8)

    def test_one_job_at_a_time_and_results_for_the_worker(self):
        self.encoder.delay = 0.05
        for frame_id in (1, 2):
            self.assertTrue(self.indexer.enqueue("s", frame_id, self.frame))
        self.assertFalse(self.indexer.enqueue("s", 1, self.frame))   # never twice
        self.indexer.pump()
        self.assertIsNotNone(self.indexer.running)
        self.assertEqual(len(self.indexer.queue), 1)                  # the second waits: one job at a time
        finished = wait(self.indexer)
        self.assertEqual([(sid, fid) for sid, fid, _, _ in finished], [("s", 1), ("s", 2)])
        self.assertEqual(finished[0][2].shape, (ie.DIMENSIONS,))
        self.assertEqual(self.indexer.report()["embedded"], 2)

    def test_waits_while_live_work_needs_the_machine(self):
        self.indexer.enqueue("s", 1, self.frame)
        for reason in ("user_speaking", "conversation", "urgent_warning", "camera_behind", "cpu", "memory"):
            self.reason = reason
            self.assertEqual(self.indexer.pump(), [])
            self.assertIsNone(self.indexer.running)
        self.assertEqual(self.encoder.calls, 0)
        self.assertEqual(self.indexer.report()["deferred"]["user_speaking"], 1)
        self.reason = None
        self.assertEqual(len(wait(self.indexer)), 1)

    def test_bounded_queue_and_deleted_frames(self):
        self.reason = "conversation"
        for frame_id in range(1, 6):
            self.indexer.enqueue("s" if frame_id % 2 else "t", frame_id, self.frame)
        self.assertEqual(len(self.indexer.queue), 3)                      # bounded: the oldest are dropped
        self.assertEqual(self.indexer.report()["dropped_full"], 2)
        self.indexer.discard({4})                                          # pruned from rolling memory
        self.indexer.forget("s")                                           # session stopped
        self.assertEqual([item[1] for item in self.indexer.queue], [])
        self.assertEqual(self.indexer.report()["dropped_deleted"], 3)

    def test_a_failing_encoder_never_raises_into_the_live_path(self):
        self.encoder.encode = lambda views: (_ for _ in ()).throw(RuntimeError("model broke"))
        self.indexer.enqueue("s", 1, self.frame)
        self.assertEqual(wait(self.indexer), [])
        self.assertEqual(self.indexer.report()["failed"], 1)

    def test_speech_start_signal(self):
        self.addCleanup(setattr, ie, "_speech_started", -1e9)   # process-wide: never leak into other tests
        ie.speech_started()
        self.assertTrue(ie.user_speaking())
        self.assertFalse(ie.user_speaking(time.monotonic() + ie.SPEAKING_HOLD + 1))


class VisualQueryTests(unittest.TestCase):
    def test_question_words_removed_in_three_languages(self):
        self.assertEqual(visual_query("Did I pass a red chair?"), "red chair")
        self.assertEqual(visual_query("Est-ce que j'ai vu une chaise rouge ?"), "une chaise rouge")
        self.assertEqual(visual_query("هل مررت بكرسي أحمر؟"), "كرسي أحمر")
        self.assertEqual(visual_query("شفت سيارة بيضاء من قبل؟"), "سيارة بيضاء")

    def test_generic_and_time_only_questions_are_not_appearance_queries(self):
        for question in ("What did I see 2 minutes ago?", "Was there anything on my left?", "شو شفت من قبل؟", "Qu'est-ce que j'ai vu avant ?"):
            self.assertEqual(visual_query(question), "", question)

    def test_coco_labels_in_three_languages(self):
        self.assertEqual(query_labels("red chair"), ["chair"])
        self.assertEqual(query_labels("une voiture blanche"), ["car"])
        self.assertEqual(query_labels("لابتوب وكوب على مكتب"), ["dining table", "cup", "laptop"])
        self.assertEqual(query_labels("fire extinguisher"), [])

    def test_label_bonus(self):
        scores = visual_scores([0.25, 0.26], [["chair"], ["car"]], ["chair"])
        self.assertAlmostEqual(float(scores[0]), 0.25 + LABEL_BONUS, places=5)
        self.assertAlmostEqual(float(scores[1]), 0.26, places=5)


class ChooseWithAppearanceTests(unittest.TestCase):
    now = 10_000.0

    def rows(self):
        return [{"id": 1, "captured_at": self.now - 300, "objects": [{"label": "chair"}], "ocr_text": ""},
                {"id": 2, "captured_at": self.now - 60, "objects": [{"label": "chair"}], "ocr_text": ""},
                {"id": 3, "captured_at": self.now - 10, "objects": [], "ocr_text": ""}]

    def visual(self, scores, query="red chair"):
        return {"query": query, "scores": scores, "accept": 0.24}

    def test_best_looking_view_wins_over_the_newest(self):
        chosen = choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({1: 0.29, 2: 0.24, 3: 0.27}))
        self.assertEqual(chosen["id"], 1)

    def test_yolo_label_breaks_a_near_tie(self):
        chosen = choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({1: 0.25, 2: 0.25, 3: 0.26}))
        self.assertIn(chosen["id"], (1, 2))   # a stored "chair" detection beats an unlabelled view 0.01 higher

    def test_nothing_looks_like_it_means_no_answer(self):
        self.assertIsNone(choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({1: 0.18, 2: 0.17, 3: 0.19})))

    def test_views_not_embedded_yet_count_only_with_a_matching_label(self):
        chosen = choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({3: 0.19}))
        self.assertEqual(chosen["id"], 2)    # not embedded yet, but YOLO stored a chair there
        # no label evidence for a horse: never the newest view by default
        self.assertIsNone(choose(self.rows(), "Did I see a horse?", self.now, visual=self.visual({3: 0.19}, "horse")))

    def test_only_a_confident_match_is_marked_as_appearance_evidence(self):
        chosen = choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({1: 0.29, 2: 0.24, 3: 0.27}))
        self.assertTrue(chosen.get("_via_visual"))
        fallback = choose(self.rows(), "Did I pass a red chair?", self.now, visual=self.visual({3: 0.19}))
        self.assertFalse(fallback.get("_via_visual", False))

    def test_absence_claims_about_one_saved_view_are_replaced(self):
        from backend.integration.intent import guard
        from backend.integration.memory import not_seen
        for language, text in (("en", "No, you did not see a horse."), ("fr", "Non, vous n'avez pas vu de vélo."),
                               ("ar", "لم أرَ سيارة بيضاء.")):
            self.assertEqual(guard(text, "Did I see it?", language, stored=True), (not_seen(language), True))
        self.assertEqual(guard("Yes, you passed a fire extinguisher.", "Did I pass one?", "en", stored=True)[1], False)
        self.assertEqual(guard("There is no chair here.", "Is there a chair?", "en")[1], False)   # live view: unchanged

    def test_without_visual_evidence_behaviour_is_unchanged(self):
        self.assertEqual(choose(self.rows(), "Was there a chair earlier?", self.now)["id"], 2)


@unittest.skipUnless(os.environ.get("MIRA_TEST_DSN"), "Dedicated PostgreSQL test DSN required")
class PostgreSQLImageEmbeddingTests(unittest.TestCase):
    """Real schema, real SessionWorker storage path; fake detector/privacy/OCR and a fake image encoder."""

    def setUp(self):
        from fastapi.testclient import TestClient
        from PIL import Image
        from backend.integration.service import IntegrationService, SessionDatabase, SessionWorker
        from backend.main import app
        from backend.mira.testing import test_databases
        from tests.test_integration import FixtureDetector, FixtureOCR, FixturePrivacy
        storage = self.enterContext(test_databases())

        class IsolatedDatabase(SessionDatabase):
            def __init__(self):
                self.connection = storage().connection
                self.connection.execute(Path("backend/integration/schema.sql").read_text())
        self.clock = time.time()
        self.enterContext(patch.object(ie, "_speech_started", -1e9))
        self.encoder = FakeImageEncoder()
        self.enterContext(patch.object(ie, "available", return_value=True))
        self.enterContext(patch.object(ie, "shared_image_encoder", return_value=self.encoder))
        worker_factory = lambda settings: SessionWorker(settings, database_factory=IsolatedDatabase,
                detector_factory=FixtureDetector, extractor_factory=FixtureOCR, clock=lambda: self.clock,
                privacy_factory=FixturePrivacy)
        original = IntegrationService
        self.enterContext(patch.dict(os.environ, {"WOL_INTEGRATION_ENABLED": "1", "WOL_API_KEY": "k" * 32,
                                                 "WOL_DETECTOR": "yolo26n", "WOL_OCR_ENABLED": "1"}))
        self.enterContext(patch("backend.integration.service.IntegrationService",
                               side_effect=lambda settings: original(settings, worker_factory)))
        self.client = self.enterContext(TestClient(app, base_url="https://testserver"))
        self.worker = self.client.app.state.integration.worker
        session = self.client.post("/sessions", headers={"Authorization": "Bearer " + "k" * 32},
                                   json={"consent": True, "language": "en"}).json()
        self.sid, self.auth, self.prefix = session["id"], {"Authorization": "Bearer " + session["token"]}, "/sessions/" + session["id"]
        self.jpegs = []
        for colour in ((220, 30, 30), (30, 30, 220)):   # a red scene and a blue scene (RGB)
            data = BytesIO()
            noise = np.random.default_rng(len(self.jpegs)).integers(0, 40, (160, 240, 3), dtype=np.uint8)
            Image.fromarray(np.clip(noise + np.array(colour, np.uint8), 0, 255).astype(np.uint8)).save(data, "JPEG")
            self.jpegs.append(data.getvalue())

    def store(self, sequence, jpeg):
        self.clock += 1
        reply = self.client.post(self.prefix + "/frames", headers=self.auth, files={"image": ("f.jpg", jpeg, "image/jpeg")},
                                 data={"sequence": sequence, "sampled_at": self.clock})
        self.assertEqual(reply.status_code, 200, reply.text)
        for _, _, future in list(self.worker.ocr_pending):
            future.result(timeout=10)
        self.worker.drain_ocr()
        wait_visual(self.worker)

    def test_stored_frames_get_one_vector_of_the_running_model_and_are_searchable(self):
        self.store(1, self.jpegs[0])
        self.store(2, self.jpegs[1])
        rows = self.worker.db.connection.execute(
            "SELECT e.frame_id, e.model, e.revision, e.dimensions, e.normalization, octet_length(e.vector) AS bytes "
            "FROM embeddings e JOIN frames f ON f.id=e.frame_id WHERE f.stream=%s ORDER BY e.frame_id", (self.sid,)).fetchall()
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual((row["model"], row["revision"], row["dimensions"], row["normalization"], row["bytes"]),
                             (ie.MODEL_ID, ie.REVISION, 512, "l2", 512 * 4))
        status = self.client.get(self.prefix + "/memory/visual/status", headers=self.auth).json()
        self.assertEqual(status["coverage"], {"stored_views": 2, "embedded": 2, "waiting": 0})
        red_id = rows[0]["frame_id"]
        similar = self.client.get(self.prefix + f"/frames/{red_id}/similar", headers=self.auth).json()
        self.assertEqual([r["frame_id"] for r in similar["results"]], [rows[1]["frame_id"]])   # never itself
        self.assertNotIn("vector", json.dumps(similar))                                         # no vectors leave the server
        # Mira's original columns are intact; older 4-column inserts still work.
        self.worker.db.connection.execute("INSERT INTO frames (stream,captured_at,image,width,height,blur_score,brightness,"
                                          "enhanced,detector) VALUES ('x',1,'\\x00',1,1,1,1,false,'none') RETURNING id")

    def test_deleted_session_and_pruned_frames_never_get_vectors_back(self):
        self.encoder.delay = 0.3
        self.store_without_waiting(1, self.jpegs[0])
        self.worker.pump_visual()                     # job running for the soon-deleted session
        self.client.delete(self.prefix, headers=self.auth)
        time.sleep(0.4)
        self.worker.pump_visual()
        count = self.worker.db.connection.execute("SELECT count(*) AS n FROM embeddings").fetchone()["n"]
        self.assertEqual(count, 0)

    def store_without_waiting(self, sequence, jpeg):
        self.clock += 1
        self.client.post(self.prefix + "/frames", headers=self.auth, files={"image": ("f.jpg", jpeg, "image/jpeg")},
                         data={"sequence": sequence, "sampled_at": self.clock})
        for _, _, future in list(self.worker.ocr_pending):
            future.result(timeout=10)
        self.worker.drain_ocr()

    def test_frame_deletion_cascades_to_its_vector(self):
        self.store(1, self.jpegs[0])
        frame_id = self.worker.db.connection.execute("SELECT id FROM frames WHERE stream=%s", (self.sid,)).fetchone()["id"]
        self.worker.db.connection.execute("DELETE FROM frames WHERE id=%s", (frame_id,))
        self.assertIsNone(self.worker.db.connection.execute("SELECT 1 FROM embeddings WHERE frame_id=%s", (frame_id,)).fetchone())

    def test_disabled_feature_keeps_everything_else_working(self):
        self.worker.visual = None
        self.store(1, self.jpegs[0])
        self.assertEqual(self.client.get(self.prefix + "/frames", headers=self.auth).status_code, 200)
        self.assertEqual(self.client.get(self.prefix + "/frames/1/similar", headers=self.auth).status_code, 503)
        self.assertFalse(self.client.get(self.prefix + "/memory/visual/status", headers=self.auth).json()["available"])


def wait_visual(worker, timeout=5.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        worker.pump_visual()
        if worker.visual is None or worker.visual.idle():
            worker.pump_visual()
            return
        time.sleep(0.02)
    raise AssertionError("image embeddings did not finish")


if __name__ == "__main__":
    unittest.main()


class OnDemandTextEncoderTests(unittest.TestCase):
    """The multilingual text encoder (+128 MB) is loaded only when an appearance question arrives."""

    def run_load(self, question, loaded=False):
        import asyncio
        from backend.integration import routes

        class Encoder:
            def __init__(self): self.calls = []
            def loaded(self, language=None): return loaded
            def encode(self, text, language=None): self.calls.append(text)
        encoder = Encoder()
        with patch.object(ie, "text_encoder", return_value=encoder), patch.object(ie, "text_available", return_value=True):
            asyncio.run(routes._load_appearance_search(question, "en"))
        return encoder.calls

    def test_loaded_for_an_appearance_question_only(self):
        self.assertEqual(self.run_load("Did I pass a red chair?"), ["warm"])
        self.assertEqual(self.run_load("What was written on the door?"), [])   # sign memory: OCR + E5, not CLIP
        self.assertEqual(self.run_load("What did I see 2 minutes ago?"), [])   # nothing descriptive
        self.assertEqual(self.run_load("Did I pass a red chair?", loaded=True), [])
