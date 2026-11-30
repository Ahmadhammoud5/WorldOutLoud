# WorldOutLoud

**An AI that describes the world out loud.** A voice assistant with eyes for blind and visually impaired people.

University project, *Multimedia Database and Image Processing*, Fall 2026/2027, Antonine University, Faculty of Engineering and Technology. Team: Ahmad, Mira and Karim.

> **Safety.** WorldOutLoud is a helper, **not** a replacement for a white cane or a guide dog, and not a navigation system. It never says that a path or situation is safe, and it says when it is unsure. It does **no face recognition**: faces are detected only to be blurred before anything is stored, shown or analysed.

![Architecture](docs/figures/architecture.png)

## Objectives and main features

- **Ask aloud, hear the answer:** "What is in front of me?", « Qu'est-ce qu'il y a devant moi ? », «شو في قدامي؟». The language is detected for every question: English, French or Arabic.
- **Live camera from the phone:** about 2.5 images per second go over an encrypted connection to the computer that runs the AI.
- **Visual memory**, a multimedia database storing images with their time, detected objects, OCR text and vectors:
  - "What was written on the door I passed?"
  - "Did I see a red chair?"
  - "What did I see two minutes ago?"
- **Search by text and appearance:** E5 text embeddings and CLIP image embeddings.
- **Obstacle warnings** without being asked: "Careful, there's a chair directly ahead." Ordinary warnings wait while the user speaks.
- **Image processing:** blur and darkness checks, duplicate removal, CLAHE enhancement, face blurring, OCR.
- **Two clients:** a web app for phones and the laptop dashboard, and a native SwiftUI iPhone app.

## Technology stack

| Component | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, Uvicorn (TLS), PostgreSQL |
| Visual answers | Qwen3-VL 4B Instruct via Ollama |
| Speech recognition | faster-whisper Base; Small for selected Arabic |
| Speech output | Kokoro-82M (English, French), Piper (French, Arabic), device voices as fallback |
| Objects and warnings | YOLO26n, YOLO26n-pose, optical flow, looming, plain-surface test |
| Face privacy | OpenCV YuNet + YOLO26n-pose, irreversible blur |
| Text reading | PaddleOCR PP-OCRv5 mobile (en/fr/ar), separate process |
| Memory search | Time, YOLO objects, OCR text, multilingual-E5-small, CLIP ViT-B/32 INT8 + multilingual text encoder |
| Clients | React + TypeScript web app; SwiftUI iPhone app |
| Transport | Sampled JPEG frames and audio over HTTPS on a private LAN (not WebRTC/RTSP/HLS) |

## Prerequisites (on the computer that runs the backend)

- **Software:** Python 3.13 (plus 3.12 for OCR on macOS), Node.js, PostgreSQL 17, Ollama, mkcert, Git.
- **Models:** provisioned once with the repository's tools ([docs/SETUP.md](docs/SETUP.md) §2). **Model weights are not in Git**, and the backend never downloads them.
- **Hardware:**
  - Windows: an NVIDIA GPU is used when present, otherwise the CPU.
  - macOS (Apple silicon): Whisper and the other models run on the CPU; Qwen uses Ollama with Metal.
- **Phones:** run no AI model. They only need a browser or the native app.

## Setup and start

The full guide is [docs/SETUP.md](docs/SETUP.md). In short, on branch **`main`** (final release; `develop` is the shared development branch):

**Windows**

```powershell
.\start-worldoutloud.ps1 -CheckOnly    # check every resource
.\start-worldoutloud.ps1 -Lan          # start; prints the phone address and a pairing code
```

**macOS**

```bash
(cd web/dashboard && npm ci && npm run build)
.venv/bin/python tools/start_native_mac.py --installation "$PWD" --lan-ip "$(ipconfig getifaddr en0)"
```

## Connect a phone

1. Put the phone on the same private Wi-Fi as the backend computer.
2. First time only: open `https://<ip>:8443/local/ca.crt` and trust the certificate.
3. **Web app:** open `https://<ip>:8443/dashboard/`, enter the 6-digit pairing code printed by the launcher, then consent and press Start Camera.
4. **Native app:** [docs/IOS_SETUP.md](docs/IOS_SETUP.md).

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'   # backend (Windows: .\.venv\Scripts\python.exe)
cd web/dashboard && npm test && npx tsc --noEmit               # web app
```

Models and transport are mocked, so no running models are needed. iOS tests run in Xcode ([docs/IOS_SETUP.md](docs/IOS_SETUP.md)). Measured results: [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md).

## Documentation

| File | Content |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System, image pipeline, database, assistant, memory, apps, communication, process isolation |
| [docs/SETUP.md](docs/SETUP.md) | Windows and macOS installation, models, PostgreSQL, HTTPS, start, phones |
| [docs/API.md](docs/API.md) | Backend endpoints and contracts used by both apps |
| [docs/IOS_SETUP.md](docs/IOS_SETUP.md) | Build, install, pair and test the native iPhone app |
| [docs/TEST_RESULTS.md](docs/TEST_RESULTS.md) | Model comparisons, speed, search quality, accuracy, memory, privacy |
| [docs/evaluation/](docs/evaluation/) | Complete evaluation evidence |
| [AGENTS.md](AGENTS.md) | Contributor rules |

## Team

All three members integrated, tested and prepared the live demonstration. AI coding tools (Claude Code, Codex) were used during development. The Git history keeps the authorship of each contribution.

| Member | Contributions | Presentation part |
|---|---|---|
| **Ahmad** | FastAPI backend and question API, Whisper, Qwen3-VL orchestration, streaming answers, GPU budget, face privacy, obstacle awareness, sign memory (E5), image embeddings (CLIP), voices, language handling, web live assistant, evaluations, system integration | AI assistant: Qwen, speech recognition and synthesis, languages, conversation, accuracy and speed |
| **Mira** | Frame selection (Laplacian, dHash + MAE, CLAHE), YOLO26n / RF-DETR detector wrapper, multimedia database (SQLite then PostgreSQL schema), search by time/objects/text, detection and retrieval evaluations | Image processing, detection, face privacy, obstacle awareness, PostgreSQL, E5, CLIP, search quality |
| **Karim** | Native SwiftUI iPhone app (camera, microphone, voice UI, pairing, Live Assistant), PaddleOCR component (en/fr/ar), React dashboard foundation, native pairing adapter, Mac launcher | iOS and web apps, OCR, live streaming, phone-to-server communication, HTTPS and pairing |

## Privacy and safety rules

- **Faces:** faces are blurred **before** an image is stored, shown or analysed. If blurring fails, the frame is dropped. There is no face recognition.
- **Stored data:** only useful frames are stored (about 75 per 10 minutes, at most 100 per session). Question audio is never stored.
- **Deletion:** everything is deleted at Stop, after 15 minutes without activity, or when the server starts.
- **Local only:** nothing is sent to the internet.
- **Consent:** test only with people who agree.
- **Never commit:** `.env`, certificates, recordings, databases or model weights (`.gitignore`).
- **Safety wording:** answers never say "safe", never invent distances, and say when the system is unsure. Stairs and curbs are not detected.

## Repository structure

```text
backend/          FastAPI app; integration/ (sessions, memory, privacy, awareness, speech); mira/ (vision + database)
web/dashboard/    React + TypeScript web app (phone and laptop)
mobile/           SwiftUI iPhone app and tests
ocr/              PaddleOCR component and its evaluation
tools/            Launchers, provisioning, evaluation tools
tests/            Backend tests (mocked models)
docs/             Documentation (above)
```
