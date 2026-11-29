# WorldOutLoud architecture

This file describes how the system is put together and where each part lives in the code. The reasons behind each choice, the alternatives and the measurements are in [TECHNOLOGY_RESEARCH_AND_COMPARISONS.md](TECHNOLOGY_RESEARCH_AND_COMPARISONS.md). The API contract is [ASSISTANT_API.md](ASSISTANT_API.md).

![Final architecture](figures/technology-comparisons/architecture.png)

## 1. Components and where they run

| Component | Runs on | Role |
|---|---|---|
| Web app (React + TypeScript + Vite) | Phone browser (Safari/Chrome) or laptop browser | Camera, microphone, voice activity detection, playback, interface, Memory screen, Diagnostics |
| Native app (SwiftUI, Karim) | iPhone | Same role as the web app, using AVFoundation, AVAudioSession and Apple voices |
| Backend (FastAPI + Uvicorn with TLS) | Windows laptop | Every AI model, the multimedia database, pairing and sessions |
| Ollama | Windows laptop (GPU) | Serves Qwen3-VL 4B |
| PostgreSQL | Windows laptop | Multimedia database |
| PaddleOCR subprocess | Windows laptop (CPU, own Python environment) | OCR of stored frames |
| Speech helper subprocess | Laptop (CPU, same Python environment) | Piper voices and the espeak-ng pronunciation used by Kokoro |

Phone ↔ laptop traffic uses HTTPS on the same private Wi-Fi network. The phone sends sampled JPEG frames and audio questions. The laptop answers with frame acknowledgements (privacy-blurred preview, warnings, status) and NDJSON answer sentences, optionally with WAV audio. This is not WebRTC, RTSP or HLS (research report §15.3).

## 2. The three paths

**Live path: every analysed frame, about 2.5 per second, CPU.**
1. Decode and validate (size limits, EXIF rotation, sequence number, clock offset).
2. Face privacy, failing closed: YuNet + YOLO26n-pose + small-person bands, object and animal vetoes, 4×4-cell feathered blur.
3. Fast perception in parallel: YOLO26n objects, sparse optical flow (camera motion), phase-correlation looming, plain-surface test.
4. Awareness tracker → warnings (en/fr/ar), held during the user's speaking turn unless urgent.
5. Frame selection (Mira) → PostgreSQL when the frame carries readable text or is a 20 s keyframe.

**Background path: low priority, never blocks the live path.**
- The OCR subprocess reads stored frames. Lines with confidence ≥ 0.7 become sign events with E5 vectors.
- The CLIP indexer embeds stored keyframes (512-d). It is gated on speech, open questions, warnings, camera speed, CPU and RAM.

**Question path: one question at a time, GPU.**
- `/prepare` at speech start, `/prefetch` at the first pause, then `/assistant/ask` with the audio.
- Whisper → language choice (en/fr/ar) → intent and evidence:
  - current question: newest redacted frame ≤ 3 s old;
  - past question: time, objects, OCR text, E5 sign search or CLIP view search.
- Qwen3-VL → per-sentence guard (language, safety wording, honest uncertainty) → TTS (Kokoro en/fr, Piper ar, or the device voice) → NDJSON to the phone.

## 3. Resource rules

- `gpu_budget.py` loads Qwen first and keeps it 100% on the GPU. Whisper uses the GPU only when at least 600 MB is free (Small: 900 MB).
- Everything else runs on the CPU: detection, privacy, motion, OCR, E5, CLIP, Kokoro and Piper.
- Queues are bounded: one frame upload in flight (429 when busy); OCR re-reads skipped while a job is pending; the CLIP queue holds 24.
- Models are provisioned once and never downloaded at runtime. Nothing leaves the laptop.

**Fault isolation (2026-11-29).**
- **Why a separate process:** espeak-ng, the native pronunciation library used by Piper (French and Arabic) and by Kokoro, crashed the whole backend once during a session. It now runs in a separate helper process (`speech.SpeechProcess` → `speech_process.py`), the same design as the OCR subprocess.
- **What a crash costs:** a crash or a hang loses only that one sentence. Each call has a time limit (Piper 20 s, pronunciation 5 s), the backend returns 503 for that audio, and the web and iPhone apps say the sentence with the device's own voice. The next request starts a new helper.
- **No restart loop:** three failures within 60 s pause the helper for 60 s, and requests during the pause fail immediately.
- **Verified:** with the helper killed during a live session, frames were still accepted, the server stayed healthy, and the next Arabic, English and French answers all had audio.
- **Platforms:** works the same on Windows and macOS. `WOL_SPEECH_PROCESS=0` runs speech in the backend process, as before.

## 4. Data lifecycle

| Data | Kept? | Lifetime |
|---|---|---|
| Raw camera frame | No | Memory only, dropped after detection and blur |
| Redacted current frame | Memory | Current evidence ≤ 3 s |
| Stored redacted frames, objects, OCR, sign events, image vectors, questions | PostgreSQL | Until Stop Live, 15-minute expiry or server start; ≤ 100 frames, ≤ 60 events |
| Question audio | No | Decoded for Whisper, never stored |
| Voice cache (fixed warning phrases) | Disk | Kept; contains no user data |
| Logs | Console | Exception types only; no media, transcripts or answers |

Schema and ER diagram: research report §10 ([figure](figures/technology-comparisons/er-diagram.png)). SQL: `backend/mira/schema.sql` and `backend/integration/schema.sql`.

## 5. Where to look in the code

| Topic | Files |
|---|---|
| Legacy single-image API (`/ask`, `/transcribe`, `/assistant/ask`) | `backend/main.py`, `backend/assistant/`, `backend/ai/ollama_client.py`, `backend/speech/transcriber.py` |
| Session routes, streaming answers, prepare/prefetch | `backend/integration/routes.py` |
| Session worker, fast path, memory routing, language state, user-turn hold | `backend/integration/service.py` |
| Storage, pruning, session deletion | `backend/integration/storage.py` |
| Frame selection (calibrated) | `backend/integration/selection.py` (wraps Mira's `backend/mira/processing.py`) |
| Face privacy and blur | `backend/integration/privacy.py` |
| Obstacle awareness | `backend/integration/awareness.py`, `motion.py`, `surface.py`, `spatial.py` |
| Sign memory and retrieval | `backend/integration/events.py`, `memory.py`, `embeddings.py` (E5), `doors.py` (YOLOE) |
| Image embeddings (CLIP) | `backend/integration/image_embeddings.py` |
| OCR bridge | `backend/integration/ocr_bridge.py`, `ocr_process.py`; Karim's library in `ocr/` |
| Speech in and out | `backend/speech/transcriber.py`, `backend/integration/speech.py` (helper client), `speech_process.py` (helper), `kokoro.py`, `voice_cache.py` |
| Language and intent | `backend/integration/language.py`, `intent.py` |
| GPU placement | `backend/integration/gpu_budget.py` |
| Pairing, grants, LAN | `backend/integration/local.py`, `native.py`, `start-worldoutloud.ps1`, `tools/local_app.py` |
| Mira's computer vision and database | `backend/mira/processing.py`, `pipeline.py`, `detectors.py`, `database.py`, `schema.sql` |
| Web app | `web/dashboard/src/components/LiveAssistant.tsx`; `services/desktopTesting.ts`, `voiceActivity.ts`, `speechArbiter.ts`, `warningPolicy.ts`, `audioOutput.ts`, `smoothPreview.ts` |
| Native app | `mobile/WorldOutLoud/App/NativeLiveModel.swift`, `NativeAPI.swift`; `mobile/WorldOutLoud/Live/*.swift` |
| Evaluation and benchmark tools | `tools/integration/` (`benchmark_spoken_latency.py`, `evaluate_*.py`, `check_*_e2e.py`) |
