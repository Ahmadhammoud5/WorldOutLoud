# WorldOutLoud architecture

How the system is built and where each part lives in the code.
- API contract: [API.md](API.md).
- Measured results: [TEST_RESULTS.md](TEST_RESULTS.md).

![Architecture](figures/architecture.png)

## 1. Components and where they run

| Component | Runs on | Role |
|---|---|---|
| Web app (React + TypeScript + Vite) | Phone or laptop browser | Camera, microphone, voice activity detection, playback, Memory screen, Diagnostics |
| Native app (SwiftUI) | iPhone | Same role as the web app, with AVFoundation, AVAudioSession and Apple voices |
| Backend (FastAPI + Uvicorn, TLS) | The computer running the backend (Windows laptop or Mac) | Every AI model, the multimedia database, pairing and sessions |
| Ollama | Backend computer (GPU when available) | Serves Qwen3-VL 4B |
| PostgreSQL | Backend computer | Multimedia database |
| PaddleOCR subprocess | Backend computer (CPU, own Python environment `.venv-ocr`) | Reads text in stored frames |
| Speech helper subprocess | Backend computer (CPU) | Piper voices and the espeak-ng pronunciation used by Kokoro |

**Phone ↔ backend traffic:**
- It uses HTTPS on the same private Wi-Fi.
- The phone sends sampled JPEG frames (~2.5 analysed per second) and each question as one audio file.
- The backend answers with frame acknowledgements (blurred preview, warnings, status) and NDJSON answer sentences, optionally with WAV audio.
- This is **not** WebRTC, RTSP or HLS: frame-by-frame upload was chosen because every image needs its own timestamp and face blur.

## 2. The three paths

**Live path: every analysed frame, CPU.**
1. Decode and validate: size limits, rotation, sequence number, clock offset.
2. **Face privacy, failing closed:** YuNet + YOLO26n-pose find faces and heads, and each region is replaced by 4×4 averaged colour blocks. If blurring fails, the frame is dropped.
3. **Fast perception in parallel:** YOLO26n objects, sparse optical flow (camera motion), looming (approach), plain-surface test (walls).
4. **Awareness tracker → warnings** (en/fr/ar). They are held during the user's speaking turn unless urgent.
5. **Frame selection → PostgreSQL** (Section 3).

**Background path: low priority, never blocks the live path.**
- The OCR subprocess reads stored frames. Lines with confidence ≥ 0.7 become **sign events** with E5 vectors.
- The CLIP indexer embeds stored frames (512 numbers each). It pauses while the user speaks and when CPU or RAM is short.

**Question path: one question at a time.**
1. `/prepare` at speech start (ordinary warnings wait), `/prefetch` at the first pause (Qwen pre-reads the image), then `/assistant/ask` with the audio.
2. **Whisper** writes the question and chooses its language (en/fr/ar), confirmed by the words themselves.
3. **Intent:** current or past; object, colour, sign, time, path or distance.
4. **Evidence:** the newest blurred frame (≤ 3 s old) for current questions, or memory retrieval for past ones (Section 5).
5. **Qwen3-VL** answers. Every sentence passes a guard: language, no "safe" verdicts, no invented distances, honest uncertainty.
6. **Speech:** Kokoro (en/fr), Piper (fr/ar) or the device voice. Answers stream to the phone sentence by sentence.

## 3. Image-processing pipeline

| Step | Method | Rule |
|---|---|---|
| Grayscale | 0.299 R + 0.587 G + 0.114 B | Used for sharpness, duplicates and motion |
| Blur | Variance of the Laplacian at 640 px | Reject below an absolute floor or below 40% of this camera's recent normal (motion blur) |
| Darkness | Mean gray level | Below 20 unusable; 20–70 enhanced with **CLAHE** on the L channel (LAB) |
| Duplicates | dHash (9×8 → 64 bits) + Hamming distance, thumbnail MAE | Duplicate if ≤ 4 bits and MAE ≤ 8; a finer local-change test keeps new signs with the same layout |
| Keyframes | Event-driven | Stored if new text is read, if a new kind of object or a different scene appears (≥ 6 s after the last view), or every 20 s. A sign read again only updates its time |
| Camera motion | Shi–Tomasi corners, Lucas–Kanade flow, RANSAC | No "getting closer" when only the phone moved |
| Tracking | IoU ≥ 0.3 | An object is announced once, not every frame |

Mira's selector (`backend/mira/processing.py`) does the selection, wrapped by `backend/integration/selection.py` (calibrated sharpness, local-change test).

## 4. Multimedia database (PostgreSQL)

| Table | Content |
|---|---|
| `frames` | Redacted image (BYTEA), capture time, sharpness, brightness, OCR text |
| `objects` | YOLO labels, confidences and boxes per frame |
| `embeddings` | CLIP image vectors per frame (model and revision recorded) |
| `wol_sessions` | Session, language, token, last frame |
| `wol_questions` | Questions, answers and the frame used as evidence |
| `wol_events` | Remembered signs/text: first and last seen, kind (room, exit, product…), door relation, E5 vector |
| `wol_ocr` | OCR evidence (lines, confidences, positions) |

- **Deletion:** everything is linked to its session and deleted with it (`ON DELETE CASCADE`) at Stop, after 15 minutes without activity, or at server start.
- **Limits:** at most 100 stored frames per session (sign frames are protected) and 60 sign events.
- **Schema files:** `backend/mira/schema.sql` and `backend/integration/schema.sql`. The schema is created and extended automatically at startup.

![Database relations](figures/database-relations.png)

## 5. Historical memory and retrieval

| Question | Method |
|---|---|
| "What was written on the door I passed?" | Sign events: time window, exact numbers, door evidence, E5 similarity, order words ("last", "before that") |
| "Did I see a bicycle?", "What colour was the car?", "What was next to the laptop?" | Stored views: YOLO labels + CLIP appearance similarity |
| "What did I see two minutes ago?" | Capture time (±60 s or 30%, whichever is larger) |
| "What was in front of me earlier?" | The last stored view of a **different** scene than the current one |

**Process:**
1. Past tense is recognised in en/fr/ar, including Lebanese forms such as «شفت», «كان», «شكان», «مرقت».
2. Lebanese words in appearance queries are mapped to Modern Standard Arabic for CLIP: «حمرا» → «حمراء».
3. **If no stored view is clearly similar**, Qwen checks up to 3 candidates from **different scenes** with a yes/no question (each ≤ 3 s, no new check after 3 s).
4. Qwen then answers from the chosen stored image.
5. **Arabic signs:** remembered Arabic signs are read by Qwen from the stored sign image, because PaddleOCR drops Arabic digits.
6. **Nothing found:** the reply is honest: "I don't have a saved view that clearly shows that… it may still have been there." It never says something was absent.

Code: `memory.py` (routing, ranking), `service.py` (`recall`, storage), `events.py` (sign events), `embeddings.py` (E5), `image_embeddings.py` (CLIP), `routes.py` (Qwen checks, answers).

## 6. AI assistant

- **Qwen3-VL 4B through Ollama:** kept 100% on the GPU (`gpu_budget.py`). It pre-reads the image at the user's first pause and streams sentences.
- **Whisper:**
  - Base on the GPU when ≥ 600 MB of video memory is free, otherwise on the CPU (Macs use the CPU);
  - Small when Arabic is selected and it fits.
  - Optional `WOL_SPLIT_WHISPER=1` (CUDA only): Base on the CPU detects the language and Small writes. Off by default.
- **Safety and language rules:** `intent.py` (question types, guards, spoken style) and `language.py`.
- **Voices:** Kokoro-82M (English, French) and Piper (French, Arabic) on the CPU. Fixed warnings are cached on disk.

## 7. Native iOS and web applications

- **Web app** (`web/dashboard/`):
  - one React + TypeScript app for phones and the laptop dashboard;
  - continuous listening with voice activity detection, microphone recovery, priority speech (answers before ordinary warnings);
  - a blurred camera preview, the conversation with each answer's evidence image, and Visual memory (signs, saved views, text and appearance search);
  - Settings and Diagnostics.
- **Native app** (`mobile/`): SwiftUI with the same backend API. It has:
  - camera and microphone capture, Apple voices or the laptop's natural voice;
  - native pairing (6-digit code) and VoiceOver support.

  Appearance-search buttons exist only in the web app; spoken memory questions work in both.

## 8. Communication, pairing and process isolation

- **HTTPS:** mkcert certificates. With `-Lan`, a certificate for the backend's Wi-Fi address is issued from the same local CA. Phones download only the public CA (`/local/ca.crt`).
- **Pairing:**
  - The launcher prints a single-use 6-digit code, valid 15 minutes. Settings › *Use your phone on the laptop* shows a new one.
  - Only the printed HTTPS origin from private addresses is accepted.
  - The operator key is never sent to the browser.
- **Process isolation:**
  - PaddleOCR runs in its own Python environment and process (`ocr_bridge.py` ↔ `ocr_process.py`).
  - Piper and espeak-ng run in a helper process (`speech.SpeechProcess` ↔ `speech_process.py`). A crash or hang loses only that sentence: the backend returns 503, the apps use the device voice, and the next request restarts the helper.
  - Each call is time-limited (Piper 20 s, pronunciation 5 s). Three failures within 60 s pause the helper for 60 s.
  - `WOL_SPEECH_PROCESS=0` keeps speech in the backend process.

## 9. Data lifecycle

| Data | Kept? | Lifetime |
|---|---|---|
| Raw camera frame | No | In memory only, dropped after detection and blur |
| Redacted current frame | Memory | Current evidence ≤ 3 s |
| Stored redacted frames, objects, OCR, sign events, vectors, questions | PostgreSQL | Until Stop, 15-minute expiry or server start |
| Question audio | No | Decoded for Whisper, never stored |
| Voice cache (fixed warning phrases) | Disk | Kept; contains no user data |
| Logs | Console | Exception types only; no media, transcripts or answers |

## 10. Where to look in the code

| Topic | Files |
|---|---|
| Legacy single-image API (`/ask`, `/transcribe`, `/assistant/ask`) | `backend/main.py`, `backend/assistant/`, `backend/ai/ollama_client.py`, `backend/speech/transcriber.py` |
| Session routes, streamed answers, prepare/prefetch | `backend/integration/routes.py` |
| Session worker, storage policy, memory routing | `backend/integration/service.py`, `storage.py`, `memory.py`, `events.py` |
| Frame selection | `backend/mira/processing.py`, `backend/integration/selection.py` |
| Face privacy | `backend/integration/privacy.py` |
| Obstacle awareness | `backend/integration/awareness.py`, `motion.py`, `surface.py`, `spatial.py` |
| Embeddings | `backend/integration/embeddings.py` (E5), `image_embeddings.py` (CLIP), `doors.py` (YOLOE) |
| OCR | `backend/integration/ocr_bridge.py`, `ocr_process.py`; library in `ocr/` |
| Speech | `backend/speech/transcriber.py`, `backend/integration/speech.py`, `speech_process.py`, `kokoro.py`, `voice_cache.py` |
| Language and intent | `backend/integration/language.py`, `intent.py` |
| GPU placement | `backend/integration/gpu_budget.py` |
| Pairing and LAN | `backend/integration/local.py`, `native.py`, `start-worldoutloud.ps1`, `tools/local_app.py`, `tools/start_native_mac.py` |
| Database and vision (Mira) | `backend/mira/` |
| Web app | `web/dashboard/src/` |
| Native app | `mobile/WorldOutLoud/` |
| Evaluation tools | `tools/integration/` |
