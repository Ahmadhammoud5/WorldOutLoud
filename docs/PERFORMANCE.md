# Real-time performance: measurements and optimisations (2026-11-15)

Laptop: i7-12650H (10 cores / 16 threads), RTX 3060 Laptop 6 GB, 16 GB RAM, Windows 11.

All numbers below come from the real FastAPI backend, the real models and
PostgreSQL (disposable schema). The browser numbers also use the real React
dashboard in Chrome.

**Inputs** are the repeatable videos under ignored `data/audit/video`:
- `obstacle-scenario.y4m` (COCO scenes);
- `privacy-faces.y4m` (WIDER faces, 12 scenes);
- `couch-hold.y4m`.

**Before** is the previous upgraded version (privacy, v3 awareness and event
memory). It was measured on the same videos: earlier in the same session for
browser runs, or back to back via `--sequential` for the pipeline benchmark.
"Median / p95 / worst" are given where measured.

## 1. Where the time went (diagnosis)

| Stage | Measured | Finding |
| --- | --- | --- |
| Browser frame pacing | 500 ms wait *after* each upload finished | The real interval was 500 ms plus processing: **1.05–1.5 frames/s**. |
| Object detection (YOLO26n, CPU) | 34–47 ms | |
| Face detection (YuNet, 960 px) | 43–77 ms | |
| Pose (YOLO26n-pose) | 40–44 ms | |
| These three, run **one after another** | 87 ms median (quiet machine) | Independent models, run serially. |
| Face masking + JPEG encode | 1–6 ms | |
| Memory storage (selection, PostgreSQL insert, pruning) | 11–28 ms median, rare spikes to 0.5 s | Spikes happen while OCR runs in the background. |
| Awareness (motion, tracking, decisions) | 2–4 ms | |
| First frame after start | **2.4 s** | Cold model first call stalled the first warnings. |
| Whisper Base on CPU | 1.1–1.4 s per question | The largest question stage. |
| Whisper Small (Arabic) on CPU | 2–3.5 s | |
| Qwen3-VL, warm | 0.3–1.2 s | Image size barely matters: 1.22 s at 1280 px vs 1.09 s at 640 px. |
| Qwen3-VL, cold (unloaded after 5 min idle) | 6–9 s | `keep_alive` was 5 min. |
| Piper first sentence per language | 3.4–5.9 s (warm 0.13–0.19 s) | Already warmed at session start for warnings. |
| French/Arabic answer synthesis | ran **on the frame worker** | Frames and warnings paused while an answer was synthesised. |
| End of speech | 1.0 s of silence | |
| Idle laptop GPU | first transcription after 15 s idle 0.31–0.36 s vs 0.08 s | GPU clock ramp. |

Thread settings were not the problem. Fewer PyTorch/OpenCV threads made frames
slower (4 threads: 76 ms vs 59 ms in parallel). Whisper under frame load stayed
at 0.19 s median with either setting. `WOL_TORCH_THREADS` is available but not
set.

## 2. Optimisations (with trade-offs)

1. **Parallel fast path.**
   - **What:** object detection, YuNet and pose run concurrently on a 3-thread
     pool. They are independent and release the GIL. Masking then uses their
     results.
   - **Measured:** identical masks (unit test).
   - **Fail closed:** a face or pose error in the pool still means the frame is
     not stored or exposed (unit test).
   - **Trade-off:** higher momentary CPU use (36–39% vs 26–28% of the machine).
2. **Browser pacing from sample start**, plus **400 ms sampling** while alerts
   are on.
   - **Backlog:** still only one upload in flight. After a busy or failed
     sample, the full interval applies, so a busy server is not hammered.
   - **Trade-off:** more frames, so more CPU, but the server has headroom
     (~80 ms per frame).
3. **Model warm-up at worker start** (one dummy frame). This removes the 2.4 s
   first-frame stall.
4. **Faster decoding.** OpenCV decoding, with PIL only when a JPEG carries an
   EXIF rotation (phones).
5. **Whisper on the RTX 3060.**
   - **How:** CTranslate2 with the CUDA 12 cuBLAS that Ollama already installs.
     No download.
   - **Weights:** int8 weights, compute in float16. The transcript was
     identical to the CPU's in the test.
   - **Fallback:** to the same model on CPU on any GPU error, reported per
     answer (`speech_device`).
   - **Memory:** +250 MB VRAM for Base, about 5.1 GB total with Small next to
     Qwen.
   - **Arabic Small** now checks free VRAM (≥ 900 MB) instead of Windows commit
     headroom when it runs on the GPU.
6. **Warm-ups.**
   - Whisper (the Arabic model for Arabic) and Qwen are warmed when Live starts
     and on a language change. The newest requested language wins when several
     warm-ups overlap.
   - Qwen `keep_alive` is 30 min.
   - When speech *starts*, the browser sends `POST /sessions/{id}/prepare`. The
     server runs Whisper on 0.5 s of silence to wake the GPU. No audio is sent.
7. **Shorter end-of-speech wait:** 1.0 s → 0.8 s of silence.
   **Trade-off:** a pause longer than 0.8 s ends the question. 0.8 s is a common
   setting; raise `endSilenceMs` in `voiceActivity.ts` if people are cut off.
8. **Piper synthesis off the frame worker.** The worker only authorises and
   looks up the stored or server text. Synthesis runs on its own thread with a
   lock. Access is re-checked afterwards.
9. **Reuse.** Already in place: same-frame detections for stored frames, and
   YuNet at 960 px (94.8% vs 94.9% coverage at webcam scale).

**Not done, and why:**
- **YuNet at 640 px:** saves 22 ms, but YuNet is no longer the slowest parallel
  job (pose is), and it would risk small faces.
- **Face tracking or reusing face boxes across frames:** it cannot cover newly
  appearing faces, and is not needed at this speed.
- **Smaller Qwen images:** saves about 0.1 s, at a small cost to answer quality.
- **ONNX/OpenVINO conversion of YOLO:** needs new packages; the remaining gain is
  not needed for the targets.
- **YOLO models on the GPU:** CPU-only PyTorch is installed, and CUDA PyTorch is
  a 2.5 GB download. Frames are already about 70–130 ms.

## 3. Before / after

| Metric | Before | After |
| --- | --- | --- |
| Server time per frame, obstacle video (median / p95 / worst) | 127 / 149 / 220 ms | **80 / 103 / 188 ms** |
| Server time per frame, face-heavy privacy video | 238 / 341 / 893 ms | **125 / 171 / 612 ms** |
| First frame after start | 2.4 s stall | **~0.2 s** |
| Real browser frame rate, obstacle video | 1.53 /s (653 ms interval) | **2.47 /s** (405 ms) |
| Real browser frame rate, privacy video | 1.05 /s (954 ms) | **2.48 /s** (404 ms) |
| Browser round trip per frame (median / worst), obstacle video | 144 / 2,637 ms | **85 / 188 ms** |
| Browser round trip, privacy video | 430 / 2,568 ms (17 slow) | **167 / 774 ms** (1 slow) |
| Warning: chair after "restored" in the scenario video | 0.67 s | **0.41 s** |
| Privacy processing (face + pose + mask) | 67–137 ms after detection | runs inside the 58–71 ms parallel model step; masking 1–6 ms |
| Spoken question: Whisper (English, real browser) | 1.11 s (CPU) | **0.07 s** (GPU, warm) |
| Spoken question: Whisper Arabic Small | 2–3.5 s (CPU) | **0.15 s** (GPU) |
| Spoken question: server request (English) | 1.6 s; 3.4 s on a cold first question | **0.59 s** (fr 0.54, ar 0.54) |
| End of speech → answer starts playing (en) | ≈ 1.0 s silence + 1.6–3.4 s | **≈ 0.8 s + 0.6 s** |
| Qwen after > 5 min idle | 6–9 s reload | warm (30 min keep-alive, warm-up at start) |
| Backend process CPU / RAM (pipeline benchmark) | 26–28% of machine / 0.5–1.25 GB | 25–39% / 0.55–1.29 GB |
| GPU memory | Qwen 4.66 GB | +0.25 GB Whisper Base (Small: 5.13 GB total) |
| Face redaction, end to end (≥ 32 px instances in saved bytes) | 64/66 | **63/65** (same single heavily occluded face) |
| False "person" / false "getting closer" (10-scenario benchmark) | 0 / 0 | **0 / 0** |
| Memory retrieval (13 questions × 3 languages, same tool) | 37/39 | **36/39**; held-out phrasings 20/23 (was 18–19/23) |

**On the memory row.** The Arabic OCR read different frames this run (timing
changed), and "٢٠٦" became "٦". Arabic tuned questions scored 10/13 (12/13
before). English and French were 13/13 each.

An exact-word ranking bonus was added after seeing this run. It is principled
(exact OCR words come before similarity, as specified), but it was added post
hoc, as noted in `VISUAL_MEMORY.md`.

**Not measured:**
- the real camera: the C270 was unplugged and the integrated camera
  unavailable;
- audible playback timing on your speakers;
- the iPhone.

## 4. How to see it yourself

Dashboard → Diagnostics → **Frame timing**: server milliseconds per stage, and
the browser round trip.

Under each answer, a thumbnail of the **exact frame** used, with its frame
number, capture time and age.

Tools:
- `python -m tools.integration.benchmark_pipeline --video data/audit/video/obstacle-scenario.y4m [--sequential]`
- `verify_local --monitor-seconds 45 --fake-video <absolute path>`

## 5. Smooth preview, storage and upload size (2026-11-15, night)

The three paths are now independent:

| Path | What it does |
| --- | --- |
| **A. Preview** | Drawn on the device at camera rate. Masked per frame by BlazeFace plus the server's regions (PRIVACY.md §7). |
| **B. Awareness** | The newest frame, about 2.5 analyses/s, one in flight. |
| **C. Memory** | Selection on the live path; OCR and saving in the background (VISUAL_MEMORY.md §7). |

Before / after (real Chrome and backend, synthetic videos):

| Metric | Before | After |
| --- | --- | --- |
| Supervisor preview frame rate | ≈ 2.5 fps (server frames) | **19–20 fps** on-device masked (30 fps camera; BlazeFace 17–21 ms) |
| AI analysis rate | 2.5–2.6 /s | 2.6 /s (unchanged while the preview runs) |
| Server time per frame, obstacle video (median / p95 / worst) | 80 / 103 / 188 ms | **69 / 79 / 155 ms** |
| Server time per frame, privacy video | 125 / 171 / 612 ms | **118 / 158 / 582 ms** |
| Memory step on the live path (worst) | 41 ms / 528 ms (obstacle / privacy video) | **15 / 160 ms** |
| Images saved, 10-minute walk | 567 (≈ 111 MiB) | **71–77 (≈ 7 MB)** |
| Process RAM / GPU memory | 0.55–1.29 GB / 4.9–5.1 GB | 0.56–1.29 GB / 5.05 GB |

The first browser attempt detected faces on every screen refresh (60 Hz). That
starved the camera sampler: analysis fell to 0.8 /s and the preview switched
itself off. It now runs once per new camera frame
(`requestVideoFrameCallback`), and detection may use at most half the main
thread.

## 6. Upload size for the iPhone app (recommendation for Karim, not changed in Swift)

Today the app captures `.high` (1920×1080), JPEG quality 0.8, at most 1 frame/s.

`tools/integration/evaluate_capture_settings.py` measured the same frames at
several sizes:
- **Material:** Commons door photos with rendered signs at about 1–2 m (26% of
  the frame width) and about 3 m (12%), plus COCO scenes for detection.
- **Reference:** 1920 px at JPEG quality 95.

| Upload | Mean JPEG | Detection F1 vs reference | Near signs read | Far signs read |
| --- | --- | --- | --- | --- |
| 1920 px q95 | 565 KiB | 1.00 | 6/6 | 4/6 |
| 1920 px q85 (≈ current app) | 315 KiB | 0.94 | 6/6 | 4/6 |
| **1280 px q75** | **122 KiB** | 0.92 | 6/6 | **6/6** |
| 960 px q75 | 79 KiB | 0.90 | 6/6 | 5/6 |
| 640 px q75 | 42 KiB | 0.89 | 6/6 | 4/6 |

**Recommendation:** 1280×720 frames at JPEG quality 0.75 (`.hd1280x720` preset, or
scaling in `CoreImageJPEGEncoder`).
- That is 60% less upload than today and reads distant signs better. The OCR
  shrinks very large frames internally.
- YOLO detects at 640 px anyway.
- Keep `AVCaptureVideoDataOutput`, the 1-in-flight transport and upright pixels.
  The backend applies EXIF rotation only when present.
- HEIF/HEVC is not recommended: the contract is JPEG multipart, and decoding HEIF
  on the server needs an extra library.

Not tested on a device (no Xcode / iPhone here).

## 7. Slow spoken replies: diagnosis and fixes (2026-11-15, late)

**Setup.** Real Chrome with the GPU enabled (as on the user's PC), the real
backend, Whisper, Qwen3-VL 4B (Ollama) and Piper, and an isolated PostgreSQL
schema. Hands-free questions come from synthetic microphone files: the consented
English recording, and Piper French/Arabic. Physical microphone and camera were
not used; the C270 was unavailable.

The app now measures every stage itself (Diagnostics → **"Last spoken reply"**
and **"Models (GPU / CPU)"**): end-of-speech wait, camera-upload wait, request
time (with server time), answer-to-audio (with any wait behind an obstacle
warning), and the perceived wait from the end of speech to the first sound.

**Root causes found (measured):**

1. **Qwen loaded partly on the CPU.** Ollama decides at load time how many
   layers fit in the 6 GB card. When Whisper (GPU) and the browser's GPU work
   already held memory, Qwen loaded 22% on the CPU, and an answer took
   **15.3 s instead of 1.07 s**. The 30-minute keep-alive kept the bad split.
   - **Fix:** `gpu_budget.py`. At Start Live, Qwen is loaded first; Whisper uses
     the GPU only with at least 600 MB free. Before each question, a split Qwen
     is reloaded, and if needed Whisper moves to the CPU.
   - **Result:** in every run since, Qwen was 100% on the GPU (`runtime`,
     `vision_gpu_fraction`).
2. **Every Arabic question unloaded and reloaded Whisper Base** after checking
   whether Small fit (an `nvidia-smi` call). This added **about 1 s** per Arabic
   question.
   - **Fix:** free video memory is checked before unloading, and the
     "Small does not fit" decision is kept for 30 s.
3. **CPU contention.** Total CPU sat at about 95% during live sessions. The
   background OCR process alone used about 30% of all 16 threads in a scene that
   kept changing; the main backend used about 21%. Qwen answers then had
   outliers of 3–4 s.
   - **Fix:** the OCR subprocess runs at below-normal priority (Windows). It
     still uses idle CPU; nothing is skipped.
4. **Waiting behind warnings (by design).** An answer waits while an obstacle
   warning is being spoken (warnings outrank answers): 2.5–4.0 s in the faces
   video. This wait is now shown separately and is not a defect.

**Not the cause:**
- **Browser MediaPipe:** under 4% of the CPU; its preview step is capped at half
  of the page's main thread.
- **Whisper:** on the GPU it took 0.1–0.4 s and no CPU fallback happened.
- **Queues:** never two questions at once.
- **The database.**

**Results** ("perceived" = end of speech → first sound; it includes the
listener's fixed 0.8 s end-of-speech silence):

| Scenario | Request (upload + server) | Whisper | Qwen | Answer → audio | Perceived |
| --- | --- | --- | --- | --- | --- |
| A. Voice, camera preview hidden (en) | 2.0 s | 0.14–0.30 s | 1.5–1.6 s | 0.4 s | 3.4 s |
| B. Preview on, en | 2.0–2.3 s | 0.2–0.3 s | 1.5–1.9 s | 0.06–0.2 s | 2.8–3.3 s |
| B. Preview on, fr (Piper) | 1.55 s median (p95 1.63) | 0.1–0.23 s | 1.2–1.35 s | 0.16 s (Piper) | 2.5 s median (p95 2.7) |
| B. Preview on, ar (Base*, Piper), before fix 2 | 2.47 s median (p95 2.9) | 0.9–1.2 s | 1.25–1.6 s | 0.7 s (Piper) | 4.0 s median (p95 4.7) |
| C. Faces and objects video (en) | 2.0–2.1 s | 0.29–0.32 s | 1.6–1.7 s | 0.05 s | 2.9–3.1 s |
| D. 10 min, faces video, before fix 3 (21 questions) | 2.02 / 4.54 / 4.66 s | 0.33 / 0.40 s | 1.56 / 4.07 / 4.12 s | 0.07 s median | 3.0 / 5.8 / 9.5 s |
| D. 10 min, after fix 3 (17 questions) | 2.06 / **2.70** / 4.84 s | 0.33 / 0.38 s | 1.59 / **2.33** / 3.81 s | 0.07 s median (3 waits behind warnings) | 3.3 / 5.7 / 6.8 s (without warning waits 3.1 / 5.4 / 5.7) |

D rows give median / p95 / worst.

\* Arabic used Whisper Base because Small did not fit next to a fully-GPU Qwen
and GPU Chrome; this is reported to the user ("Heard by…"). After fix 2,
Arabic transcription should cost about the same as French; it was measured in
unit tests only, because the rerun's synthetic camera failed to start.

**10-minute session:**
- All questions succeeded, never two at once, no reload or unload of Qwen.
- Video memory was flat at 4.97–5.39 GB (no leak).
- Median latency in the first and last third was 2.1 and 1.8 s: no drift.
- Preview 13–28 fps; AI analysis 2.4–2.6 /s.

**The 1.4 s target is not reached:**
- **Floor:** 0.8 s end-of-speech silence + about 0.3 s Whisper + about 1.3 s Qwen
  ≈ 2.4 s before any network, TTS or browser time.
- **Reaching 1.4 s would need** a shorter end-of-speech silence (risks cutting
  questions), a smaller or quantized vision model, or fewer image tokens. All
  three lower accuracy, so none was done without a decision.
- **Cold start:** the first question of one run took 25 s (Qwen 17 s) during
  start-up, and could not be reproduced in later runs (2.0 s). This should be
  watched on the physical setup.

**Tools:**
- `verify_local --browser --browser-only --speech-sequence en,fr,ar`, with these
  environment options:
  - `WOL_BROWSER_GPU=1`: real-GPU Chrome;
  - `WOL_HF_HIDE_PREVIEW=1`;
  - `WOL_HF_VIDEO=<file>`: camera file;
  - `WOL_HF_ANSWERS` / `WOL_HF_SECONDS`: long sessions;
  - `WOL_HF_LENIENT=1`: report instead of assert.
- **Each answer records:** server stage times, Whisper device and Qwen GPU share
  (no transcript text).
