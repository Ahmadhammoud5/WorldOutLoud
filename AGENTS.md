# WorldOutLoud contributor instructions

## Purpose and current architecture

WorldOutLoud is a university visual assistant for blind and visually impaired
people. Read `README.md` and `docs/ASSISTANT_API.md` first. The legacy backend
accepts one image and a text/audio question. Opt-in `backend/integration/` adds
session-scoped JPEG ingestion, Mira's pipeline/storage, Karim's OCR callback and
optional local subprocess, retrieval and dashboard adapters. Physical end-to-end
streaming remains unverified; read `docs/INTEGRATION_GUIDE.md` and
`docs/INTEGRATION_REPORT.md`. The root README summarizes the professor's supplied
Fall 2026/2027 assignment text and agreed team split; the PDF file itself is not
checked in. Required outcomes include at least two languages, live video,
searchable visual memory, an accessible app/dashboard and evaluated demo results.
Do not claim those planned components are complete.

`backend/main.py` composes FastAPI routes and process-wide services. The combined
flow is image validation -> `speech/transcriber.py` -> `assistant/frames.py`
provider -> `ai/ollama_client.py`. `assistant/orchestrator.py` coordinates it.
Schemas/config and image validation are shared. Existing `web/local-test/` is
a local development tool, not the final dashboard.

## Ownership and placement

- Ahmad: FastAPI/APIs, Whisper, Qwen3-VL, assistant orchestration, retrieval
  integration and backend performance/GPU work. Reuse these services.
- Mira: OpenCV frame processing, quality/blur checks, deduplication, informative
  selection/enhancement, YOLO26n versus RF-DETR Nano evaluation, multimedia
  database and retrieval by time/objects/text; semantic search if needed.
  Store timestamps, object labels and OCR text. Add clearly named modules under
  `backend/` and implement the existing frame-provider adapter.
- Karim: SwiftUI iPhone app in `mobile/`, camera streaming/microphone/native
  speech, PaddleOCR implementation/evaluation, dashboard under `web/`, and
  mobile/backend transport. Coordinate placement of OCR/ingestion backend code.
- Everyone integrates and tests. Mira consumes/stores OCR output; Karim owns OCR.
  Coordinate before changing another teammate's modules or shared interfaces.
  Preserve existing/uncommitted contributions; do not overwrite or duplicate them.

## Shared contracts

- Keep `/ask` (`image` file + `question` form text), `/transcribe` (`audio` file)
  and `/assistant/ask` (`audio` + `image` files) compatible. Bodies are multipart,
  not JSON/base64. Preserve response fields and string/list `detail` error forms.
- Keep `FrameRequest(question, language, supplied_frame)` and
  `VisualFrame(image: bytes, content_type: str)` compatible. Providers return one
  real supplied/stored frame or `None`; exceptions mean service failure.
  Do not fabricate evidence, silently fall back after failure, or use stale frames
  as current evidence. Scope/timestamps bind to a request-local `ScopedProvider`
  in the opt-in session API; original constructors and legacy APIs stay compatible.
- Keep image/audio limits, worker-thread CPU execution, lazy local-only Whisper
  loading, retrieval cancellation/timeout, and stateless request behavior.
  Providers must use async I/O or offload blocking work and configure I/O timeouts.
- Keep the shared safety/language prompt. Update `docs/ASSISTANT_API.md` when
  agreed interfaces change, rather than creating competing API documentation.

## Setup and verification

From the repository root, with Python 3.13 installed:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
git diff --check
```

Reuse an existing working environment instead of recreating it. There are 81
original backend tests plus teammate/integration suites; inference/transport are
mocked and fixtures generated in memory. PostgreSQL checks require a dedicated
test DSN; `tools/integration/test_postgres.py` owns a disposable container.
They require no running Ollama, model weights or private recordings. Run relevant
tests while editing and the complete suite before publishing shared changes.
If editing the local testing page, also run `node --check web/local-test/app.js`.
Real model/device/accuracy tests are separate; do not describe mocks as evidence
of real-world accuracy. Never download models unnecessarily. Models are separately
provisioned as described in the README, not auto-fetched by the backend.

## Branches and publishing

Base feature branches on the updated existing `develop` branch:
Ahmad `feature/ahmad-ai-backend`, Mira `feature/mira-vision-db`, Karim
`feature/karim-ios-ocr-dashboard`. Check `git status` and branches before edits.
Fetch/pull `develop` with `--ff-only` before creating a new personal branch.
Do not recreate an existing personal branch or delete one. Submit PRs into
`develop`; do not push directly to it or modify/merge into `main` without an
explicit task authorizing that. Commit/push/merge only within the user's scope.

Integration changes belong on `integration/full-system`; preserve teammate merge
history. Full integration uses one backend process and an authorized PostgreSQL
database. Never install Karim's conflicting Mac OCR pins over the backend runtime;
use the optional local `WOL_OCR_PYTHON` bridge with a separately validated environment.
No automatic AI weight downloads; real-mode failures must never select mock data.

## Safety, privacy and scope

No face recognition or identity inference; never say a situation/action is safe.
This is a helper, not a replacement for a white cane or guide dog. Use visible
evidence and uncertainty. Obtain consent for testing. Agree ownership,
authorized retrieval scope and appropriate frame retention/deletion before real
storage. Do not retain/log request media, transcripts or adapter exception text
containing private details. Never commit secrets, `.env` files, recordings,
private frames, databases, checkpoints/model weights or virtual environments.
Check staged files and ignore rules before committing. Keep work focused; do
not implement another student's algorithms/app as part of backend preparation.
