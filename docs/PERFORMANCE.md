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

## 8. Spoken replies: where the time really goes, and what changed (2026-11-22)

**Setup.** Same laptop. Real backend with the full system: YOLO26n, YuNet + pose privacy,
PaddleOCR, PostgreSQL (disposable schema), Whisper on the GPU, Qwen3-VL 4B (Ollama), Piper.
Real Chrome on the GPU with its synthetic camera and a synthetic microphone file (the
consented English recording, Piper French/Arabic questions, or a Windows-voice question).
**Before** is the committed version (`1d54c8d`) run from an export of that commit with the
same harness, models and machine. No physical microphone, speaker or camera was used.

### 8.1 Battery power (found first)

At the start of the session the laptop was on battery. Qwen generated about **4.5 tokens/s**
and a new camera frame took about **11 s** to encode; answers took 3–27 s. On mains power the
same calls took 0.2–2.3 s. The app now reports the power source (`GET /runtime` →
`power`, Diagnostics → Power) and says once per session: "Your computer is running on
battery, so my answers may be slow. Plug in the charger for faster answers."

### 8.2 Root cause on mains power: encoding each new frame

`tools/integration/profile_vlm.py` and the new per-answer `vision_breakdown` (Ollama's own
stage timings) show:

| Measurement | Result |
| --- | --- |
| Qwen prefill for a **new** camera frame | **1.6–2.0 s** (warm or idle GPU alike) |
| Same frame already seen by Ollama | 0.03–0.12 s (Ollama caches image encodings) |
| Image width 640 / 960 / 1280 px | same ~1,500 prompt tokens: Ollama normalises the size, so smaller uploads do not help |
| Generation, short answer (8–12 tokens) | 0.2–0.4 s; long Arabic answer (24–37 tokens) 0.8–1.3 s |
| Whisper on the GPU | 0.13–0.4 s (Arabic Small 0.4–0.9 s) |
| CPU load from the frame pipeline | not the cause: Qwen was as fast under a 16-process CPU load |

Every spoken question carries a brand-new frame, so 1.6–2.0 s of every answer was image
encoding. Earlier documents' "1.07 s" figures were measured on frames Ollama had already seen.

### 8.3 Changes

1. **Pre-encode the view when the user pauses.** The voice detector reports the first
   240 ms of silence inside a real question. The browser calls `POST /sessions/{id}/prefetch`;
   the server pins the newest privacy-checked frame and lets Qwen encode it while the
   end-of-speech wait (0.8 s), upload and Whisper run. The answer uses that frame while it is
   within the existing 3 s freshness limit (`evidence_prepared: true`). One pre-encode at a
   time. Measured: prefill per answer 1.7–1.9 s → **0.19–0.41 s**. Because the pre-encode
   starts only ~0.9 s before Qwen is called, the question still waits ~0.8–1.3 s for it; the
   net Qwen time fell from 2.3–2.8 s to 1.3–2.1 s.
2. **Streamed sentences** (`stream=true`, NDJSON). Each sentence is spoken as soon as it is
   generated and has passed the safety guard. This matters for descriptions (3 sentences);
   for one-sentence answers the first sentence is the whole answer.
3. **Piper audio delivered with the answer** for French/Arabic (no separate `/speech`
   request): answer-to-sound 0.40 s → 0.07 s (fr), 0.88 s → 0.07 s (ar).
4. **No wait for the in-flight camera upload** before sending a question (the server already
   serializes them): 0.02–0.6 s removed.
5. **Audio priority** (`OBSTACLE_AWARENESS.md` §8): an ordinary warning no longer delays an
   answer by more than one sentence, and obsolete warnings (> 4 s) are dropped.

**Not done, and why:**
- **Pre-encoding at the start of speech** would hide the whole 1.6–2.0 s, but the answer
  would then describe the view from when the user *started* asking (up to ~2.8 s old). Kept
  for a decision.
- **A shorter end-of-speech wait** (0.8 s) risks cutting people off; unchanged.
- **A smaller vision model**: not benchmarked this session (`AI_MODELS_AND_COMPARISONS.md`).
- **Barge-in** (talking over the app): not safe with laptop speakers without echo testing;
  Alt+S / Stop speaking instead.

### 8.4 Before / after (perceived = end of speech → first sound, includes the 0.8 s end wait)

Medians per question; "server" = upload + transcription + selection + Qwen as reported by
the server. Small samples (n in brackets); synthetic microphone and camera.

| Run | Perceived | Server | Qwen | Answer → sound |
| --- | --- | --- | --- | --- |
| fr, before (n=9) | 3.76 s (max 4.15) | 2.42 s | 2.0–2.5 s | 0.40 s |
| fr, after (n=10) | **3.58 s** (max 3.71) | **2.28 s** | 1.3–2.1 s | **0.07 s** |
| ar, before (n=6) | 7.76 s (max 10.9) | 5.12 s | 2.1–6.8 s | 0.88 s |
| ar, after (n=5) | **5.29 s** (max 13.3*) | **3.21 s** | 2.0–3.2 s | **0.07 s** |
| en recording, before (n=2) | 5.35 s | 3.95 s | 2.7–3.4 s | 0.33 s |
| en recording, after (n=2) | 6.67 s (one 10.1 s*) | 6.16 s | 2.2 / 9.2 s* | −0.6 s (first sentence before the answer was complete) |
| en "Describe…", before (n=2) | 4.67 s | 3.25 s | 2.6–3.2 s | 0.28 s |
| en "Describe…", **faces video with many warnings**, before, 4 min (n=4) | 6.36 s (max 8.08) | 3.44 s | 1.7–4.2 s | 1.37 s (max 3.4) |
| same, **after** (n=8) | **3.33 s** (max 4.15) | **2.05 s** | first sentence released at 1.6 s | **0.44 s** (max 1.7) |
| 10-minute session, after, faces video, "Describe…" (21 answers; warnings still ahead of answers) | 5.72 s (max 9.5) | 2.23 s (p95 5.5) | prefill 0.41 s median | 0.88 s (max 4.5) → led to "answers before ordinary warnings" |

In 4 minutes the committed version answered 4 description questions and the new one 8.

**10-minute session (after; 22 questions, 21 answered, one honest "no fresh view" 404):**
- never two questions at once; Qwen 100% on the GPU; all 21 answers streamed (median 2
  sentences, 24 words) and used the pre-encoded view;
- server median 2.91 s in the first third and 2.02 s in the last: no drift;
- GPU memory flat at 5.23 GB (max 5.30 GB) from first to last third; backend processes
  1.77 → 1.40 GB; Chrome 1.9 GB;
- whole-machine CPU median 96% (p95 100%), as before; free RAM median 1.2 GB, minimum
  0.34 GB (16 GB laptop: memory is the tightest resource);
- preview 5 fps in this run because the test video is 5 fps; AI analysis 2.6/s.

**Preview and analysis rate (mask-audit video, 30 fps):** preview median 12–14 fps in today's
three runs (19 fps on 2026-11-15), AI analysis 2.4/s. The server detector took 139 ms per
frame instead of the usual 30–80 ms in these runs, after more than an hour of continuous load
(GPU 74 °C at idle): thermal throttling is the likely cause. The preview code was not changed.

\* Cold outliers: the slow Arabic question coincided with Whisper Small loading on the GPU
after the language switch (Qwen generated at 7 tokens/s meanwhile); the slow English one
waited 7.7 s for its first token with no reload reported. They are included in the maxima.

The earlier 2.5–3.3 s figures (§7) were measured with the consented English recording on a
different day; today's "before" runs of the same commit were slower (3.8–7.8 s), so only the
same-day comparisons above are like-for-like.

## 9. Hazard warnings and automatic sign memory: cost and latency (2026-11-22, round 2)

| What | Measured | How |
| --- | --- | --- |
| Object enters view → warning spoken | **≈ 0.5–0.6 s** (two confirming frames 0.4 s apart + 215 ms median upload and analysis) | real Chrome + backend, prerecorded scenario video, camera declared forward |
| Server detector (YOLO26n, CPU) | 196 ms median per analysed frame | same run |
| Looming warning before contact (synthetic approach, 0.75 m/s) | spoken at a true **2.0 s** before contact (estimate 2.1–2.2 s) | `evaluate_hazards.py`, 7/7 door and wall approaches |
| YOLOE-26n prompt-free (only when needed) | 0 runs per ordinary frame; one shared pass when the view looms or a bag might be "on the floor" (≈ 160–220 ms CPU). 48 checks in the whole benchmark | conditional inference |
| Answer to "What's in front of me?" (Qwen3-VL, new view) | 0.8–2.1 s | real Qwen + YOLO26n, production prompt, 5 photos × 2 runs |
| Follow-up "What color is it?" (same view) | **0.3–0.5 s** (the view is already encoded) | same |
| Memory ingest per frame with OCR running | 234–239 ms median, 289–324 ms p95 | 10-minute walk, en/fr/ar run alone |

**Hands-free run in this session (all components: privacy, YOLO26n, OCR, Whisper, Qwen,
speech, PostgreSQL; "What's in front of me?" / "What color is it?" alternating, couch video):**
perceived wait 5.0 s median (max 5.5 s, n = 3), of which Qwen 0.73–1.09 s and **Whisper 3.0–3.3 s
on the CPU**. Whisper fell back to the CPU because the user's own WorldOutLoud server (started
earlier, still running) held GPU memory: free video memory was below Whisper's 600 MB threshold.
This is the designed fallback, but the run is **not comparable** with §8.4 (Whisper on the GPU:
3.3–3.6 s perceived median in English and French). Re-measure with a single server running.

**Memory ingest** is higher than the 142–154 ms of §6 (2026-11-15). The new re-reads of
unreadable text add 23–27 OCR runs per 10 minutes, and the laptop was hot after hours of
benchmarks; the two were not separated.

Warnings and answers share the audio channel by priority (`speechArbiter.ts`, §8): hazards are
high priority and may interrupt an answer; the new 3 s gap between new named warnings reduces
the number of interruptions (14 instead of 34 warnings while panning across the same rooms).

## Update 2026-11-23: phone browser load

Phone-emulation profiles of the web app's own work (main thread busy 52.6% → 38.0%, Low Power Mode
14.9%), the preview and camera rate caps, and the Low Power Mode setting are in
[IPHONE_TEST_IMPROVEMENTS.md](IPHONE_TEST_IMPROVEMENTS.md) §5. Median server analysis per frame rose from
103 to 115 ms with the whole-view expansion estimate (§1).
