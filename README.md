# WorldOutLoud

**An AI That Describes the World Out Loud.** A voice assistant with eyes for blind and visually impaired people. University project for *Multimedia Database and Image Processing*, Fall 2026/2027, Antonine University, Faculty of Engineering and Technology, Computer and Communication. Team: Ahmad, Mira and Karim.

- The phone camera sends frames to a laptop on the same Wi-Fi.
- The user asks questions aloud: "What's in front of me?", "What did that sign say?", "What was written on the door I just passed?".
- The laptop answers aloud in English, French or Arabic.
- It remembers recent observations in a multimedia database (images with objects, OCR text, time, and text and image embeddings), and warns about obstacles without being asked.

> **Safety.** WorldOutLoud is a helper, not a replacement for a white cane or a guide dog, and not a certified navigation system. It never says that something is safe and says when it is unsure. It does no face recognition: faces are detected only to be blurred before anything is stored or analysed.

![Architecture](docs/figures/technology-comparisons/architecture.png)

## Documentation

| Read this | For |
|---|---|
| [docs/FINAL_PROJECT_REPORT.docx](docs/FINAL_PROJECT_REPORT.docx) ([Markdown](docs/FINAL_PROJECT_REPORT.md)) | **The project report (start here):** objectives, architecture, technology comparisons, image processing, multimedia database, results (speed, search quality, answer accuracy, feedback), team responsibilities |
| [docs/evaluation/FINAL_ACCURACY_EVALUATION.md](docs/evaluation/FINAL_ACCURACY_EVALUATION.md) | **Latest independent result:** fresh 30-question test (new scenes and questions), every answer and the scoring rules |
| [docs/evaluation/MEMORY_DIAGNOSIS.md](docs/evaluation/MEMORY_DIAGNOSIS.md), [ANSWER_ACCURACY_EVALUATION.md](docs/evaluation/ANSWER_ACCURACY_EVALUATION.md) | First 30-question test (historical), diagnosis of its failures and the fixes |
| [docs/TECHNOLOGY_RESEARCH_AND_COMPARISONS.md](docs/TECHNOLOGY_RESEARCH_AND_COMPARISONS.md) ([Word version](docs/TECHNOLOGY_RESEARCH_AND_COMPARISONS.docx)) | Detailed technical reference: full research journey, every comparison and measurement, chronology, technology inventory |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How the system is built and where each part lives in the code |
| [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md) | Install, provision models, start the laptop backend |
| [docs/PHONE_ACCESS.md](docs/PHONE_ACCESS.md) | Use a phone on the same Wi-Fi (certificate, pairing, troubleshooting) |
| [docs/KARIM_IOS_HANDOVER.md](docs/KARIM_IOS_HANDOVER.md) | Update, build and test the native iPhone app |
| [docs/PRESENTATION_DEFENSE_GUIDE.md](docs/PRESENTATION_DEFENSE_GUIDE.md) | Revision sheet, likely questions, demo sequence |
| [docs/ASSISTANT_API.md](docs/ASSISTANT_API.md) | Shared API contract (web and native clients) |
| [AGENTS.md](AGENTS.md) | Contributor rules |
| [docs/references/](docs/references/) | Reconstructed assignment and research notes; documentation cleanup record |

Detailed measurement records (methods and sample counts) are cited by the report:
- `docs/PERFORMANCE.md`, `PRIVACY.md`, `OBSTACLE_AWARENESS.md`, `VISUAL_MEMORY.md`, `VISUAL_EMBEDDINGS.md`;
- `docs/PRODUCT_ACCEPTANCE.md`, `LOCAL_SPEECH.md`, `STT_COMPARISON.md`;
- `ocr/EVALUATION.md`, `docs/mira/`.

## Quick start (Windows laptop)

```powershell
.\start-worldoutloud.ps1 -CheckOnly   # check every resource
.\start-worldoutloud.ps1 -Lan         # start; prints the phone address and a pairing code
```

- On the phone, open the printed `https://<laptop-ip>:8443/dashboard/`, pair with the code, consent and start the camera.
- First-time installation and model provisioning: [docs/SETUP_GUIDE.md](docs/SETUP_GUIDE.md). Models are provisioned once, by hand; the backend never downloads them.

## Final technology stack

| Component | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, Uvicorn (TLS), PostgreSQL |
| Visual answers | Qwen3-VL 4B Instruct via Ollama (GPU) |
| Speech recognition | faster-whisper Base (GPU), Small for selected Arabic; automatic en/fr/ar detection (optional: `WOL_SPLIT_WHISPER=1`, Small writes French/Arabic) |
| Speech output | Kokoro-82M (English, French), Piper and device voices (Arabic, fallback) |
| Objects and warnings | YOLO26n, YOLO26n-pose, optical flow, looming, plain-surface test (CPU) |
| Face privacy | OpenCV YuNet + YOLO26n-pose, irreversible feathered blur, fail closed |
| Text reading | PaddleOCR PP-OCRv5 mobile (en/fr/ar), separate process |
| Memory search | Time, YOLO objects, OCR text, multilingual-E5 (signs), CLIP ViT-B/32 int8 (appearance) |
| Image processing | OpenCV: Laplacian sharpness, CLAHE, dHash + MAE duplicates, JPEG |
| Clients | React + TypeScript web app (phone and laptop); SwiftUI native iPhone app |
| Transport | Sampled JPEG frames and audio over HTTPS on a private LAN (not WebRTC/RTSP/HLS: see the report §15.3) |

## Team

Agreed split for presentation ownership (about 2 min 20 s each); Git keeps code authorship. AI coding tools (Claude Code, Codex) were used during development; everyone worked on integration.

| Member | Responsibility |
|---|---|
| Ahmad | AI assistant: Qwen3-VL, Ollama, Faster-Whisper, Kokoro/Piper, language switching, conversation, answer accuracy and speed, CPU/GPU management |
| Mira | Image processing and multimedia database: OpenCV, frame selection, detection, face blurring, obstacle awareness, PostgreSQL, E5/CLIP retrieval, search quality |
| Karim | Applications, OCR and communication: iOS app (SwiftUI), web app and dashboard (React, TypeScript), PaddleOCR, live streaming, phone-to-server communication, HTTPS and pairing |

Details: `docs/FINAL_PROJECT_REPORT.md` §10.

## Repository structure

```text
backend/
  main.py                 Legacy single-image API (/ask, /transcribe, /assistant/ask)
  ai/, speech/, assistant/ Qwen client, Whisper, orchestration
  mira/                   Mira's frame selection, detection wrapper, PostgreSQL database
  integration/            Sessions, streaming, privacy, awareness, memory, embeddings, voices
web/dashboard/            React + TypeScript web app (phone and laptop)
web/local-test/           Legacy local testing page
mobile/                   Karim's SwiftUI app and tests
ocr/                      Karim's PaddleOCR component and evaluation
tools/                    Launcher helpers, provisioning, evaluations and benchmarks
tests/                    Backend unit tests (mocked models)
docs/                     Documentation (see above); figures in docs/figures/
```

Models, recordings, databases, certificates, `.env` and virtual environments are ignored and never committed.

## Legacy API entry points (unchanged)

| Method / path | Multipart parts | Response |
|---|---|---|
| `GET /health` | — | `{"status":"ok"}` (liveness only) |
| `POST /ask` | `image` file, `question` text | `answer`, `model` |
| `POST /transcribe` | `audio` file | `text`, nullable `language`, `transcription_seconds` |
| `POST /assistant/ask` | `audio` file, `image` file | question, language, answer, model names, stage timings |

- Limits: images JPEG/PNG/WebP ≤ 10 MiB and 20 MP; audio ≤ 10 MiB and 60 s; questions ≤ 2,000 characters.
- Errors: `{"detail":"message"}`; validation errors: `{"detail":[...]}`.
- The session API used by the apps (frames, streamed answers, memory, pairing) is in [docs/ASSISTANT_API.md](docs/ASSISTANT_API.md).

## Development

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
Set-Location web\dashboard; npm test; npx tsc --noEmit
git diff --check
```

- Branches: personal feature branches → pull requests into `develop`; integration on `integration/full-system`. Never push directly to `develop` or `main` (see [AGENTS.md](AGENTS.md)).
- Current work branch: `feature/ios-privacy-voice-performance`.

## Limits to keep in mind

- Not a navigation system: no stairs, curbs or drop-offs, no metric distance; warnings were validated on synthetic sequences, not physical walks.
- Face blurring covers about 96% of identifiable-size faces on WIDER FACE, not all of them; raw frames travel over TLS to the laptop.
- Latest independent answer accuracy: 71.4% (fresh 30-question test, synthetic voices). Lebanese speech and Arabic OCR digits are weak.
- Keep at least 4 GB of RAM free: when Windows swaps, answers can take 10–40 s.
- No user study with blind or visually impaired people; the latest native build is not yet verified on a device.
- Sessions are deleted at Stop, after 15 minutes or at server start. Test only with people who agree.
