# Mira -> Ahmad: PostgreSQL visual-memory handoff

This is a Python-module handoff, not a new HTTP API. The authoritative shared
request/provider contract is [ASSISTANT_API.md](../ASSISTANT_API.md). Mira's storage
is not yet connected to FastAPI. Keep `/ask`, `/transcribe`, `/assistant/ask` and
their multipart/error contracts unchanged.

## Available functionality

| Module | Current behavior |
|---|---|
| `processing.FrameSelector` | Resize to max width 1280, blur/interval/duplicate rejection, sharp-frame heartbeat, CLAHE for accepted dark frames. Thresholds need camera-specific calibration. |
| `detectors.Detector` | `yolo26n` or optional `rfdetr-nano`; CPU default. Returns `Detection(label, confidence, box)` with pixel xyxy coordinates in the processed image. RF-DETR receives RGB internally; callers supply BGR to both. |
| `pipeline.Pipeline` | Prepare -> detect -> optional OCR callback -> atomic storage -> commit selector state. No caption generation. |
| `database.Database` | PostgreSQL JPEG bytes, capture epoch, stream, source offset, dimensions, quality metadata, detections, OCR text and caption. |
| `Database.search` / `image` | Structured filters and metadata; separately fetch decoded BGR pixels. No natural-language query interpretation. |

`Pipeline.ingest` returns `{'stored': True, 'id': ..., 'reason': ...}` or
`{'stored': False, 'reason': ...}`. Rejections include blur, interval and duplicate;
they are not database failures. Detection/OCR/storage exceptions propagate.

Search signature:
`search(start=None, end=None, objects=(), text='', stream=None, limit=20)`.
Time bounds are inclusive epoch seconds; object labels are exact casefolded names
with AND across labels. Text is a literal lowercase substring of **OCR OR caption**.
Ordering is capture time descending, then ID descending; limit is 1..1000.
Rows contain `id`, `stream`, `captured_at`, `source_offset`, `width`, `height`,
`detector`, `ocr_text`, `caption`, and `objects` entries with label/confidence/xyxy.
`image(frame_id)` returns decoded BGR, raises `KeyError` if missing, and may return
`None` for undecodable stored bytes; check before using it.

## Configuration and dependencies

Use Python 3.13 and the existing team environment. Root `requirements.txt` covers
the backend; `requirements/mira/core.txt` adds/document NumPy, OpenCV and psycopg;
`models.txt` adds Ultralytics and RF-DETR. COCO mAP (`coco.txt`) and Word report
generation (`report.txt`) are optional. Do not install optional packages or fetch
weights during an API request. The initial model constructor may otherwise download
missing weights: provision and verify approved local files first. YOLO currently
loads `yolo26n.pt` relative to the process working directory; start at repo root.
RF-DETR uses its library-managed local checkpoint location.

Environment overrides the repository-root `.env`; never log resolved credentials.

| Variable | Current default / requirement |
|---|---|
| `POSTGRES_HOST` | `127.0.0.1` |
| `POSTGRES_PORT` | `5433` (host port mapped to container 5432) |
| `POSTGRES_DB` | `worldoutloud`; `Database(dbname=...)` explicitly overrides it |
| `POSTGRES_USER` | `worldoutloud`; configure the authorized database role |
| `POSTGRES_PASSWORD` | No embedded default; provide via local secret configuration when required |

`Database(path=None, dbname=None)` supports PostgreSQL only; a non-None `path`
raises `ValueError`. Constructor DDL creates tables/indexes if missing, so arrange
schema ownership/DDL privileges before integration; there is no migration runner.
Existing compose.yaml binds to loopback and retains a Docker volume; no Docker
change is needed for laptop-local integration. Database names must be server
configuration, not unchecked request input.

## Minimal synchronous worker example

The following is executable definition code using current interfaces. It receives
already validated encoded image bytes and a genuine timezone-aware capture time.
It defines no route and does not change the existing HTTP contracts. Before calling
it, apply the backend's existing MIME, byte-size and pixel-count validation; this
OpenCV decode alone is not an upload-security boundary.

```python
from datetime import datetime

import cv2
import numpy as np

from backend.mira.database import Database
from backend.mira.detectors import Detector
from backend.mira.pipeline import Pipeline


class StreamWorker:
    def __init__(self, db: Database, detector: Detector, stream: str):
        self.db = db
        self.stream = stream
        self.pipeline = Pipeline(database=db, detector=detector)

    def ingest_image(self, image_bytes: bytes, captured_at: datetime,
                     object_labels=()):
        if captured_at.tzinfo is None or captured_at.utcoffset() is None:
            raise ValueError("Capture timestamp must include a timezone")
        if not isinstance(image_bytes, bytes) or not image_bytes:
            raise ValueError("Expected nonempty, validated encoded image bytes")
        bgr = cv2.imdecode(np.frombuffer(image_bytes, dtype=np.uint8),
                           cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Image cannot be decoded")
        stamp = captured_at.timestamp()
        outcome = self.pipeline.ingest(
            frame=bgr, captured_at=stamp, stream=self.stream
        )
        if not outcome["stored"]:
            return outcome, []
        # Example: object_labels=("toilet",). No labels means all objects.
        # Exact timestamp + frame ID prevents returning older evidence here.
        matches = self.db.search(start=stamp, end=stamp,
                                 objects=object_labels,
                                 stream=self.stream, limit=20)
        observations = []
        for row in matches:
            if row["id"] == outcome["id"]:
                saved_bgr = self.db.image(row["id"])
                if saved_bgr is None:
                    raise RuntimeError("Stored image cannot be decoded")
                observations.append({"metadata": row, "bgr": saved_bgr})
        return outcome, observations

    def close(self):
        self.db.close()


def create_worker(database_name: str, authorized_stream: str):
    # Run initialization on the owning worker, not the event-loop thread.
    db = Database(dbname=database_name)
    try:
        detector = Detector("yolo26n", device="cpu", confidence=0.50)
        # Optional alternative: Detector("rfdetr-nano", device="cpu", confidence=0.50)
        return StreamWorker(db, detector, authorized_stream)
    except Exception:
        db.close()
        raise
```

After approval of storage scope/retention, Ahmad's owning worker calls
`create_worker(configured_database_name, authorized_stream)` once, then
`worker.ingest_image(validated_bytes, actual_capture_datetime, ("toilet",))`
for each authorized frame, and `worker.close()` at shutdown. These argument names
describe values supplied by Ahmad's application, not new accepted HTTP fields.
If source capture time is unavailable, agree an explicit ingestion-time policy;
do not silently label `datetime.now()` as photo capture time. Timestamps must be
monotonic within each selector's stream. Reset the worker/selector on a new session.

OCR is Karim's component: optionally pass `ocr=callback` to `Pipeline`; the
synchronous callback receives the prepared BGR image and must return text, not
bounding-box records or an awaitable. Mira stores its returned text. Caption
generation belongs to the VLM/backend component; Pipeline has no caption callback.
After a successful stored result, an authorized component can call
`db.enrich(frame_id, ocr_text=provided_text, caption=provided_caption)` as needed.
Use only actual supplied/model output, never fabricated fixture strings in normal
requests. Empty fields mean those components were not run or returned no text.

## Lifetimes, concurrency and transactions

- Keep detector models warm in a managed worker; do not instantiate per request.
  Account for one copy per server process. Concurrent use of a detector is not
  guaranteed by this wrapper: serialize it or use independently owned instances.
- Maintain one persistent Pipeline/FrameSelector per authorized camera stream.
  Its last-frame state is mutable. Serialize preparation through successful
  storage; concurrent calls or shared selectors can mix frames and timestamps.
- Use worker-owned database connections, not a shared concurrent transaction.
  Initialize/use/close a StreamWorker on a dedicated serialized executor. Await
  executor work from FastAPI; decode, inference, OCR and psycopg calls all block.
  A bare `async def` around these calls does not make them asynchronous. Generic
  thread-pool offloading alone does not serialize shared selector/model state.
- Autocommit keeps standalone reads out of implicit transactions. `add`, `enrich`
  and `prune` own atomic transactions; an explicit outer
  `with db.connection.transaction():` intentionally owns final commit/rollback.
  Do not use `with db.connection:` for a transaction: it closes the connection.
- Current limits: 5s connect, 10s per SQL statement, 3s lock wait. Search makes
  additional object queries for each returned frame; these limits are not a total
  retrieval deadline. Worker cancellation cannot stop an already blocking driver
  call. Agree deadlines/queue bounds and cleanup with Ahmad; do not promise full
  cancellation based only on `asyncio.wait_for`.
- Propagate failures for backend error mapping. Do not log credentials, request
  media/transcripts or raw private database exception details. Agree retention and
  deletion before observation ingestion. Never infer identity or navigation safety.

## Missing FastAPI adapters and decisions

Ahmad still needs an authorized ingestion boundary and an async implementation of
the existing `FrameProvider.retrieve(FrameRequest) -> VisualFrame | None`, plus
composition through `get_frame_provider`/application lifespan. Follow
[the shared provider contract](../ASSISTANT_API.md#testing-miras-adapter-without-the-mobile-app).

`FrameRequest` currently contains only question, language and supplied_frame: no
user/session identity, authorized retrieval scope or verified capture timestamp.
`stream` in Mira's tables is a filter, **not authentication or ownership**. Agree
those contracts before real cross-request storage/retrieval; do not invent HTTP
fields here. Question-to-filter interpretation, historical-vs-current evidence,
freshness and abstention are also not implemented by Mira's search methods.

The provider must return one real supplied/stored encoded image, not `db.image()`'s
NumPy BGR array. If encoding retrieved pixels, use `cv2.imencode('.jpg', bgr)`, check
success, then `VisualFrame(image=encoded.tobytes(), content_type='image/jpeg')`
from `backend.assistant.frames`. Enforce the existing evidence size limits during
fetch/materialization and return `None` only for no suitable authorized evidence;
raise for service failures. The current `Database.image()` materializes the whole
stored JPEG and decodes it without a size guard: bounded media retrieval still
needs implementation before this adapter is production-ready. Do not silently
fall back on failure or present historical images as current evidence.

Optional `SemanticSearch` is explicitly disabled: its constructor/index/search
raise `NotImplementedError` with guidance to use structured search. Semantic CLI
options fail before database access. No CLIP model is loaded and no semantic
relevance or multilingual quality is claimed.

## Demo and safe verification

From the repository root in VS Code PowerShell, with existing PostgreSQL running,
local weights/photo present, and the separate `worldoutloud_test` database available:

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -B tools/mira/presentation_demo.py
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p 'test_*.py' -v
.\.venv\Scripts\python.exe -B -m pip check
git diff --check
```

See [presentation instructions](../../tools/mira/PRESENTATION_README.md). Demo uses
the bathroom photo, actual YOLO26n and a temporary schema in worldoutloud_test;
OCR/captions remain empty. Outputs are unique ignored directories, not new accuracy
measurements. Schema cleanup runs on normal exit/exceptions; hard termination or
database loss can prevent cleanup.

Default tests skip 11 PostgreSQL checks unless `MIRA_TEST_DSN` is set. For the full
111-test run, set it privately to a DSN explicitly naming `worldoutloud_test`, with
the local host/port/user/password (no credentials are included here), then repeat
the unittest command. The test target must differ from environment/.env
POSTGRES_DB. Tests create/drop only UUID test schemas, never truncate observations.
Do not run ad-hoc observation ingestion as a connectivity test. See
[safe test setup](README.md#safe-automated-testing) and
[retrieval evaluation](RETRIEVAL_EVALUATION.md).

## Integration checklist

- [ ] Confirm local dependencies/weights, database configuration and DDL permissions.
- [ ] Run isolated demo/tests; preserve existing observations and private artifacts.
- [ ] Agree authorized user/session/stream scope, capture time and retention policy.
- [ ] Add a validated ingestion boundary; keep existing multipart routes compatible.
- [ ] Implement worker-owned model/connection lifetimes and per-stream serialization.
- [ ] Coordinate Karim's OCR callback/output and Ahmad's optional caption enrichment.
- [ ] Implement bounded retrieval, filter interpretation, freshness and no-result rules.
- [ ] Implement/test async FrameProvider, sanitized errors and timeout/cancellation.
- [ ] Wire through Ahmad's composition only after contract agreement; test current,
      historical, missing, unauthorized, failed and concurrent cases before real use.

Handoff-example verification: imports/signatures and Python syntax can be checked
without model initialization, database access or changes to shared backend code.
