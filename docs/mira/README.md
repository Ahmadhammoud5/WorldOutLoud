# Mira: Computer Vision and PostgreSQL multimedia storage

Mira owns frame selection/enhancement, detector evaluation, multimedia storage and
structured retrieval. This package is not wired into Ahmad's FastAPI backend.
The shared integration contract remains [ASSISTANT_API.md](../ASSISTANT_API.md).

## Environment and dependencies

Use the team's existing Python 3.13 environment and root requirements.txt.
Do not install packages or download model weights merely to run synthetic tests.
Additive dependency groups are:

| File | Purpose |
|---|---|
| requirements/mira/core.txt | NumPy, OpenCV, PostgreSQL psycopg binary runtime |
| requirements/mira/models.txt | Core plus Ultralytics YOLO26n and RF-DETR Nano |
| requirements/mira/coco.txt | Optional model group plus pycocotools/psutil for COCO mAP benchmark |
| requirements/mira/report.txt | Optional python-docx report generation |
| requirements/mira/semantic.txt | Core only; semantic feature disabled, no OpenCLIP provisioning |

YOLO/RF-DETR bring PyTorch dependencies; choose compatible CPU/GPU builds separately.
The fixed-IoU detector evaluator needs no pycocotools. No new package installation
was performed during cleanup. At audit time pycocotools and python-docx were absent;
those optional commands require separately approved provisioning. Semantic search
is disabled regardless of whether OpenCLIP is installed. Do not install older
Pillow constraints over the root environment's Pillow pin.

## PostgreSQL setup and CLI

compose.yaml already defines PostgreSQL 17 on loopback port 5433 with a persistent
Docker volume. This cleanup does not change Docker or existing database contents.
Copy the placeholder .env.example locally only when setting up a new environment;
never overwrite an existing .env or commit credentials. Database reads POSTGRES_HOST,
POSTGRES_PORT, POSTGRES_DB, POSTGRES_USER, POSTGRES_PASSWORD from environment, then
local .env. Do not print resolved credentials. Host/port default to 127.0.0.1:5433.

`Database()` uses PostgreSQL configuration; `Database(dbname='name')` overrides the
name. The retained `path` parameter rejects SQLite paths. CLI --db/--dbname now
means a PostgreSQL database name; omitting it uses current configuration.

```powershell
.\.venv\Scripts\python.exe -m backend.mira --help
# These operate on the configured database: use only authorized observations.
.\.venv\Scripts\python.exe -m backend.mira --db YOUR_DATABASE search --object chair
.\.venv\Scripts\python.exe -m backend.mira search --text "Room 204"
.\.venv\Scripts\python.exe -m backend.mira enrich 1 --caption "Door beside corridor"
.\.venv\Scripts\python.exe -m backend.mira export 1 data/retrieved.jpg
```

Ingest, export, enrich, prune, COCO benchmark and structured evaluate-retrieval
subcommands remain available. Ingest uses a real detector only when requested;
its default is none. Prune is an explicit destructive retention operation, never
part of routine verification. Agree retention before using it. Semantic commands
and --semantic fail clearly before database access. No fallback is performed.

## Transactions, captions and integration boundaries

Frames store JPEG bytes, timestamps, stream, dimensions, quality metadata,
objects, OCR and caption. Database.add accepts caption; Database.enrich updates
OCR/caption. Pipeline has an OCR callback but does not generate VLM captions.
Search text matches literal case-insensitive substrings in OCR OR caption; it
is not full text/semantic search or a question parser. Time bounds are inclusive,
multiple object labels use AND, and results are newest first with ID tie-breaking.

Connections use autocommit for standalone reads. add/enrich/prune and initial DDL
use explicit transactions. Completed standalone writes persist without an extra
commit. Explicit `with db.connection.transaction():` intentionally owns final
commit/rollback and nested method writes. Do not use `with db.connection:` as a
transaction shortcut: psycopg closes that connection when its context exits.
Connection timeout is 5 seconds, statement timeout 10 seconds, lock timeout 3
seconds. Revisit these limits with measured workloads; methods may raise on timeout.

Database construction creates tables/indexes if missing and therefore needs DDL
permissions. Coordinate schema ownership/provisioning before integration. Use
worker-owned connections and one Pipeline/FrameSelector per stream; do not share
mutable selector state or a single database transaction between concurrent requests.
Blocking OpenCV/model/psycopg work must be offloaded from the async FastAPI loop.
No FrameProvider adapter is implemented. Agree identity, authorized scope, capture
freshness, deletion and OCR contract first. A stored frame is not current evidence.

## Safe automated testing

Default discovery performs no PostgreSQL writes: integration tests skip unless an
explicit dedicated MIRA_TEST_DSN is supplied. No models or private media are needed.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
.\.venv\Scripts\python.exe -m pip check
git diff --check
```

For PostgreSQL integration, separately configure an existing dedicated database
whose name ends in `_test`, distinct from POSTGRES_DB in environment AND .env:

```powershell
$env:MIRA_TEST_DSN = 'host=127.0.0.1 port=5433 dbname=YOUR_DEDICATED_test user=YOUR_TEST_USER password=YOUR_TEST_PASSWORD'
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_mira*.py' -v
```

Tests create UUID-named schemas and independent connections to them; cleanup drops
only those generated schemas. There is no TRUNCATE/default-table reset. Retention
and rollback checks affect only synthetic fixture rows in those schemas. Missing
configuration skips integration tests; invalid/non-test/default targets fail before
connecting. Use a dedicated role restricted to the test database where practical.
Root PostgreSQL smoke scripts also require MIRA_TEST_DSN and use isolated schemas;
they have no import-time connections/writes. Model/image smoke scripts remain local
manual artifacts and should not be imported as automated test modules.

## Demo and evaluations

See [EVALUATION.md](EVALUATION.md), [DETECTION_EVALUATION.md](DETECTION_EVALUATION.md)
and [RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md). The repaired demo uses an
explicit MIRA_EVALUATION_DSN and a rollback-only schema; no SQLite file is used.
Evaluation reports remain local under ignored results/. One-image detection and
six-record synthetic retrieval pilots are preliminary, not general accuracy claims.

## Pending cleanup (files retained)

Do not use database_sqlite_backup.py or schema_sqlite_backup.sql: historical
backups, not a supported backend. Root compare_detectors.py and test_* smoke files
can later be consolidated under tools/mira after review. Their deletion is not
part of this cleanup. The tracked Word report is historical and stale; the report
generator has updated PostgreSQL descriptions, but regeneration needs optional
python-docx and has not been performed. Ignore rules cannot untrack an already
tracked report; decide separately whether to keep it in Git.
