# WorldOutLoud — Presentation Defence Guide (revision sheet)

This is the short version for revision before presenting. Every number here comes from
[WORLDOUTLOUD_TECHNICAL_REFERENCE.md](WORLDOUTLOUD_TECHNICAL_REFERENCE.md), which names the source document of
each result.

**Rule for the presentation:**
- Say **"measured on public or synthetic material"** whenever that is the case.
- Never say "safe", "guaranteed" or "real-world accuracy".

## 1. The one-minute pitch

- WorldOutLoud is a voice-first visual assistant for blind and visually impaired people.
- The phone sends camera frames and spoken questions over HTTPS to a laptop on the same Wi-Fi.
- The laptop runs all the AI locally:
  - Whisper hears the question;
  - Qwen3-VL answers it;
  - YOLO26n and a rule-based tracker warn about obstacles;
  - PaddleOCR, E5 embeddings and PostgreSQL remember signs;
  - faces are blurred before anything is stored or analysed.
- Answers are spoken in English, French or Arabic (Kokoro, Piper or the phone's voice).
- It is an assistant, not a navigation system. It never says a path is safe.

## 2. The stack

| Layer | Technology |
|---|---|
| Phone | React web app (Safari/Chrome) and Karim's SwiftUI app |
| Transport | HTTPS (mkcert TLS), multipart JPEG ~2.5 frames/s, NDJSON streamed answers, pairing code |
| Backend | Python 3.13, FastAPI, Uvicorn, Pydantic, one worker per session |
| GPU | Qwen3-VL 4B Q4_K_M via Ollama (3.57 GB); Whisper Base int8 (+0.25 GB) |
| CPU | YOLO26n, YOLO26n-pose, YuNet, OpenCV processing, PaddleOCR (separate process), E5, Kokoro, Piper |
| Database | PostgreSQL 17: frames (BYTEA), objects, OCR (JSONB), sign events (with vectors), Q&A |
| Hardware | i7-12650H, RTX 3060 Laptop 6 GB, 16 GB RAM, Windows 11 |

## 3. The decisions to defend (decision → measured reason)

| Decision | Reason (measured unless marked) |
|---|---|
| Qwen3-VL 4B (no other VLM benchmarked) | Fits fully on 6 GB with Whisper; en/fr/ar; offline; Apache-2.0 |
| YOLO26n over RF-DETR Nano | 34–37 ms vs 89–92 ms; false "person" on hand + bottle 3/12 vs 11/12 |
| YOLO + rules instead of asking Qwen for warnings | 35 ms vs 1.6–2.0 s per new frame; geometry can be tracked; warning ≈ 0.5–0.6 s after the object appears |
| YuNet 0.3 + pose + vetoes | Faces ≥ 32 px 90.9% (YuNet 0.5) → 96.2%; profiles 69.7% → 90.4% |
| Blur instead of grey squares | Natural look; still irreversible (≤ 4×4 averages); detail removed in 134/134 faces |
| Feather 15% → 5%, `POSE_ALONE` 0.4 | Fan false masks 17 → 9 of 96; mask footprint 1.39× → 1.11× of the box; cost 7 of 4,372 faces |
| faster-whisper Base over Qwen3-ASR | 0.82 s vs 2.52 s; 334 MiB vs 5.77 GiB RAM |
| Whisper Small for selected Arabic | Arabic WER 44.3% → 22.3% (24 human FLEURS clips) |
| Whisper on the GPU | 1.4 s → 0.11 s per question |
| Automatic language limited to en/fr/ar | Decisions 315/360 → 345/360; 24/24 end-to-end language consistency (synthetic voices) |
| Kokoro for en/fr | Natural neural voice on the CPU (GPU stays free); 0.4–0.85 s per sentence; cached warnings 5–7 ms |
| Piper for Arabic | Kokoro has no Arabic; diacritizer round-trip WER 61.2% → 28.6% |
| PaddleOCR | en/fr/ar recognizers; Arabic 29/30 words on synthetic signs (no other OCR benchmarked) |
| Hybrid memory with E5 | 33/39 → 38/39 questions (synthetic 10-minute walk) |
| CLIP ViT-B/32 int8 image embeddings + multilingual text (2026-11-28) | Search stored views by appearance: test top-1 en 0.92 / fr 0.92 / ar 0.62 vs 0.62 object search; image → image 0.70 vs 0.25; CPU background, no latency regression measured, RAM cost up to ~210 MB ([VISUAL_EMBEDDINGS.md](VISUAL_EMBEDDINGS.md)) |
| PostgreSQL (after SQLite) | Transactions, cascading deletion, JSONB; BYTEA read 1.0 ms vs files 5.6 ms |
| `gpu_budget.py` | A split Qwen took 15.3 s vs 1.07 s; now always 100% on the GPU |
| `/prefetch` pre-encoding | Prefill 1.7–1.9 s → 0.19–0.41 s; first sentence 1.83 s median |
| Local instead of cloud | Privacy, offline use, cost (project rule; ElevenLabs rejected) |

## 4. The most important numbers (memorize)

- **First answer sentence:** 1.83 s median after the user stops speaking (p90 2.16 s). This was a replay of the
  native app's requests with synthetic voices.
- **Faces protected:** about 96% of faces ≥ 32 px in WIDER FACE; about 4 in 100 hard faces missed.
- **Obstacles:**
  - warning ≈ 0.5–0.6 s after the object enters the view;
  - walls and doors warned 2.0 s before contact (7/7, synthetic approaches).
- **Stationary chair:** 2 warning events in 30 s (chair and table once each).
- **Languages:** 345/360 language decisions; 24/24 end-to-end; Arabic WER 22.3% with Small.
- **Memory:** 38/39 questions; signs read exactly en 6/6, fr 6/6, ar 4/6.
- **Resources:**
  - GPU 5.0–5.4 of 6 GB;
  - CPU about 96% in full sessions;
  - RAM is the tightest resource (as little as 0.34 GB free).
- **Tests:** 489 backend tests and 136 web tests pass.

## 5. Image-processing concepts we implemented (course link)

| Concept | Where | One-line explanation |
|---|---|---|
| Laplacian variance | Frame selection | Few edges = low variance = blurred; below 65 not stored |
| CLAHE on LAB lightness | Dark frames (< 70) | Tile-wise histogram equalization with a clip limit of 2.0 |
| dHash + thumbnail MAE | Duplicate frames | 64-bit gradient fingerprint; Hamming ≤ 4 and MAE ≤ 8 = duplicate |
| Area / bilinear interpolation | Every resize, the blur | Area for shrinking (anti-aliasing), bilinear for smooth enlarging |
| Privacy blur | Faces | 4×4 area averages → bilinear + Gaussian σ = 5 → smoothstep feather outside the box |
| IoU | Tracking, evaluation | Overlap / union; track match ≥ 0.3, true positive ≥ 0.5 |
| Shi–Tomasi + Lucas–Kanade + RANSAC | Camera motion | Background corners → flow → robust similarity transform |
| Phase correlation scale search | Looming | Zoom previous frame by candidates, FFT-correlate; τ = Δt / ln(s) |
| High-pass + quadratic lighting fit | Plain walls | Grid cells with no detail on a smooth gradient = one surface |
| JPEG / PCM WAV | Multimedia data | Lossy DCT images; 16-bit PCM audio at 16 kHz in, 22–24 kHz out |

**Not ours (inside libraries):**
- NMS (inside Ultralytics);
- network input normalization;
- OCR detection and recognition internals.

## 6. Multimedia database concepts we used

- Multimedia objects (BYTEA JPEG) stored **with extracted features**: objects, OCR text, 384-dimensional
  embeddings.
- **Retrieval** by time, object label, exact text and meaning (cosine similarity), plus hybrid ranking and
  ambiguity listing.
- **Indexes** on `(stream, captured_at)`, `(label, frame_id)` and `(session_id, last_seen)`.
- **Data reduction:** keyframe selection, so only sharp, new, informative frames are kept (567 → 71–77 per
  10 min).
- **Lifecycle:** `ON DELETE CASCADE`; ≤ 100 frames and ≤ 60 events per session; deleted at Stop, after 15 min
  and at server start.
- **Content-based image retrieval (2026-11-28):** a 512-d CLIP vector per stored view; query by description
  (en/fr/ar) and by example (image → image); hybrid with YOLO labels and time; Qwen verifies.
- **Not implemented:** a vector index (pgvector/ANN; exact NumPy search over ≤ 100 views takes 0.03 ms), full-text
  search indexes.

## 7. Architecture decisions in one breath

- **Phone captures, laptop thinks**: the GPU is on the laptop.
- **GPU only for Qwen + Whisper**: anything else would push Qwen to the CPU.
- **Parallel CPU fast path** (YOLO, YuNet, pose): 2.5 frames/s.
- **Faces blurred before storage, OCR and Qwen**, and fail closed.
- **One frame in flight** (backpressure), and current evidence ≤ 3 s old.
- **Warnings from rules**, answers from the VLM.
- **Streamed sentences** and the pre-encoded view for speed.

## 8. Likely questions: short answers

| Question | Answer to say |
|---|---|
| Why Qwen3-VL? | It fits fully on our 6 GB GPU next to Whisper, answers in all three languages and runs offline. We did not benchmark other VLMs. |
| Why not Qwen alone? | It takes 1–2 s per new frame; YOLO takes 35 ms, and warnings need geometry we can track. |
| YOLO vs RF-DETR? | One-stage CNN vs detection transformer. We measured RF-DETR 2.5× slower with more false people. |
| What is YOLOE? | Open-vocabulary detection; too low recall for warnings (doors 7/20, stairs 1/17), so it only adds detail. |
| Pose estimation? | People with 17 keypoints: confirms real people and locates turned-away heads to blur. |
| IoU / NMS / confidence? | Overlap over union; NMS removes duplicate boxes (inside Ultralytics); confidence is a score, not accuracy. |
| Real distances? | No: one camera. Relative terms and time to contact (≈ 2 s). |
| Dangerous vs ordinary object? | In the walking corridor, on the floor, near or approaching, confirmed in 2 of 3 frames. |
| Repeated warnings? | Tracked once, same warning not repeated within 20 s, only "getting closer" escalates. |
| Detection vs recognition? | We find where faces are to blur them; we never determine who. |
| How does the blur work? | Keep at most 4×4 colour averages per face, enlarge smoothly, fade outside the box. Irreversible. |
| Why blur, not grey? | Natural look, same regions, still irreversible. |
| Fans blurred? | Weak pose "people" and face-like textures; we raised the lone-pose threshold and narrowed the edge: 17 → 9 of 96 frames. |
| Why Faster-Whisper? | CTranslate2 int8: 0.1–0.3 s on the GPU; Qwen3-ASR was 3× slower with 17× the RAM. |
| Why two Whisper sizes? | Small halves Arabic errors but needs ~900 MB of free VRAM. |
| Lebanese Arabic? | A dialect with little data; short phrases sound like Latin/Spanish. Our rules choose Arabic: 30/30 decisions, but transcription is still loose. |
| Why Kokoro / Piper? | Kokoro is natural and CPU-only but has no Arabic; Piper covers Arabic offline. |
| ONNX / Ollama / quantization? | Standard model format + runtime; local LLM server; fewer bits per weight (Q4, int8). |
| Embeddings / cosine? | Vectors of meaning; cosine = normalized dot product; it lets "computer lab" find "ROOM 204 COMPUTER LAB". |
| Why PostgreSQL? | Started with SQLite; moved for concurrency, transactions, cascading deletion and JSONB. |
| Why FastAPI / React / SwiftUI? | Async + validation + streaming in Python; React for the phone web app; SwiftUI for native audio and camera. |
| HTTPS on a LAN? | Browsers require it for camera and microphone; it also encrypts frames. |
| Pairing? | A one-time 6-digit code shown on the laptop → HttpOnly cookie + CSRF; lockout after 5 wrong codes. |
| Connection lost? | Retries for about 20 s and says so, then stops; old frames are never reused. |
| Privacy? | Local only, faces blurred before anything else, deletion after 15 min, no content in logs. |
| GPU memory? | Qwen first and always fully on the GPU; Whisper adapts; everything else on the CPU. |
| How evaluated? | Real backend and models; public datasets and synthetic voices/videos; same harness before and after. |

## 9. Limitations to admit (do not hide these)

1. No metric distance; no stairs, curbs or drop-offs.
2. About 4% of hard faces not fully covered; some false blurs (fans, round objects).
3. Lebanese transcription with Whisper Base is loose; evaluated with synthetic voices, not real speakers.
4. Qwen can hallucinate; the prompts are not a verified safety filter.
5. The iPhone Safari audio fix and this branch's native Swift changes are not yet verified on a device.
6. Transport is sampled JPEG over HTTPS, not WebRTC/RTSP/HLS.
7. Arabic OCR digits are weak, and a misread number can be quoted.
8. The hardware is at its limit: CPU ~96% and little free RAM in full sessions; battery power slows answers ~10×.
9. Most results are on public or synthetic material; physical user testing is limited.
