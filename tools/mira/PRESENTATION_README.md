# Standalone presentation: one photo to PostgreSQL retrieval

Run in VS Code's PowerShell terminal from the WorldOutLoud repository root.
No FastAPI server, Ollama, iPhone, microphone, live video or internet is required.
The script reuses `FrameSelector`, `Detector` and `Database` without interface
changes. It uses the bathroom photo verified during Phase 2.

## Before presenting

- Start your existing Docker Desktop/PostgreSQL service. The existing PostgreSQL
  server must contain `worldoutloud_test`, with permission to create/drop schemas.
  This script does not create/reset databases or change Docker configuration.
- Keep your existing `.venv`, local `yolo26n.pt` at the repository root, and
  `data/detection-pilot-subset/images/bathroom.jpg`. None are provisioned/downloaded
  by the demo. Do not install anything or overwrite `.env` to run it.
- The script reads the existing POSTGRES_HOST/PORT/USER/PASSWORD environment or
  `.env` settings, but explicitly replaces the database target with
  **worldoutloud_test**. It never connects to `worldoutloud`. If MIRA_TEST_DSN is
  already set, it must explicitly name worldoutloud_test; otherwise validation
  rejects it. No credentials are printed or saved in the run summary.
- The test target must differ from the observation POSTGRES_DB setting. Do not
  change POSTGRES_DB to worldoutloud_test; the safety guard rejects that overlap.

## Exact PowerShell commands

```powershell
Set-Location 'C:\Users\User\Desktop\WorldOutLoud'
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -B tools/mira/presentation_demo.py
```

Every run prints a new output directory under ignored `results/presentation-demo/`:

- `bathroom_annotated.jpg`: retrieved image with real YOLO boxes/confidence labels.
- `bathroom_retrieved.jpg`: retrieved unannotated image for comparison.
- `summary.json`: actual detections, verification checks, timestamps and timings.

Use VS Code Explorer to open the printed annotated image. Each run creates a
unique directory; previous photos, reports, datasets and evaluation results are
never overwritten. A failure exits nonzero and keeps a failure summary if a run
directory was created. No annotations or accuracy scores are generated.

## What to explain while it runs

1. Load the original 2121 x 1414 bathroom photo.
2. OpenCV checks sharpness/brightness and prepares a 1280 x 853 frame using the
   current default settings. Enhancement is reported only if actually applied.
3. YOLO26n runs on CPU at confidence 0.50. Results are real detections; the
   expected toilet detection is not injected or guaranteed on another setup.
4. PostgreSQL stores the processed JPEG, detections and demo ingestion timestamp.
   The photo's original capture time is unknown; do not claim the demo timestamp
   is when the photograph was taken. OCR and caption fields stay empty.
5. Search by the highest-confidence detected label and exact timestamp.
6. Verify JPEG content, dimensions, metadata, detections and durability using a
   second connection after closing the writer. JPEG is lossy, so comparison uses
   the same local JPEG encode/decode reference, not original uncompressed pixels.
7. Save an annotated retrieved image, close connections and remove the unique
   temporary schema. A fresh connection checks that schema is gone.

This is a one-image functional demonstration, not an accuracy benchmark. The first
prediction timing may include lazy model initialization. No OCR or caption
generation is run, synthetic or otherwise.

## Isolation and failure handling

The existing `test_databases()` helper creates a UUID-named schema in the dedicated
test database and routes the existing Database constructor into that schema.
It closes fixture connections and drops only its own quoted schema in a finally
block, including Python exceptions and Ctrl+C. The context does not truncate or
delete observation tables. Model/image errors also exit through that context.

As with any cleanup code, forced process termination, machine shutdown or a lost
database connection can prevent cleanup. A failure summary identifies the demo
schema when available; do not run broad DROP/TRUNCATE commands. Have the schema
checked individually before retrying if cleanup could not finish.

If the demo fails, check Docker/PostgreSQL, dedicated database permissions,
the original image and existing weights. Do not change thresholds to manufacture
a detection, and do not substitute synthetic results for failed inference.
