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
- **A smaller vision model**: not benchmarked this session (`AI_MODELS_AND_COMPARISONS.md` (archived: `git show d9fafab:docs/AI_MODELS_AND_COMPARISONS.md`)).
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
IPHONE_TEST_IMPROVEMENTS.md (archived: `git show ffd3a9b:docs/IPHONE_TEST_IMPROVEMENTS.md`) §5. Median server analysis per frame rose from
103 to 115 ms with the whole-view expansion estimate (§1).

## 10. Spoken questions from the native iPhone app: why some were slow, and what changed (2026-11-26)

**Setup.** Same laptop, mains power, Ollama `qwen3-vl:4b-instruct`, Whisper on the GPU, full backend (YOLO26n,
privacy, OCR, PostgreSQL). `tools/integration/benchmark_spoken_latency.py` replays the **native app's** timeline
in real time with its real requests: frames every 0.4 s at 960 px (sensor noise and hand shake per frame, so no
two uploads are identical — identical bytes let Ollama's image cache hide the encoding cost), `/prepare` at speech
start, `/prefetch` at pauses, the 1.0 s end-of-speech silence, then the streamed `/assistant/ask` with
`speech=local`. 11 questions in English, French and Arabic (spoken by Windows/Piper voices, with real pauses),
each about a new COCO scene except one follow-up; 2–3 rounds. "First sentence" = end of the user's speech → the
first answer sentence on the phone; iOS speech starts ~0.1–0.3 s later (not measurable here).

**Root cause of the slow answers.** The answers fell into two groups (before, n = 22):

| Pre-encoded view used | n | First sentence | Qwen prefill |
| --- | --- | --- | --- |
| yes | 15 | 1.6–2.2 s | 0.12–0.24 s |
| no | 7 | 2.7–3.0 s | 1.0–1.15 s |

Six of the seven misses were questions with a pause early on ("Hey, … can you tell me what is in front of me
right now?", "Dis-moi, …", "لو سمحت، …", "Okay, so … is there a chair …"). The native voice detector reported only
the **first** pause of an utterance (`NativeVoiceActivity` never re-armed it; the web detector does). The view it
pinned was more than 3 s old when the question arrived, so it was not used and Qwen encoded a new frame (+0.8–1.2 s).
The seventh was a single-phrase Arabic question; why its pin was not used was not recorded (the `evidence_pin`
diagnostic was added afterwards).

**Changes.**
1. iOS: the pause event is re-armed when speech resumes (web parity), at most one `/prefetch` per second.
2. Server: a `/prefetch` that arrives while an earlier view is still being encoded re-pins the newest view as soon
   as that encode ends (Ollama encodes one image at a time). Never after the question has reached the worker, so a
   question never waits behind an encode it will not use. New diagnostic `evidence_pin`.
3. iOS: the question is sent as soon as the recorder has finished its file, not at the next 200 ms monitor tick.
4. iOS speech (answers stream sentence by sentence): the audio session is no longer torn down and reconfigured
   between sentences — it lingers 0.4 s for the next one and yields at once to the microphone or a warning tone.
   The server's sentence splitter no longer cuts after "Dr.", "No.", "M.", "e.g.", initials or inside a quoted sign.

Nothing was shortened: same prompt, model, image size, token limits, end-of-speech silence and freshness rule.

**Before / after** (first sentence after end of speech; same harness, machine and questions):

| Run | n | Median | p90 | Max | Pre-encoded view used |
| --- | --- | --- | --- | --- | --- |
| Before (committed code) | 22 | 1.97 s | 2.75 s | 3.02 s | 15/22 |
| — questions with an early pause | 8 | 2.68 s | 2.84 s | 3.02 s | 2/8 |
| After, all changes (incl. face blur) | 33 | **1.83 s** | **2.16 s** | **2.29 s** | **33/33** |
| — questions with an early pause | 12 | **1.84 s** | 2.00 s | 2.16 s | 12/12 |

Stages after (median / p90 / max): Whisper 0.26 / 0.36 / 0.58 s; Qwen prefill 0.19 / 0.23 / 0.25 s (before
0.22 / 1.08 / 1.15); Qwen first token 0.28 / 0.51 / 0.66 s; Qwen total 0.50 / 0.81 / 0.98 s (before 0.63 / 1.52 /
1.63); server total 0.81 / 1.13 / 1.26 s (before 0.93 / 1.72 / 1.91). Includes the 1.0 s end-of-speech wait and
~0.02 s for the recorder to finish (before: ~0.1 s average for the monitor tick). Frame round trip 122 → 120 ms.

**Other causes checked.**
- *Language switch, question 0.5 s later* (`--switch-test 4`, en ↔ ar): Whisper Base ↔ Arabic Small is swapped
  inside the switch request (2.3–4.5 s while the app says "Changing language…"); no question loaded a model
  itself (Whisper 0.23–0.80 s, at most 0.44 s waiting for the warm-up). One earlier run had a 9.1 s Arabic
  transcription followed by a 3.7 s prefill; it did not reproduce in 3 later runs (likely the Small model read
  from disk under RAM pressure — free RAM was 2.6 GB). Watch Diagnostics → "Last spoken reply".
- *First minute after Start Live:* one after-run had first-round answers of 2.3–3.7 s with the view pre-encoded
  (slower generation while start-up warm-ups, OCR and the detector load the machine); the final run did not.
- *Piper* is not on the iPhone path when an iOS voice exists. Measured here: 0.12–0.20 s per sentence warm,
  2.3–3.1 s for the first sentence after a French ↔ Arabic change (one Piper voice is loaded at a time).
- Not the cause in these runs: GPU split (Qwen 100% on the GPU for every question) or a CPU fallback of Whisper
  (always on the GPU).

**Remaining bottlenecks.** The 1.0 s end-of-speech silence (unchanged: shorter cuts people off), Whisper
0.2–0.6 s, and Qwen generation for long descriptions. Not measured: Wi-Fi upload from a real iPhone, the iOS
voice start time, a physical camera.

**Run it:** start a backend with a throwaway key (`WOL_TEST_KEY`, port 8453, same environment as
`start-worldoutloud.ps1`), then
`python -m tools.integration.benchmark_spoken_latency --rounds 3 --pause-policy every --tick 0.02 --label after`
(`--pause-policy first --tick 0.1` reproduces the old app). Results: ignored `data/audit/latency/`.

## 11. Arabic questions answered in English, and the natural voice (2026-11-26, later)

**Root cause (measured).** With *Detect my spoken language automatically* on (no `language_hint`), the answer
language was Whisper's own pick among ~99 languages. `tools/integration/evaluate_language_id.py` (Whisper Base, 10
short Lebanese questions spoken by Piper's Arabic voice, 24 FLEURS Arabic clips, 12 English/French questions):
Whisper detected **3/10 Lebanese questions as Latin, Spanish or Portuguese** — "شو في قدامي؟" became Latin "She offered
pedami." For such a language there was no Arabic directive, no per-sentence check and no correction (they exist only
for en/fr/ar), so Qwen answered in English and the English sentences were spoken. With Arabic selected and automatic
detection off, answers were already Arabic (80/80 earlier, `arabic-consistency-*`).

**Fix.**
1. Automatic mode (`backend/speech/transcriber.py` `choose_language`, opt-in via `allowed=`): only en/fr/ar; text in
   Arabic letters means Arabic; otherwise Whisper's probabilities for the three, with the session's selected language
   weighted 3x as a tie-breaker. When the choice differs from Whisper's, the audio is transcribed once more in it.
   Measured: Lebanese 10/10 with Arabic selected (7/10 before), FLEURS 24/24, English 8/8, French 4/4 (unchanged).
2. The answer language can no longer be anything but en/fr/ar (`EvidenceVision.answer`): otherwise the selected
   session language applies, so the directive, the per-sentence check and the text-only rewrite always run.
3. The Arabic directive asks for simple, natural spoken Arabic, Lebanese when the question is Lebanese.
   Real Qwen, 40 answers (`evaluate_arabic_consistency --label dialect`): **40/40 Arabic throughout, 0 non-Arabic
   sentences released to speech**, English bottle/door text quoted exactly; median 0.55 s (0.77 s before).

**End to end** (`tools/integration/check_language_voice_e2e.py`, real backend and models; every returned WAV is
transcribed back by Whisper): **11/11** — Lebanese questions in automatic mode, Arabic selected with a multi-sentence
description, an Arabic question about an English bottle label, EN → AR → EN → AR switching and the remembered label
after switching; text, streamed sentences and audio all in the expected language.

**Natural voice latency** (same run; first sentence after the question reached the server): English with Kokoro
1.44–1.63 s vs 1.56 s with the device voice. Before the background warm-up the first Kokoro answer of a session took
6.1 s (model loading); it is now loaded when a session starts or switches to English/French (~200 MB RAM). Kokoro
inference runs outside the speech lock, so Piper warnings never queue behind an answer sentence.

**Not verified here:** real Lebanese speakers (the Arabic questions were spoken by Piper), audible playback on the
phone, Apple's Arabic voice. Note: "شو مكتوب عالقنينة؟" (present tense) is routed to visual memory by the existing
intent rules; when the label had not been read yet the (Arabic) answer was "I don't remember reading that" —
memory routing was not changed in this task.

## 12. French answered in English; the natural voice for warnings and notices (2026-11-26, later)

**Root cause (French).** In automatic mode the §11 rule weighted the language selected in Settings 3x against
Whisper's own probabilities. With English selected, a moderately confident French detection (e.g. fr 0.45, en
0.25 → 0.75) lost to English, and Qwen answered in English. The flaw was the order of evidence, not French: what the
person actually said could be outvoted by a setting.

**Fix (all three languages, `choose_language`):** Arabic letters → Arabic; a transcript that reads clearly as
French or English (`language.written_language`, the existing function-word check) → that language; a confident
Whisper detection (≥ 0.5) → that language; only then the selected language breaks the tie. The existing directive,
per-sentence check and text-only rewrite then work as before. Measured (`evaluate_language_id`, Whisper Base):
French 14/14 and English 8/8 with English, French or Arabic selected; Lebanese Arabic 10/10 with Arabic selected and
8/10 with English or French selected in automatic mode (Whisper hears those two short clips as Latin/Spanish:
nothing in the audio decides; decoding in each language and comparing log-probabilities fixed only 1 of 2 and was
not kept). End to end (`check_language_voice_e2e --french`, real backend; text, streamed sentences and the Kokoro
audio transcribed back): **10/10** — the reported case (French question, English session, automatic), after
English questions, French selected, a multi-sentence description, EN → FR → AR → FR.

**Natural voice for every server-made phrase.** Before, only answers used Kokoro; obstacle warnings, limited-view
and session notices and the sound test used the browser's voice (Windows SAPI for English) or Piper, and the iPhone
used its own voice for them. Now, with *Natural voice* on (web) or the laptop voice chosen (iPhone), all of them use
Kokoro (English, French); Arabic keeps the device voice or Piper. Warnings stay fast:

* every fixed warning/notice text (110 per language: every object × position, "closer", near/surface warnings,
  notices) is synthesized once and kept on disk (ignored `data/runtime/voice-cache`, 33 MB; no user data —
  `tools/integration/prepare_natural_warnings.py`, or automatically in the background when a session starts);
* a new phrase starts synthesizing the moment the alert is created (enqueued by the frame worker, urgent before any
  background work; background work pauses while the user asks or listens);
* the warning tone still plays at once; the words follow; there is no fallback to the old voice on the web (on the
  iPhone, Apple's voice if the laptop phrase does not arrive within 6 s).

| Alert received → natural audio ready (`check_warning_voice`) | Result |
| --- | --- |
| Cached phrase (every fixed warning after the first session) | **5–7 ms** (en, fr) |
| Brand-new phrase, empty cache, background pre-generation running | 1.64 s (first one); following phrases 7 ms |
| Old server voice (Piper, fr) for comparison | 5 ms cached, 135 ms new, 2.9 s first use |
| Kokoro synthesis of one warning phrase | 0.78–0.83 s median (max 2.3 s); served from disk < 1 ms |
| Frame round trip (approach scenario) | 135–137 ms vs 137 ms without speech; 152 ms only while the one-time pre-generation runs |
| Spoken questions (2 rounds, Kokoro loaded) | first sentence 1.90 s median (1.83 s before), Whisper 0.25 s (0.26), prefill 0.185 s (0.185) |

Not measured here: audible playback in Safari/iPhone, the iOS build.

## 13. Phone camera, mixed languages, detection and distance (2026-11-26, phone test)

**Lebanese answered in English with "understand several languages".** The phone sends no language hint; the session
language (English) was the tie-breaker. Whisper Base heard "شو في قدامي؟" as Latin ("She offered pedami.":
la 0.133, ar 0.131, fr 0.073, en 0.061) and the 3x tie-breaker made English (0.18) win. New step in `choose_language`,
after the Arabic-letter and written-language checks: when Whisper names a language WorldOutLoud does not answer in
and English and French are both below 0.2, the more likely of French and Arabic is chosen, never the session
language. English is excluded because noisy English questions were never named another language; French is (it is
often heard as Spanish/Italian). Measured on the same clips with Whisper Base (`evaluate_language_id` samples, each
with English, French and Arabic as session language; noise added at 10 and 5 dB SNR):

| Decisions correct | Before | After |
| --- | --- | --- |
| Lebanese questions, clean | 26/30 | **30/30** |
| Lebanese, 10 dB / 5 dB noise | 18/30 / 12/30 | **25/30 / 21/30** |
| French questions, clean / 10 dB / 5 dB | 30/30 / 26/30 / 25/30 | **30/30 / 30/30 / 30/30** |
| English questions (clean + noise) | 106/108 | 107/108 |
| FLEURS Arabic read speech | 72/72 | 72/72 |
| **Total** | 315/360 | **345/360** |

End to end on a real backend (`check_language_voice_e2e --mixed`: one English session, no hint, natural voice; text,
streamed sentences and audio transcribed back): **14/14** — AR→EN→AR, FR→EN→AR, EN→FR→AR→FR, four Lebanese in a row;
first sentence 1.47–1.92 s. Questions are synthetic voices (Piper Arabic/French, Windows English), not real people.

**Black phone camera.** Backend measured healthy: the first redacted preview comes with the first or second frame
of a new session (the first frame of a cold server may get "busy" 429, which the app drops), ~90 ms per frame. One
real backend failure mode: a frame more than 2 s ahead / 10 s behind the laptop's clock was rejected (422) and the
app stops the camera; this laptop's Windows clock was never synchronised (`w32tm`: Local CMOS Clock, 1.2 s off).
Now the first frame of a session measures the difference (up to 600 s, `SessionWorker.clock_offset`); later frames
are checked as before. Measured with ±45 s: 12/12 frames and previews (before: every frame 422). Phone-side causes the
backend cannot fix are listed in the 2026-11-26 report (hidden 1-px video element, muted camera track).

**Object detection.** No regression: detection, privacy and awareness code is unchanged since 684e6cb; the 100 hazard
scenarios (`evaluate_hazards`) give exactly the warnings of 2026-11-22. Fast path (YOLO26n + YuNet + pose, 40
COCO frames at 960 px): 61 ms median alone, 75 ms while Kokoro synthesizes (p90 85 → 90 ms), identical 159 boxes.
Alert → natural audio 5–7 ms. RF-DETR Nano was already measured 2.5x slower with more false close-up people (§3.1 of
AI_MODELS_AND_COMPARISONS.md (archived: `git show d9fafab:docs/AI_MODELS_AND_COMPARISONS.md`)); not re-added.

**Distance.** Not announced in metres: no calibrated camera height/field of view or measured ground truth exists.
Time to contact (view expansion) is the validated cue: 26 looming warnings in the scenarios measured 10% median
error (max 22%) against the true time to contact, but on synthetic zoom sequences, and metres would also need the
walking speed. Warnings keep relative wording ("very close", "close ahead", "getting closer").

## 14. Stabilization after the iPhone test (2026-11-27)

**Audio (web).** English/French were silent on the paired iPhone while Arabic worked: Arabic used Safari's own speech
voice (no Kokoro Arabic), English/French used Kokoro WAV through an audio element. Clips now play through the Web Audio
context the Start tap resumes (`audioOutput.playOnContext`), else the shared element (accepted only if its time
advances), else the device voice in the same language (`withDeviceVoice`, only if no clip sound started). Not yet
heard on an iPhone; the backend delivered valid WAV over the LAN pairing in all three languages.

**Warnings while speaking (web).** Every named warning had priority 'high', so every warning counted as urgent: it cut
into the question after 1 s, interrupted answers, and up to 3 held warnings were spoken in a row. Now
(`services/warningPolicy.ts`): urgent = approach, looming or something filling the view; only approach/looming may cut
into a question; no tone while the user speaks otherwise; after the question at most one warning from the last 4 s.

**Repetition (backend, `awareness.py`).** Real backend, simulated phone streams of one room photo (30 s each): stationary
chair 2 → 2 warning events, strong shake with dropouts 3 → 2, something close coming and going 4 → 3. The same named
warning (object and direction) is not repeated within 20 s when its track is re-created; "something is very close"
within 3 s of a named warning straight ahead is not said. Hazard scenarios: 97/100 identical; the 3 changes are a dog
announced twice in a pan and two "very close" restatements; every looming "something is close ahead" (time to contact
about 2 s) is kept.

**Languages.** Mixed Lebanese questions ("شو في on my right?", "وين الـ door؟") are Arabic; in automatic mode warnings
and notices follow the last question whose own words established its language. Real backend, synthetic speech (Piper
Arabic/French, Windows English), one automatic session: 24/24 answers in the right language (text, streamed sentences,
audio): the 5-question scenario, EN>AR>FR>EN, AR>EN>AR>FR, FR>AR>FR>EN, Lebanese x4, French x3; first sentence
1.5–2.7 s. Whisper Base transcribes synthetic Lebanese loosely ("في كرسي قدامي" → "فيكرسي في دامي").

**Face masks.** The original grey-square code (HEAD) masked more, not less, on the same frames (fans 17 vs 9 of 96,
objects 28 vs 21 of 135). The blur's soft edge (15% of the box outside it) made each mask cover 1.39x the detected box;
at 5% it is 1.11x (outside the boxes 0.46x → 0.16x, 60 WIDER photos). The boxes themselves are always fully blurred.

## 15. Image embeddings for visual memory (2026-11-28)

CLIP ViT-B/32 int8 image embeddings of stored keyframes run in the background on the CPU (lowest thread priority, one
job at a time, deferred while live work runs). The before/after measurements are in
[VISUAL_EMBEDDINGS.md](VISUAL_EMBEDDINGS.md) §7:
- medians of first spoken sentence, frame time and Whisper/Qwen times equal or better in every clean pair;
- tails inconsistent between pairs;
- save step +6–10 ms;
- 0 GPU memory;
- the text encoder (+128 MB) is loaded only for appearance questions.

## 16. Answer language follows each question (2026-11-28)

**Reported.** In automatic mode the answer was sometimes in another language than the question, or stayed in the
language of an earlier question.

**Pipeline traced** (microphone → Whisper → `choose_language` → answer language → Qwen directive → per-sentence check →
voice). Nothing carries a language from one question to the next: the web page and the iPhone app send no hint in
automatic mode and never change the session language themselves; Whisper runs without previous-text conditioning;
Qwen requests are stateless and the recent-turn context keeps only turns answered in the new language; streamed
sentences and the voice are tagged with the chosen language, and the page and the app pick a voice by that tag. The
two places where another language can win are both in `choose_language`, in automatic mode:

1. **Bug (fixed):** the single-quote pattern meant for quoted sign text (`'EXIT'`) also matched French elisions, so
   "Qu'est-ce que j'ai vu tout à l'heure ?" lost "est-ce que j'" and no longer read as French. Its words could then not
   decide, and when Whisper was unsure the selected session language (×3 tie-break) did. The same pattern removed words
   from English contractions in the per-sentence answer check. Quotes now count only outside words.
2. **Whisper Base's own detection on short or accented speech.** Measured offline (Whisper Base, CPU; 428 clips: the
   reported questions and variants in English, French and Lebanese Arabic with Windows, Kokoro and Piper voices, clean,
   10 dB noise, ±12% speed and telephone band; earlier FLEURS/Lebanese/latency clips; each with en, fr and ar as the
   session language): 1166/1284 decisions correct. With natural voices 1030/1044; the errors are almost all in
   artificially accented clips (French spoken with an English voice and the reverse): 136/240. Only 7 of 428 clips
   depended on the session language at all. Alternatives measured on the same clips and **not** adopted: picking English
   in the "unsupported language" step (1157), a lower tie-break weight (×1–×2: 1161–1165), re-decoding in each
   candidate language and keeping the most coherent or most probable transcript (1094–1167; the best gained one
   decision but got 45 natural French decisions wrong: a looping Arabic decode scores a better log-probability than
   the right French one, as found earlier).

**Diagnostics.** Each automatic answer now reports Whisper's own detection, its en/fr/ar probabilities, the chosen
language and whether the audio was decoded again (`speech_language_detection`, ASSISTANT_API.md).

**End to end** (`check_language_voice_e2e --sequences`, real backend and models, one session per interface language,
no reset or Settings change between questions, a door sign and a chair seen first; answer audio transcribed back by
Whisper Small): EN→FR→AR→EN, AR→EN→FR→AR and FR→AR→EN→FR with current-view and memory questions, short and long:
**48/48** (English session 24/24, French 12/12, Arabic 12/12): heard language, answer language, every streamed sentence
and the voice audio all matched. First sentence 1.77 s median (max 2.34 s); no answer needed a language correction.
Synthetic voices only, not real speakers; Whisper was ≥ 0.83 sure on every question except the short Lebanese
"شو في قدامي؟" (heard as Hebrew, 0.29, corrected to Arabic by the existing re-decode).

**Setting.** *Detect my spoken language automatically* is off by default (web and iPhone). Off, every question is
transcribed in the selected language: a French question with English selected is heard and answered as English.
Switching languages between questions needs it on.

## 17. The 39.6 s answer and frame stalls: memory pressure (2026-11-29)

**What happened.** The resource sampler (one row every 0.5–1 s) during the 30-question test recorded the 39.6 s answer, question 10. During questions 9–11:

- free RAM fell to **280–900 MB**;
- swap use grew by about **1.7 GB**;
- the backend's resident memory dropped from 1.9 to 1.1 GB, meaning Windows paged it out;
- the CPU stayed at **97–100%** and the GPU was mostly idle.

Only 2.3 GB was free when the run started, with other desktop programs open. The evaluation client itself was also synthesising voices and encoding frames on the same laptop. No single model was slow: the time went to paging. The earlier 11–13 s frame stalls (`VISUAL_EMBEDDINGS.md`) were also measured under low free memory. They were not reproduced in isolation.

**Changes:**
- **Launcher warning:** the launcher now warns when less than 4 GB is free.
- **New diagnostic field:** every answer reports `memory_free_mb`, so a slow answer can be matched with memory pressure.
- **Less storage work:** repeated OCR readings no longer store new frames (45 → 18 views in a 3-minute replay), so OCR, embedding and database work per walk is lower.

**Not changed:** the models and their placement.

**Recommendation for demonstrations:** close large programs and keep at least 4 GB free.
