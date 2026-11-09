# Mira - Computer Vision & Multimedia Database

Implementation for Mira's part of the team assignment: frame selection, detector comparison, multimedia storage, search and evaluation. The PDF is the assignment brief; NotesMulti.docx contains team choices and proposed experiments, not measured project results.


## Integration status

This package is transferred under `backend/mira/`; it is not connected to Ahmad's FastAPI routes. No async frame-provider adapter is implemented or wired. Ahmad's speech, VLM, routes and Karim's files remain unchanged. The shared contract remains [ASSISTANT_API.md](../ASSISTANT_API.md); this document describes only Mira's module.

Run commands from the WorldOutLoud repository root, using `python -m backend.mira`. The three Mira dependency files are additive module requirements, not replacements for the team's root requirements.txt. Core NumPy/OpenCV ranges accept the team's pinned versions. The optional semantic file still requires Pillow<13, while the backend pins Pillow==13.0.0: do not install them together until compatibility is evaluated. No detector/CLIP installation or weight download is part of this transfer. Python-docx is used by the report tool.

Future integration needs the existing async `FrameProvider` contract, worker-owned SQLite connections, a query interpretation policy, and agreed capture time/session/authorized scope and OCR fields. Keep historical evidence distinct from current-view evidence.

## Start here (Windows PowerShell, repository-root commands)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements/mira/core.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_mira_core.py' -v
.\.venv\Scripts\python.exe tools/mira/demo.py
```

For a new team environment, follow the root README and use Python 3.13. The original standalone module was tested on Python 3.11; the combined Python 3.13 environment still needs validation. Do not copy the original virtual environment. The demo writes generated artifacts under ignored `data/mira/` and creates a SQLite database with synthetic images and fixture objects/text, not real detector or OCR predictions. If its database exists, choose another path: `python tools/mira/demo.py data/mira/new_demo.sqlite`.

## Process and search

Run all commands from the project root. Global `--db` goes before the subcommand.

```powershell
# No neural models needed:
.\.venv\Scripts\python.exe -m backend.mira ingest recording.mp4 --started-at "2026-11-09T10:00:00+02:00" --stream phone
# Install detectors and COCO evaluation when ready; weights download on first use:
.\.venv\Scripts\python.exe -m pip install -r requirements/mira/models.txt
.\.venv\Scripts\python.exe -m backend.mira ingest recording.mp4 --started-at "2026-11-09T10:00:00+02:00" --detector yolo26n
.\.venv\Scripts\python.exe -m backend.mira ingest 0 --detector rfdetr-nano --max-frames 300
.\.venv\Scripts\python.exe -m backend.mira search --object chair --start "2026-11-09T10:00:00+02:00" --end "2026-11-09T10:05:00+02:00"
.\.venv\Scripts\python.exe -m backend.mira enrich 1 --text "Meeting Room 204" --caption "Door beside corridor"
.\.venv\Scripts\python.exe -m backend.mira search --text "Meeting Room"
.\.venv\Scripts\python.exe -m backend.mira export 1 retrieved.jpg
.\.venv\Scripts\python.exe -m backend.mira prune --before "2026-11-09T09:30:00+02:00"
```

`0` is the webcam; compatible RTSP/HTTP sources can replace it. WebRTC transport belongs to the streaming teammate, who can call Pipeline.ingest with decoded frames. Recorded videos need the actual timezone-aware recording start; without it timestamps are processing arrival times. Database timestamps are UTC epoch seconds. Video offsets use frame index/FPS, suitable for constant-frame-rate recordings; variable-rate recordings need decoder-provided presentation timestamps through ingest.

Default detector is `none`, so objects remain empty until a detector runs. CPU is default; `--device cuda:0` requires compatible PyTorch/CUDA. Choose your PyTorch build before installing model requirements for GPU execution. Model and CLIP dependencies/weights are optional and are not installed by the core setup. Dependency ranges are not a GPU lockfile; record `pip freeze` after validation.

## Implemented behavior

- OpenCV Laplacian-variance blur rejection, minimum spacing, dHash plus intensity-difference duplicate suppression, resizing, CLAHE on dark accepted frames and a periodic sharp-frame heartbeat. Compare against the last stored frame, not all historic images. Config thresholds need camera-specific calibration. Small sign changes can be missed; measure these cases. Brightening cannot repair missing detail.
- YOLO26n and RF-DETR Nano adapters produce label/confidence/xyxy boxes in stored-image coordinates. RF-DETR gets RGB input and sparse COCO labels are mapped correctly.
- SQLite stores JPEG BLOBs and normalized frame/object/embedding metadata atomically. Time, stream/time and object-label indexes support basic retrieval. BLOBs are practical for a small project; a large deployment may need managed object storage.
- Search combines inclusive time bounds, stream, exact normalized object labels (AND across labels), and case-insensitive Unicode text substrings. Results are newest first. Text scans candidate rows; add full-text indexing only if measured scale requires it. This is structured retrieval, not a natural-language question parser.
- Pruning cascades to objects and embeddings and compacts SQLite. Schedule the command in server deployment; no background scheduler is included. Manage backup/export retention separately.
- Optional CLIP text-to-image retrieval with time/stream constraints. It scans vectors for a small recent-memory database. Cosine scores are not probabilities; multilingual quality needs evaluation.

## OCR and integration with teammates

OCR inference is not implemented here. Your notes name PP-OCRv6 Medium and PP-OCRv5 Arabic; confirm the multilingual checkpoint with the OCR owner. A callback receives a BGR image and returns text. Alternatively enrich stored frames after OCR or VLM processing. Manual enrich commands are for integration/demo, not OCR accuracy claims.

```python
from backend.mira.database import Database
from backend.mira.pipeline import Pipeline
from backend.mira.detectors import Detector

db = Database('data/mira.sqlite')
pipeline = Pipeline(db, Detector('yolo26n'), ocr=my_ocr_callback)
result = pipeline.ingest(decoded_bgr, captured_epoch_seconds, stream='phone-1')
frames = db.search(start=window_start, end=window_end, objects=['chair'])
# Supply db.image(frame_id), text, labels and timestamps to the assistant.
# Close db on shutdown; use a separate connection per worker.
```

Use one Pipeline/FrameSelector per stream. This delivery is a Python/CLI module; the team integrates mobile transport, OCR, voice, VLM, dashboard and hosted API. It performs no face recognition and no navigation-safety decisions. Assistant answers must follow the brief's uncertainty and evidence requirements.

## Optional semantic search

Evaluate basic retrieval first. If queries like "somewhere to sit" miss frames labeled chair, compare CLIP on the same manually judged questions.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements/mira/semantic.txt
.\.venv\Scripts\python.exe -m backend.mira semantic-index
.\.venv\Scripts\python.exe -m backend.mira semantic-search --text "somewhere to sit"
```

Re-index after new frames. This implementation embeds images, not OCR/captions. Only retain semantic search if its measured benefit justifies latency and memory alongside Qwen.

## Files

- `backend/mira/`: processing, detector adapters, SQL schema, database, pipeline, optional semantic search, evaluation and CLI.
- `tests/test_mira_core.py`: seven functional tests including rollback, retention and Unicode search.
- `docs/mira/Mira_Technical_Explanation.docx`: editable Word explanation; rebuild using `tools/mira/build_report.py`.
- `docs/mira/DESIGN.md`: architecture, scope and presentation outline.
- `docs/mira/EVALUATION.md`: evaluation commands, methodology and unfilled result tables.

The transferred Word report is the original standalone explanation; this README contains the updated repository paths. Core checks use synthetic fixtures. Real detector/semantic runs and accuracy measurements remain to be performed with consented images and annotations. No results are invented.

## Primary references (checked 9 November 2026)

- https://docs.ultralytics.com/models/yolo26/
- https://github.com/roboflow/rf-detr
- https://github.com/roboflow/rf-detr/blob/develop/docs/learn/pretrained.md
- https://github.com/roboflow/rf-detr/blob/develop/src/rfdetr/assets/coco_classes.py
- https://github.com/cocodataset/cocoapi
- https://github.com/mlfoundations/open_clip

The detector APIs were checked against official sources. Published scores in the notes have different benchmark conditions and are not local comparison results. Review upstream license terms before redistribution.

## Transfer verification (9 November 2026)

The transferred module was checked from the WorldOutLoud repository root using the original Mira environment's Python 3.11 interpreter with `-B` (no bytecode writes); that environment was not modified. No package/model installation was performed.

- `python -B -m unittest discover -s tests -p 'test_mira_core.py' -v`: 7 tests passed.
- `python -B -m unittest discover -s tests -p 'test_*.py' -v`: Mira's 7 tests passed, but the three existing backend test modules failed to import (`httpx` missing in test_assistant/test_backend; `fastapi` missing in test_transcription). The documented 81 backend tests did not execute; this is an environment blocker, not a verified backend regression.
- `python -B -m backend.mira --help`: passed. Copied Python syntax and requirements include paths were checked.

Python 3.13 and a WorldOutLoud-specific backend environment are not available on this laptop at transfer time. Install/configure an approved team environment separately and rerun the full suite before considering the integration validated. The backend also imports its existing Whisper runtime; do not add stubs or report model-free fixture tests as real inference. No async frame-provider adapter is implemented or wired by this transfer.
