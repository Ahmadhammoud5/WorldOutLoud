# WorldOutLoud

WorldOutLoud is a university project for an AI assistant for blind and visually
impaired people. The intended system receives an iPhone camera stream and a spoken
question, selects relevant visual evidence, and returns an answer for native
device speech playback. Useful earlier frames will support questions about
previously encountered objects and text.

**The team contributions are combined on `integration/full-system`.** The original
single-image backend is preserved. An opt-in session API connects Mira's
pipeline/PostgreSQL, Karim's OCR and real dashboard/iPhone transport adapters.
This work awaits model/device acceptance; a physical end-to-end demo is unverified.

**Presentation and teammates (2026-11-27, branch `feature/ios-privacy-voice-performance`):**
[technical reference](docs/WORLDOUTLOUD_TECHNICAL_REFERENCE.md) (every technology, decision and measurement),
[presentation defence guide](docs/PRESENTATION_DEFENSE_GUIDE.md) and the
[iOS update guide for Karim](docs/IOS_UPDATE_GUIDE.md).

Start with the [first-demo guide](docs/INTEGRATION_GUIDE.md), the
[shared API contract](docs/ASSISTANT_API.md), and the
[integration results and blockers](docs/INTEGRATION_REPORT.md).
Original handoffs remain intact; they record component readiness before integration.

For this provisioned Windows laptop, run **`.\start-worldoutloud.ps1`** from the
repository root, then consent and **Start Live** in the browser. It reuses local
PostgreSQL/Ollama/Whisper and trusted localhost TLS, handles local authorization,
and opens the existing React application. See the [local launch guide](docs/INTEGRATION_GUIDE.md#8-local-windows-application)
and [current checkpoint](docs/LOCAL_INTEGRATION_CHECKPOINT.md) for verified scope
and remaining physical-device/model gates. No manual credentials or Docker setup
are needed for the normal local interface.

To use a **phone on the same Wi-Fi** (its own camera and microphone, AI on this
laptop), start with **`.\start-worldoutloud.ps1 -Lan`** and follow
[docs/PHONE_ACCESS.md](docs/PHONE_ACCESS.md) (certificate trust, firewall, pairing code).
The web app (Home, Voice, Memory, Help, Settings) adapts to phones, tablets and laptops.

Karim's independent [PaddleOCR component](ocr/README.md) supports English, French
and Arabic with a versioned JSON evidence adapter and reproducible synthetic
evaluation. The integration callback stores its full evidence with Mira's frames;
real-model Windows compatibility and real-camera evaluation remain acceptance gates.

The requirements below summarize the professor's supplied assignment text,
**Multimedia Database and Image Processing — Fall 2026/2027: An AI That Describes
the World Out Loud**, Faculty of Engineering and Technology, Department of
Computer and Communication. The responsibility split follows the team's brief.
The original PDF file is not checked into this repository.

## University requirements

- Stream live phone video to the server; WebRTC, RTSP or HLS are listed options.
  The first adapter sends sampled JPEGs over HTTPS, not a continuous video codec.
- Keep useful sharp/new/informative frames, read text with OCR, detect objects,
  and search a multimedia database using text, objects, time and meaning.
- Combine speech, relevant stored visual evidence and a VLM into short, honest,
  spoken answers. Admit uncertainty and support at least two of English, French
  and Arabic. The backend preserves these languages, but accuracy still needs
  independently checked multilingual examples.
- Provide an accessible mobile app and a web dashboard showing device live
  stream/status, stored-frame timeline and past questions/answers. These views
  have fixture development views and separate authorized real-data adapters.
  The integration demo applies a fixed 15 minute session/deletion policy.
- Treat the assistant as a helper, never a replacement for a white cane or guide
  dog. Never say a situation is safe; no face recognition. Obtain participants'
  consent, retain only necessary evidence and delete old frames.
- Deliver Git code with a README, a short design/technology/results presentation,
  speed/search-quality/answer-accuracy/feedback results, a live demo with member
  questions, and a record of each member's contribution.

Optional bonuses include unsolicited warnings and preprocessing to improve
blurry/dark images. Mira rejects blur and enhances darkness with CLAHE. Unsolicited
obstacle warnings are implemented in the integration backend (`backend/integration/awareness.py`,
[OBSTACLE_AWARENESS.md](docs/OBSTACLE_AWARENESS.md)); all answers and warnings must obey the
evidence and safety limits and never claim a path is safe.

## Architecture and data flow

Working combined request:

```text
audio recording + one encoded image (multipart/form-data)
    -> POST /assistant/ask
    -> validate image
    -> local Whisper Base: original-language question
    -> FrameProvider.retrieve(question, language, supplied frame)
       default: return the uploaded image
    -> validate any replacement evidence
    -> local Ollama / Qwen3-VL: image + question -> answer
    -> JSON: question, language, answer, model names, stage timings
```

`/transcribe` and `/ask` also work independently. The existing `/test` browser
page composes those two standalone APIs for local camera/microphone testing.
It is a development aid, not Karim's final dashboard.

Opt-in integrated path (model/device acceptance still required):

```text
Karim: iPhone capture/streaming + microphone + OCR + native speech / dashboard
    -> Mira: frame quality/selection + detection + stored multimedia evidence
    -> Ahmad: existing speech -> retrieval adapter -> VLM orchestration
    -> Karim: display and speak the returned answer
```

`/sessions` defines consented capability authorization, multipart JPEG ingestion,
monotonic sequence/client sampling times, bounded backpressure, scoped search and
deletion. Current questions require recently sampled stored evidence; historical
questions explicitly select an authorized frame ID. Historical evidence cannot
establish current surroundings. See the shared API contract for exact limits.

## Technology stack and decisions

| Component | Choice | Status |
| --- | --- | --- |
| Backend | Python 3.13, FastAPI, Pydantic, Uvicorn | Working |
| Visual answers | `qwen3-vl:4b-instruct` through local Ollama | Working, one selected image per question |
| Speech recognition | faster-whisper Base, local files, CPU INT8, four threads | Working; automatic language detection, no translation |
| Media validation | Pillow images; PyAV / NumPy audio decoding | Working |
| Computer vision | OpenCV | Mira's selection/dedup/quality/CLAHE reused by ingestion |
| Object detection | YOLO26n versus RF-DETR Nano | Both wrappers/evaluator implemented; streaming uses YOLO on CPU; local weights absent here |
| Text recognition | PaddleOCR | Karim's extractor/evidence converter wired to storage; isolated-runtime adapter; Windows model acceptance pending |
| Visual memory/retrieval | PostgreSQL 17 | Mira's structured object/text/time search reused within session scope; sign events with multilingual-E5 semantic ranking; search by appearance with CLIP ViT-B/32 image embeddings of stored keyframes in Mira's `embeddings` table ([VISUAL_EMBEDDINGS.md](docs/VISUAL_EMBEDDINGS.md)) |
| Face privacy | OpenCV YuNet + YOLO26n-pose, irreversible blur | Fail closed before storage/OCR/Qwen ([PRIVACY.md](docs/PRIVACY.md)) |
| Answer voices | Kokoro-82M (en/fr), Piper (ar/fr), device voices | Laptop CPU; [PERFORMANCE.md](docs/PERFORMANCE.md) §11–14 |
| Mobile UI | SwiftUI iPhone app and native device text-to-speech | Karim's camera/voice/TTS and local mock acceptance; new HTTPS adapter awaits Xcode/device testing |
| Web UI | React + TypeScript + Vite dashboard | Preserved fixture views plus authorized real live/history/evidence/Q&A workspace; browser/device acceptance pending |

`requirements.txt` preserves the existing pinned Python environment. Do not add
another speech/VLM stack to duplicate working services. Qwen3-ASR was an evaluated
experiment and is not a runtime dependency; the retained
[comparison](docs/STT_COMPARISON.md) explains the Whisper decision.

## Team responsibilities

| Owner | Responsibilities | Existing code / integration boundary |
| --- | --- | --- |
| Ahmad — AI assistant and backend | FastAPI architecture/APIs, Qwen3-VL, Whisper, orchestration, multilingual evidence-grounded answers, retrieval integration, backend performance/GPU optimization | `backend/main.py`, `ai/`, `speech/`, `assistant/`, schemas/config/validation and their tests |
| Mira — computer vision and multimedia database | OpenCV processing, blur/quality checks, duplicate detection, informative frame selection, enhancement, object detection evaluation, database, frames with timestamps/object labels/OCR text, retrieval by time/objects/text, semantic retrieval investigation if needed | `backend/mira/`, its schema/tests and evaluation tools; reused by `backend/integration/`. Coordinate shared APIs with Ahmad. |
| Karim — mobile, streaming, OCR and dashboard | SwiftUI app, camera/microphone handling, streaming, native speech playback, PaddleOCR implementation/evaluation, web dashboard, mobile/backend communication | Mobile code in `mobile/`; final web code under `web/`; coordinate a backend package for OCR/ingestion. Use existing HTTP contracts. |

Everyone participates in integration and testing. Mira stores/retrieves OCR text;
Karim implements and evaluates OCR. Neither should recreate Ahmad's transcription,
VLM client or assistant workflow. Integration adapters preserve their modules.

## Current implementation status

| Milestone | Completed and tested work |
| --- | --- |
| 1 | Image + text `/ask`, local Ollama integration, image/question validation, actionable upstream errors and safety prompt |
| 2 | `/transcribe`, local CPU Whisper Base, decoding/resampling, input limits, lazy model reuse and recording evaluation plan |
| 3 | Unified `/assistant/ask`, language preservation, stateless orchestration and injectable frame-provider boundary |
| 4 preparation | Test-only retrieval mocks, stored-frame contract checks, timeout/cancellation, sanitized provider failures, independent retrieval timing, sequential-request/recovery and backward-compatibility tests, Swift multipart examples |

The original backend has 81 tests. The combined suite adds Mira, OCR and session
checks; PostgreSQL tests require a dedicated disposable database, while inference
fixtures need no models/private media. Current counts, real local inference
measurements and remaining gates are in [INTEGRATION_REPORT.md](docs/INTEGRATION_REPORT.md).
Model instructions do not establish accuracy or safety.

## Repository structure

```text
backend/
  main.py                 FastAPI routes, lifecycle and dependency injection
  config.py               Ollama host and stage timeouts
  schemas.py, images.py    JSON contracts and image validation
  ai/ollama_client.py      Qwen3-VL request, shared prompt and error mapping
  speech/                 Local Whisper service and evaluation plan
  assistant/              Frame-provider protocol and orchestration
  mira/                   Existing OpenCV/detection/PostgreSQL/search implementation
  integration/            Scoped sessions, ingestion, OCR bridge and frame provider
docs/ASSISTANT_API.md      Shared integration reference, including Swift examples
docs/STT_COMPARISON.md     Archived experiment and model decision
tests/                    Generated fixtures, mocked services and contract tests
ocr/                      Karim's standalone PaddleOCR, evaluation and handoff schema
mobile/                   Karim's SwiftUI iPhone app, XCTest and UI test targets
web/local-test/           Existing local development UI
web/dashboard/            Fixture development and authorized real backend workspace
models/whisper-base/      Local model files; ignored and absent from clones
```

## Single-image development setup from a fresh clone

For the combined database/streaming demo, use [INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md)
instead. The loopback commands below preserve the original development workflow.

Prerequisites: Git, a working Python 3.13 installation, and Ollama if you will run
real visual inference. A Mac with Xcode is needed for Karim's native iPhone work;
the backend and mocked tests can be developed independently on Windows.

This repository is private: Mira and Karim need collaborator access or an
authorized GitHub account/key. Clone the existing `develop` branch:

```powershell
git clone --branch develop https://github.com/Ahmadhammoud5/WorldOutLoud.git
Set-Location WorldOutLoud
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

If `py` is unavailable, use the installed Python 3.13 executable to create the
environment. Run commands at the repository root. No activation script, `.env`,
separate FFmpeg executable or frontend build is required. Do not copy another
machine's `.venv`: recreate it. The recorded environment is Windows/Python 3.13;
other OS/Python combinations require their own dependency validation.

### Models: provision separately, once

Models and recordings are deliberately absent from Git. Tests and `/health` do
not need them. Check your installed resources before downloading anything.

- **Vision:** start the installed Ollama application or `ollama serve`. Check
  `ollama list` for the exact `qwen3-vl:4b-instruct` tag. Only if missing and you
  intend to run real inference, provision it separately with
  `ollama pull qwen3-vl:4b-instruct`. Never commit its blobs/checkpoints.
- **Speech:** place an approved local faster-whisper Base checkpoint in
  `models/whisper-base/`. It must contain nonempty `model.bin`, `config.json`,
  `tokenizer.json` and `vocabulary.txt`. On a machine without those files, an
  explicit one-time provisioning command is:

  ```powershell
  .\.venv\Scripts\hf.exe download Systran/faster-whisper-base model.bin config.json tokenizer.json vocabulary.txt --local-dir models/whisper-base
  ```

- **Arabic speech (optional):** the same command with `Systran/faster-whisper-small`
  and `--local-dir models/whisper-small`.
- **Privacy, pose, door and memory models:** `.\.venv\Scripts\python.exe -m
  tools.integration.provision_assistive_models` (YuNet, YOLO26n-pose, YOLOE, multilingual-E5,
  CLIP ViT-B/32 int8 + its multilingual text encoder for search by appearance, browser BlazeFace;
  run `npm ci` in `web/dashboard` first). Face privacy is required by the integration backend;
  appearance search is optional ([VISUAL_EMBEDDINGS.md](docs/VISUAL_EMBEDDINGS.md);
  `WOL_IMAGE_EMBEDDINGS=0` turns it off).
- **Voices:** install the Piper runtime with `.\.venv\Scripts\python.exe -m pip install
  --target data/runtime/tts --no-deps --only-binary=:all: piper-tts==1.8.0 pathvalidate==3.3.1`,
  then `.\.venv\Scripts\python.exe -m tools.integration.provision_speech` (Piper fr/ar and
  Kokoro en/fr; `--skip-kokoro` for Piper only). See [LOCAL_SPEECH.md](docs/LOCAL_SPEECH.md).
- **Detection/OCR (local application only):** `.\.venv\Scripts\python.exe -m
  tools.integration.provision_models` fetches official `yolo26n.pt` and PP-OCRv5
  exports once, never overwriting existing files. Runtimes go in ignored
  `data/runtime/detection` and `.venv-ocr`; see the
  [integration guide](docs/INTEGRATION_GUIDE.md). The launcher reports either as
  disabled when missing.

The backend never downloads models automatically. Missing speech files produce
503 when speech is requested; missing Ollama/model produces 503 on visual calls.
Do not download PaddleOCR, detection or alternative ASR models for backend tests.

### Start the backend

With the required local models provisioned and Ollama running:

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000/docs` for multipart uploads, `/test` for the existing
local testing page, or `/health` for liveness. Model initialization is lazy;
first inference can take longer. Use one Uvicorn worker initially to avoid
duplicating Whisper memory. Stop with Ctrl+C.

| Optional environment setting | Default | Meaning |
| --- | --- | --- |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Local Ollama address |
| `OLLAMA_TIMEOUT_SECONDS` | `180` | Positive finite Ollama HTTP timeout |
| `FRAME_RETRIEVAL_TIMEOUT_SECONDS` | `10` | Positive finite provider timeout |

Set these before startup and restart after changes. There is no configurable
speech-model name or automatic GPU optimization in this version; Ollama manages
vision model placement. Whisper is explicitly CPU-only.

## API and integration entry points

| Method / path | Required multipart parts | Successful response |
| --- | --- | --- |
| `GET /health` | None | `{"status":"ok"}`; liveness only |
| `POST /ask` | `image` file, `question` UTF-8 text | `answer`, `model` |
| `POST /transcribe` | `audio` file | `text`, nullable `language`, `transcription_seconds` |
| `POST /assistant/ask` | `audio` file, `image` file | recognized question/language, answer, model names and transcription/retrieval/answering/total seconds |

Images: JPEG/PNG/WebP with matching supported MIME, at most 10 MiB and 20 MP.
Audio: decodable WAV/M4A/MP3/FLAC/OGG/WebM, at most 10 MiB and 60 seconds.
Questions: at most 2,000 characters. Convert HEIC to JPEG. Runtime errors use
`{"detail":"message"}`; request-validation errors use `{"detail":[...]}`.
Standalone transcription returns 200 with empty text for no speech; unified
orchestration returns 422 and does not call vision. See the
[exact request/response/error and Swift contracts](docs/ASSISTANT_API.md).

**Mira:** preserve `async retrieve(FrameRequest) -> VisualFrame | None` from
`backend/assistant/frames.py`. It receives the recognized question, optional
language code and validated uploaded image. Return real encoded image bytes and
MIME, or `None` for no suitable evidence; raise on retrieval failures. Ahmad's
workflow handles validation, timing, errors and VLM execution. The
[adapter handoff and test recipe](docs/ASSISTANT_API.md#testing-miras-adapter-without-the-mobile-app)
lets you test without a phone or model download. There is no owner/timestamp/
session field in that shared interface. The request-local `ScopedProvider` now
supplies session scope and freshness without changing it.

**Karim:** call the existing multipart endpoints; `/assistant/ask` returns the
answer as JSON text for your app to display/speak. `/transcribe` plus `/ask`
supports review/edit-before-answer. Reuse the
[Swift request and error examples](docs/ASSISTANT_API.md#swift-multipart-examples-for-karim).
Streaming/ingestion and OCR now follow the opt-in contract above. A
physical phone cannot reach the backend using the phone's own `127.0.0.1`.
Agree a reachable HTTPS endpoint, authentication and platform permissions before
private testing; the current loopback server is not a deployed mobile service.

## Branching and contributions

`develop` is the shared integration baseline. `main` is unchanged by this handoff.
Keep personal branches; make changes through pull requests targeting `develop`.

After cloning, Mira runs:

```powershell
git switch develop
git pull --ff-only origin develop
git switch -c feature/mira-vision-db
git push -u origin feature/mira-vision-db
```

Karim's existing branch is `feature/karim-ios-ocr-dashboard`. If your branch
already exists, switch to it instead of recreating or overwriting it, then
integrate updated `develop` with coordination. Ahmad continues on
`feature/ahmad-ai-backend`. Read [AGENTS.md](AGENTS.md), coordinate shared interface
changes, run the tests, and review PRs before future merges. Do not push directly
to `develop` or merge into `main` as part of teammate feature work.

## Remaining work and safety limits

- Real YOLO/Paddle execution and compatibility on Windows; representative
  multilingual camera/speech/answer evaluation and semantic retrieval.
- Trusted TLS deployment and real iPhone streaming/voice/TTS/dashboard acceptance;
  new Swift changes require Xcode checks, including the unresolved contrast audit.
- Real-device integration, independently transcribed multilingual/noisy speech,
  ambiguous-scene testing, and representative CPU/RAM/GPU/load measurements.
- No face recognition or identity inference; no unsupported claims that an action
  or scene is safe. Describe visible evidence and uncertainty. Obtain consent
  for testing and agree retention/deletion before storing frames or recordings.
- Opt-in sessions retain selected images/OCR/questions in PostgreSQL until deletion
  or fixed expiry; raw previews occupy one memory slot briefly. Legacy routes
  retain no history. Framework uploads may spool temporarily; Ollama may retain
  model/context memory. Prompt
  rules are not a verified safety filter. Never commit private recordings,
  frames, credentials, local environments, model weights or database contents.

For detailed backend history see [backend/README.md](backend/README.md); use this
root README and [ASSISTANT_API.md](docs/ASSISTANT_API.md) as the teammate entry points.

## Web dashboard

Karim's [React + TypeScript + Vite dashboard](web/dashboard/README.md) provides
Overview, demo feed controls, a selectable frame timeline, multilingual Q&A and
system-status views in its preserved fixture mode. That mode is explicitly
simulated and runs no backend requests. **Connect authorized backend** opens a
separate real-data workspace when served from the backend HTTPS origin; it never
falls back to fixtures. AI model readiness remains unknown until checked.
The existing `web/local-test/` backend tool remains separate.

```sh
cd web/dashboard
npm ci
npm run dev -- --port 5173
```

Open <http://127.0.0.1:5173/>. Use the scenario selector to explore standard, empty
and first-request-failure states. Start the demo feed explicitly; it stops on
navigation/backgrounding. No backend or models are required.

```sh
npm run typecheck
npm test
npm run build
```

The [dashboard README](web/dashboard/README.md) documents service interfaces,
privacy, manual accessibility checks and exact feed/history/security/status
contracts from Karim's independent component. The combined API and launch/pairing
steps are in [ASSISTANT_API.md](docs/ASSISTANT_API.md) and
[INTEGRATION_GUIDE.md](docs/INTEGRATION_GUIDE.md). `/health` establishes HTTP liveness
only. Real browser/device validation remains pending.
