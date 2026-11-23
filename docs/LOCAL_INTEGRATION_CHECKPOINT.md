# Local application integration checkpoint

Branch: `integration/full-system`. On 2026-11-15 the user explicitly authorized
committing and pushing the completed implementation and merging it into `develop`
through PR #2, preserving all teammate histories. This supersedes the earlier
publication restrictions recorded in the historical notes below. Stop development
after both remote branches are verified; further improvements await discussion.

Publication checks (2026-11-15): 267 Python tests completed successfully (18
database-dependent skips), 81 frontend tests passed, TypeScript and the production
build passed. The user reports real obstacle alerts at approximately 1–2 metres;
this is an observed test result, not calibrated distance measurement. Model/device
benchmarks and PostgreSQL integration tests were not rerun for publication.

Remaining review finding (fixed in session 4 below): the backend can deliver two distinct obstacle alerts in
one frame, but `LiveAssistant.onAwareness` consumed only `alerts[0]`.
The second simultaneous warning can therefore be omitted. This is recorded for
the user's next improvements discussion; publication preserves the tested code.

## Claude Code session 9: hazard warnings from evidence, automatic sign memory (2026-11-22, round 2)

Uncommitted on `integration/full-system` (base `1d54c8d`, unchanged); session 8 work kept.
No commit, push, merge, reset or branch. No model downloads (YOLOE-26n was already
provisioned). Public COCO val2017 photos fetched into ignored `data/audit/hazards/` for the
benchmark (Wikimedia refused automated access without contact details; none was sent).

### Root causes found

- Nearly every confirmed object in the lower centre was announced, with or without a declared
  camera direction; no notion of floor vs furniture, corridor or approach.
- `motion.py` measured translation at the image corner, so walking forward looked like a pan
  and disabled approach evidence exactly while walking.
- Walls and doors were never warned (not in YOLO26n's classes).
- OCR re-reads could take both OCR slots, so a new sign arriving meanwhile was dropped.
- "What signs did we pass?" answered with one sign, then listed OCR variants of the same sign.

### Implemented

| Area | Files |
| --- | --- |
| Risk layer: high/medium/low, ground-plane contact rows, corridor, on-furniture, approach, one warning at a time (3 s gap), new wording en/fr/ar | `integration/awareness.py` |
| Looming time-to-contact (walls, doors, anything filling the view); centre-based camera translation | `awareness.py` (`_looming`), `motion.py` |
| YOLOE only when needed: name the looming surface (wall/door, never state); floor segmentation before "on the floor" | `integration/doors.py` (`analyse`, `surface_ahead`, `floor_under`), `service.py` |
| Re-read window for unreadable text; re-reads never take an OCR slot from a new view | `selection.py`, `service.py` |
| Sign lists ("What signs did we pass?") in en/fr/ar with variant merging; list routing | `memory.py` (`list_intent`, `distinct_signs`, `list_answer`), `routes.py`, `service.py` |
| Follow-up referent ("it" = the main thing just named) | `routes.py` (`conversation_text`) |
| Dashboard: decision/risk diagnostics, "set camera direction" status, looming/priority alerts | `LiveAssistant.tsx`, `i18n.ts`, `desktopTesting.ts` |
| Tools | `evaluate_hazards.py`, `fetch_hazard_photos.py` (new); `evaluate_memory.py` (lists, re-reads); `verify_local.py` (`WOL_MONITOR_FORWARD`, "question|follow-up" microphone) |
| Tests | `test_awareness.py` (risk, looming, corridor, one-at-a-time), `test_blind_first.py` (lists, merging, re-reads), `test_transcription.py` (GPU test no longer reads the real GPU) |
| Docs | `OBSTACLE_AWARENESS.md` §9, `VISUAL_MEMORY.md` §9, `PRODUCT_ACCEPTANCE.md` (round 2 + C270 procedure), `PERFORMANCE.md` §9, `ASSISTANT_API.md`, `AI_MODELS_AND_COMPARISONS.md` |

### Verified

- **Python:** 361 OK (19 database-dependent skips). **Frontend:** 101/101, TypeScript,
  production build.
- **Hazard benchmark** (synthetic sequences of 30 real photos, committed vs now): rooms held
  25 → 12 warnings, panning 34 → 14, shaking 35 → 14; walls/doors 0 → 7/7 warned at a true 2.0 s
  before contact; unknown camera direction 7 → 1 warning; never "closed", "safe", "clear" or a distance.
- **Live path** (real Chrome, prerecorded video): one warning per object, ≈ 0.5–0.6 s after it
  appears.
- **Memory, 10 minutes, nothing asked while walking:** en 14/14, fr 14/14, ar 13/14 questions;
  signs read en 6/6, fr 6/6, ar 4/6.
- **Follow-ups** with real Qwen: 10/10 about the right thing (0.3–0.5 s).

### Not verified / risks

- No physical walk with the C270, real corridor, real signs or real speech; no blind tester.
- "On the floor" recall about 1 in 5; walls/doors named in 1 of 7 looming warnings; open
  doorways loom like walls in the synthetic zoom.
- Arabic OCR can misread room numbers (Arabic-Indic digits).
- The end-to-end answer latency in this session is contaminated (the user's own server held
  GPU memory, so Whisper ran on the CPU).
- **Restart the running WorldOutLoud server (port 8443, started 20:14) to load this code.**

## Claude Code session 8: blind-first speech, faster replies, audio priority, fewer false masks (2026-11-22)

Uncommitted on `integration/full-system` (base `1d54c8d`, unchanged). No commit, push,
merge or branch. No downloads. Ollama was started locally (`ollama serve`); Qwen stayed
fully on the GPU. Disposable PostgreSQL schemas only; ports 8447/8448.

### Root causes found (measured)

- **Battery power:** Qwen at ~4.5 tokens/s and ~11 s per new frame on battery. The app now
  detects it and says so (PERFORMANCE.md §8.1).
- **Spoken-reply delay on mains power:** encoding each new camera frame costs Qwen 1.6–2.0 s;
  frames Ollama has seen cost 0.03–0.12 s. Image size does not change it (§8.2).
- **Picture-talk and unsupported directions** came from the prompt, the fixed phrases and the
  4B model's habits (7/28 and 3/24 in the answer evaluation).
- **Double speech for screen-reader users:** live regions repeated what the app voice said.
- **Errors only on screen:** failed questions and device problems were never spoken.
- **Lost warnings:** sending a question cut off any speech, including a warning just released.
- **Remaining false masks:** server YuNet on objects; 5 of 58 inside a detected pizza
  (PRIVACY.md §9).

### Implemented

| Area | Files |
| --- | --- |
| Blind-first prompt, facing-aware spatial rule, conversation context, spoken-style rewrite, natural fixed phrases (en/fr/ar, MSA Arabic) | `ai/ollama_client.py`, `integration/intent.py`, `routes.py`, `awareness.py`, `memory.py`, `service.py` (`recent_turns`, `recall_event`) |
| Streamed sentences with per-sentence safety guard; Piper audio with the answer; Ollama stage timings | `ai/ollama_client.py` (`answer_stream`, `metrics`), `routes.py` (`PhraseStream`, `stream_question`) |
| View pre-encoding at the user's pause | `voiceActivity.ts` (`pause` event), `desktopTesting.ts` (`prefetchView`), `routes.py` (`/prefetch`), `service.py` (`pin_current`), `ollama_client.py` (`prefetch`) |
| Audio priority (urgent / warning / answer / notice), spoken notices, cues, keyboard shortcuts, focus, screen-reader mode | `services/speechArbiter.ts` (new), `components/LiveAssistant.tsx`, `LocalWorkspace.tsx`, `i18n.ts` |
| Battery detection | `gpu_budget.py` (`power_status`), `/runtime` |
| Face object check | `privacy.py` (`OBJECT_VETO_*`), `service.py` |
| Tools | `profile_vlm.py` (new), `evaluate_spoken_arabic.py` (new), `evaluate_answers.py` (blind-first checks, facing), `evaluate_face_precision.py` (object attribution), `verify_local.py` (streamed answers, `WOL_HF_QUESTION`, memory follow-ups) |
| Tests | `tests/test_blind_first.py` (new), `speechArbiter.test.ts` (new), updated awareness, memory, privacy, live-assistant and VAD tests |
| Docs | `PERFORMANCE.md` §8, `PRIVACY.md` §9, `OBSTACLE_AWARENESS.md` §8, `PRODUCT_ACCEPTANCE.md` (blind-first requirements, results, manual test), `ASSISTANT_API.md`, `AI_MODELS_AND_COMPARISONS.md` |

### Verified

- **Python:** 350 OK (19 database-dependent skips); was 322. **Frontend:** 101/101 (was 90),
  TypeScript, production build. `pip check` and `git diff --check` clean.
- PostgreSQL container suite not rerun; storage code unchanged (the follow-up queries read the
  existing `wol_questions`/`wol_events` tables). Real PostgreSQL was used by every end-to-end run.
- **Spoken replies** (real Chrome, full system, synthetic camera/microphone, mains power):
  faces video, "Describe…": perceived wait median 6.36 → **3.33 s**, server 3.44 → 2.05 s,
  answers per 4 minutes 4 → 8. French 3.76 → 3.58 s, Arabic 7.76 → 5.29 s; answer → sound
  0.4–0.9 → 0.07 s (Piper with the answer). Qwen prefill per answer 1.7–1.9 → 0.2–0.5 s.
- **10-minute session:** 21/22 answered, no drift, GPU memory flat at 5.23 GB, no overlap.
- **Wording** (28 real-model cases): picture-talk 7 → 0, unsupported "ahead" 3 → 0, safety 0,
  expected object 27 → 28.
- **Memory follow-ups:** 9/11 (both misses from one STT error on synthetic speech).
- **Face masks:** object photos with false masks 30 → 28, false regions 58 → 52, real faces
  unchanged (4,196/4,372); identical coverage on all video face frames with the new rule.
- **Accessibility:** axe in real Chrome 0 violations (en, ar RTL, diagnostics).

### Not verified / blocked

- Physical microphone, speakers, camera and people; no blind or low-vision user feedback.
- No screen reader was run (NVDA, Narrator, VoiceOver); automated axe checks only.
- iPhone app unchanged (Karim's module); its accessibility requirements are listed in
  `PRODUCT_ACCEPTANCE.md`.
- French/Arabic naturalness judged by the developer only; Arabic register check is a
  synthetic Piper → Whisper proxy.

### Decisions for the user

1. Pre-encode the view at the **start** of the question (saves up to ~1 s more, but the
   answer describes the view from when the question began, up to ~2.8 s old)?
2. Benchmark a smaller vision model for the image-encoding cost?

## Claude Code session 7: preview false masks and slow spoken replies (2026-11-15, late)

Still uncommitted on `integration/full-system`. No new downloads, no cloud services.

### Face masks in the preview (details: PRIVACY.md §8)

- **Causes:**
  - BlazeFace false positives at 0.4;
  - BlazeFace read stale camera frames from `<video>`, so boxes were misplaced;
  - server regions stayed at stale positions and grew up to 2.3× while the
    camera moved;
  - after fast turns, regions from the old view were drawn on the new one.
- **Fix** (`smoothPreview.ts`):
  - motion and detection run on the canvas pixels actually displayed;
  - camera-motion following via 80×45 thumbnails (browser only);
  - the last masked frame is held when the view changed;
  - BlazeFace ≥ 0.75 on alternate frames;
  - a whole-step main-thread budget;
  - fail closed by restoring the last masked frame or plain grey.
- **Backend:** only diagnostics (`privacy.masks` with a reason per region).
- **Result** (real GPU Chrome and backend, frame-numbered test video):
  - false masking in views without faces 7.96% → 1.29%;
  - faces ≥ 32 px covered 59% → 85%;
  - preview median 19 fps;
  - AI analysis 2.6 /s.

### Spoken replies (details: PERFORMANCE.md §7)

- **`gpu_budget.py`:** Qwen is kept fully on the GPU. A split Qwen was measured
  at 15.3 s per answer vs 1.07 s. `GET /sessions/{id}/runtime` and
  `vision_gpu_fraction` were added.
- **Arabic:** no Whisper unload/reload per question (about 1 s saved).
- **OCR subprocess:** below-normal priority. 10-minute p95 request time
  4.5 → 2.7 s.
- **Diagnostics:** per-stage voice timing, warning waits, and Qwen/Whisper
  placement.
- **Perceived wait** (end of speech → sound): 2.5–3.3 s median. The 1.4 s target
  is not reached without accuracy trade-offs, which await a decision.

### Tests

- **Python:** 322 OK (19 skipped).
- **Frontend:** 90/90, TypeScript, build.
- **Other checks:** `pip check`, `git diff --check`, `node --check`.
- **PostgreSQL container suite:** not rerun; storage code was unchanged this
  session.

### Blocked

- Physical camera (C270), real faces in a room, a physical microphone and
  speakers.
- iPhone/Xcode.
- Arabic latency after the fix, in the browser: the synthetic camera failed to
  start in that run.

## Claude Code session 6: precise face masks, smooth preview, event-driven storage (2026-11-15, night)

Still uncommitted on `integration/full-system`.

### Downloads (all pinned and verified)

- `@mediapipe/tasks-vision@1.1.1` (Apache-2.0): its npm integrity was verified.
  `package.json` and `package-lock.json` gain one dependency each (minimal diff).
- `blaze_face_short_range.tflite` (sha256 `b4578f35…`) and the WebAssembly runtime,
  under ignored `web/dashboard/public/models/mediapipe`. Re-create them with
  `provision_assistive_models`.
- Evaluation photos, all local and ignored:
  - 166 Commons hard negatives (`data/audit/negatives`);
  - a 30 fps moving-faces video.

### Implemented

- **Face masks** (`privacy.select_faces`, `plausible_head`):
  - weak YuNet detections need person corroboration unless they are small;
  - per-mask diagnostics (`privacy.candidates`).
- **Smooth preview** (`smoothPreview.ts`):
  - on-device BlazeFace plus server regions, drawn and masked in one step;
  - runs once per camera frame with a main-thread budget;
  - CPU fallback;
  - falls back to server frames.
- **Diagnostics:** preview/camera/AI rates and proposed masks.
- **Event-driven memory:** candidates are saved after OCR only with text, or as
  20 s keyframes; JPEG quality 85; failed saves roll back.
- **Tools:**
  - `evaluate_face_precision`;
  - `benchmark_image_storage`;
  - `evaluate_capture_settings`;
  - `WOL_KEYFRAME_INTERVAL` for audits;
  - a moving-preview screenshot.

### Verified

- **Python:** see the final counts below.
- **PostgreSQL suite:** passing, with tests adapted to save-after-OCR.
- **Frontend:** 86/86, build.
- **Face precision:** false-mask images 47 → 30, masked object area 3.85% → 1.21%,
  face coverage 96.1% → 96.0%.
- **Privacy end to end:** 62/64.
- **Preview:** 19–20 fps.
- **Storage:** 567 → 71–77 images, about 111 MiB → about 7 MB.
- **Memory:** 38/39.

### Blocked

- Real camera (C270 unplugged).
- iPhone/Xcode.
- Physical tests with people and round objects.

## Claude Code session 5: real-time performance (2026-11-15, evening)

Still uncommitted on `integration/full-system`. Nothing was downloaded; GPU
Whisper uses the CUDA 12 cuBLAS that Ollama already installs. The details are in
`PERFORMANCE.md`.

### Implemented

- **Parallel fast path** (`SessionWorker.analyse`): object detection, YuNet and
  pose run concurrently.
- **Timing.** `timings_ms` is returned per frame and shown in Diagnostics.
- **Startup.** Models warm up when the worker starts.
- **Decoding.** OpenCV decoding, with PIL kept for EXIF rotation.
- **Browser pacing.** Frames are paced from the start of each sample, every
  400 ms while alerts are on. The full interval applies after a busy sample.
  One frame is in flight at a time.
- **Whisper on GPU** (`WOL_WHISPER_DEVICE`):
  - automatic CPU fallback;
  - the VRAM rule for Arabic Small;
  - a warm-up for the session language (newest wins);
  - the `/prepare` nudge when speech starts;
  - `speech_device` and `speech_breakdown` in each answer.
- **Qwen.** Warm-up at Live start, and `keep_alive` of 30 min.
- **Piper** synthesis runs off the frame worker.
- **End of speech** is now 0.8 s.
- **Grounding.**
  - A current frame is at most 3 s old (was 5 s).
  - Each answer shows a thumbnail of the exact frame used, with its sequence
    number, capture time and age.
  - No detector-hint bias was found on door and stairs photos.
- **Memory.** An exact-OCR-word bonus in ranking (post hoc, documented).
- **Tools.** `benchmark_pipeline.py`, which also has a `--sequential`
  before-mode.

### Verified

- **Python:** 311 tests OK, 19 skipped.
- **Frontend:** 83/83, TypeScript, build.
- **Before/after:** see the table in `PERFORMANCE.md`.
- **Privacy end to end:** 63/65.
- **Awareness benchmark:** 0 false person, 0 false "closer".
- **Memory:** re-run; held-out 20/23.

### Blocked

- **Real camera:** the C270 was unplugged and the Integrated Camera is
  unavailable. No real-camera, speaker or iPhone timing.

## Claude Code session 4: privacy, smarter detection, event memory (2026-11-15)

**Branch.** `integration/full-system` was fast-forwarded to the merged `develop`
(216962f, PR #2; identical tree, no new commit). Everything below is
**uncommitted**. No push, merge, branch, reset or history rewrite. The user's
server on 8443 was left running; verification used port 8447 and disposable
PostgreSQL schemas.

**The `alerts[0]` finding above is fixed**: every alert of a frame is spoken.

### Models downloaded (explicitly authorized; pinned with SHA-256)

Re-verify with `python -m tools.integration.provision_assistive_models`.

| Model | Size | Use |
| --- | --- | --- |
| OpenCV YuNet 2023mar (MIT) | 0.23 MB | Face privacy (required) |
| YOLO26n-pose (Ultralytics v8.4.0) | 7.9 MB | Head masks and person verification (required) |
| YOLOE-26n-seg-pf (Ultralytics v8.4.0) | 16 MB | Door relation for memory only (optional) |
| multilingual-E5-small int8 ONNX (intfloat, MIT, rev 614241f6) | 118 MB + tokenizer | Memory search (optional) |
| RF-DETR Nano ONNX (Apache-2.0) | 108 MB | **Benchmark only, rejected.** Not used at runtime. |

Evaluation data, local only and never committed:
- WIDER FACE val (363 MB, CC BY-NC-ND);
- 166 openly licensed Wikimedia Commons photos, with sources in
  `data/audit/commons/sources.json`.

### Implemented

- **Face privacy** (`privacy.py`, worker, routes, legacy `/ask` in session mode,
  dashboard preview). Fail closed. Raw pixels exist only on the camera client,
  in the TLS upload and briefly in worker memory. See `PRIVACY.md`.
- **Awareness v3** (`awareness.py`, `motion.py`):
  - pose-verified persons;
  - "something is very close" for unverified or large close-ups, as an 8 s
    state;
  - camera-motion-aware "getting closer", which needs growth within steady
    frames and is never triggered by a scene cut;
  - pan-following tracks;
  - containment matching for fast approach.

  See `OBSTACLE_AWARENESS.md` §7.
- **Event memory** (`events.py`, `memory.py`, `doors.py`, `embeddings.py`,
  `wol_events`):
  - sightings, door-likeness, hybrid ranking and ambiguity lists;
  - grounded quotes, and spoken "not recorded" answers;
  - event frames protected from pruning.

  See `VISUAL_MEMORY.md`.
- **Frontend:**
  - every warning spoken;
  - redacted preview, raw `<video>` never shown;
  - Face privacy status;
  - memory citation under answers;
  - diagnostics for pose checks and camera motion;
  - phone overflow fix.
- **Fixed while verifying:**
  - **OCR evidence.** A failing evidence write retried forever and blocked all
    ingestion. It now rolls back once and continues.
  - **Pose gating.** It missed a large profile face; pose now runs on every
    frame.
  - **Masks clipping text.** Duplicate head masks clipped an adjacent sign; they
    are now skipped.
  - **Scene cuts.** A cut produced a false "getting closer".
- **Performance:**
  - YuNet at 960 px (94.8% vs 94.9% coverage at webcam scale);
  - same-frame detections reused for stored frames (saves one YOLO pass).
- **Tools:**
  - `evaluate_privacy`, `make_privacy_video` and `verify_local
    --privacy-audit`;
  - `evaluate_awareness` (also replays a real clip with `--video`);
  - `evaluate_open_vocabulary`;
  - `evaluate_memory` (with `--rerank`);
  - `provision_assistive_models`;
  - launcher check for the privacy models.

### Verified

Results are in `PRODUCT_ACCEPTANCE.md` (2026-11-15 afternoon).

- **Python:** 303 tests OK, 19 skipped.
- **Disposable PostgreSQL suite:** 303 tests OK, including the database tests (`test_postgres --image postgres:17-alpine`).

- **Frontend:** 83/83 tests, TypeScript, build, `node --check`.

### Blocked or pending

- **Real camera.** The C270 is unplugged and the Integrated Camera is
  unavailable, so there was no real-camera run.
- **Physical tests.** No supervised physical test with people, held objects or
  printed signs.
- **Audible check** on your speakers.
- **iPhone / Xcode.**
- **Mixed-script signs.** OCR reads one script per session.
- **Not detected:** doors, stairs, curbs and drop-offs for warnings.
- **Warning queue.** When several warnings arrive together, the two-item queue
  can drop stale ones (shown on screen, not spoken).

## Claude Code session 3d: real-alert diagnosis + voice-first redesign (2026-11-15)

Nothing was committed and no models were downloaded. Public COCO photos and the
generated scenario videos are under ignored `data/audit/`.

### Diagnosis (details in `OBSTACLE_AWARENESS.md` §1)

Ten real failure points were found and fixed. The main ones:
- **Camera.** The laptop's Integrated Camera gives pure-black frames or
  `NotReadableError`, while the Logitech C270 works; the app used "any camera"
  with no fallback.
- **Silent degraded perception.** Dark or stalled frames were never announced.
- **Thresholds and suppression.** The 0.5 confidence floor and the class-wide
  15 s suppression dropped real objects.
- **Dropped warnings.** Warnings were discarded by the spacing rule or truncation.
- **OCR stalls.** OCR stalled the obstacle loop for 1.5–3.7 s per saved frame.
- **Slow first offline warning.** The first French/Arabic warning took 3–4 s.

### Implemented

| Area | Files |
| --- | --- |
| Awareness v2 | `integration/awareness.py`: per-class floors, wider forward area, re-identification (also after pans), delivery queue/merge, decision per candidate, en/fr/ar "Careful…" phrasing (correct French plural, Arabic gender), fixed notice phrases |
| Worker | `integration/service.py`: awareness YOLO pass at 0.25 reusing the loaded model; background OCR (bounded, applied on the worker); no OCR on heartbeats; speech warm-up; `phrase` speech key. `selection.py`: `last_reason`. `routes.py`: `phrase`. `intent.py`: no nearness in descriptions. |
| Frontend | New voice-first UI (`LocalWorkspace.tsx`, `components/LiveAssistant.tsx`, `assistant.css`, `i18n.ts`). en/fr/ar, Arabic right-to-left. Big Start/Stop, status pills, latest-warning card, transcript, Test warning sound, limited-awareness speech, warning queue/priority, camera fallback and choice, diagnostics evidence table. `desktopTesting.ts`: `speakPriority`/`speakNotice`, outcome reporting, `openCamera`/`switchCamera`. |
| Tools | `make_scenario_video.py` (controlled Y4M scenarios). `verify_local.py`: `--monitor-seconds` with `--fake-video` or `--real-camera` (per-frame evidence, speech log, timing, spoken questions), `--screenshots` (real Chrome + axe). `browser_probe.mjs`: real-camera and fake-video modes. |
| Tests | Python **267 OK** (18 PG skips): awareness delivery, re-identification, background OCR, heartbeat. Frontend **81/81**: camera fallback, warning queue. Typecheck and build OK. |

### Verified (see `OBSTACLE_AWARENESS.md` §6)

- **Scenario video, real stack:** warnings about 0.5–1 s after an obstacle
  appears; limited/restored spoken; en/fr/ar via Piper.
- **Warning, then spoken question:** detector-grounded answers in all three
  languages (Arabic with Whisper Small).
- **Real C270:** a real spoken person warning; no false alerts; no OCR stalls.
- **axe in real Chrome:** 0 violations.
- **Screenshots:** reviewed at desktop and phone widths, in English and Arabic.

### Blocked or pending

- Supervised placement of real obstacles (procedure in `PRODUCT_ACCEPTANCE.md`).
- Audible output on the user's speakers.
- The Integrated Camera (hardware/privacy state).
- iPhone LiDAR (plan in `OBSTACLE_AWARENESS.md` §5).
- Questions spoken during a warning are lost (half-duplex; documented).

## Claude Code session 3c: assistive awareness and proactive obstacle alerts (2026-11-14)

Full design, measurements and the supervised test procedure are in
`docs/OBSTACLE_AWARENESS.md`. Nothing was committed and no models were
downloaded. Public COCO val2017 test photos (CC-BY) are under ignored
`data/audit/coco`.

### Implemented

| Area | Files |
| --- | --- |
| P0 concise, task-aware answers | `ai/ollama_client.py` (prompt; original safety sentence kept; `max_tokens`), `integration/intent.py` (new: description/path/distance intents, deterministic path answer, output guard), `integration/routes.py` (`EvidenceVision`: live detector context, `answer_source`, `answer_guarded`) |
| P1 proactive alerts | `integration/awareness.py` (new tracker), `integration/service.py` (`observe()` on every usable frame, ack `awareness`, alert speech by `alert_id`, cached Piper), `routes.py` (`camera_facing` form field) |
| P3 voice priority | `dashboard/services/desktopTesting.ts` (`speakAlert`, 2 fps sampling while alerts are on, `camera_facing`), `components/LiveAssistant.tsx` (earcon, vibration, assertive banner, warnings outrank answers, never spoken over the user, mic muted throughout; three settings), `styles.css` |
| Selection fix | `integration/selection.py`: blur baseline restarts on scene change or stall (previously ~2 s of false `motion_blur` after turning to a plainer scene) |
| Tools | `tools/integration/evaluate_answers.py` (new), `verify_local.py --awareness [--webcam N --live-seconds S]` |
| Tests | `tests/test_awareness.py` (15), scene-change tests, prompt test updated for the requested brevity; frontend alert tests (5). **Python 257 OK** (18 PG-DSN skips), **frontend 80/80**, typecheck and build OK. |

### Measured (details in `OBSTACLE_AWARENESS.md`)

- **Answers:** median 21 → 11 words; 0 invented distances (was 2/2); 0
  uncaveated "no obstacle" claims (was 3); 0 safety/movement verdicts; 17/18
  expected object mentioned; median 1.32 → 0.45 s.
- **Alerts** (real stack, COCO feed at 2 fps): first alert ≈ 0.56 s; 0 false
  alerts on background, distant and empty scenes; one alert per obstacle over
  10 s; "getting closer"; unavailable on blur/dark; no reuse after a stall;
  detector 33 ms per frame.
- **Real webcam, 60 s:** 0 false alerts, detector 30.8 ms; the local-change
  override never fired on a static view.

### Not done / limits

- Physical supervised tests: real obstacles at walking distance, a moving
  camera, laptop speakers.
- No door or box class in COCO, so no closed-door warnings.
- No metric distance on the webcam.
- iPhone LiDAR depth and haptics: investigated only, with a recommended
  `builtInLiDARDepthCamera` path and a proposed contract (Karim's module; needs
  Xcode and a device).
- The VLM still misperceives some scenes (fr: chairs called "canapé").

## Claude Code session 3b: Arabic-only Whisper Small + remaining PDF items (2026-11-14)

The user approved Whisper Small **for explicitly selected Arabic only**. No
download was needed (it was already provisioned and verified). Nothing was
committed.

### Implemented

| File | Change |
| --- | --- |
| `backend/speech/transcriber.py` | Arabic hint → Small with `language="ar"`; everything else → Base. One resident model, switched by CTranslate2 `unload_model()`/`load_model()`; recreating models leaked ~128 MB per switch. Memory guard on physical RAM ≥ file + 512 MiB **and** commit ≥ 3 GiB. Explicit fallback notes. `WOL_ARABIC_WHISPER=base` reverts. |
| `backend/schemas.py`, `assistant/orchestrator.py`, `integration/routes.py`, `main.py` | `speech_model` reports the model that actually ran; the scoped route adds `speech_model_note`. Legacy `/transcribe` and `/assistant/ask` shapes are unchanged (internal fields excluded). |
| `backend/integration/service.py` | Logs a failed worker operation's name and exception **type** only, no message text. That logging is how the real failures were identified. |
| `backend/integration/selection.py` | Local-change check: same-layout signs ("ROOM 101" → "ROOM 204") were classed as duplicates and never stored. |
| `backend/integration/memory.py` | Arabic number words → digits (Small writes "مائتان وأربعة"; no match previously risked selecting the latest sign). French past forms (*disait*, *indiquait*, *ai vu*…). |
| `web/dashboard` | "Heard by Whisper Small/Base" plus a visible fallback notice. The live loop survives two consecutive 503 frame analyses and stops on the third. |
| `tools/local_app.py` | `-CheckOnly` reports the Arabic model. |
| `tools/integration/verify_local.py` | `--switching`, `--speech-sequence en,ar,fr,ar`, `--retrieval`, per-answer model/notice capture, opt-in `WOL_VERIFY_SERVER_LOG` (synthetic runs only). |
| Tests | Python **240 OK** (18 PG-DSN skips); frontend **75/75**; typecheck, build and `-CheckOnly` OK. |

### Verified (real backend, isolated schema; synthetic fr/ar speech unless stated)

- **Model reporting.** `--switching` en → ar → fr → ar → ar(memory) → auto:
  correct model reported for every answer in 2 runs. Later runs at 0.7–1.5 GB
  free RAM: Small, then explicit Base fallbacks.
- **Memory flat.** Real models, 8 en↔ar cycles in one process: Base 1.80 GB
  committed / 305 MB working set, Small 3.01 GB / 510 MB, no growth.
- **Hands-free switching.** Chrome en → ar → fr → ar, 3 automatic questions
  each, on one server.
  - First sequence: Arabic 3/3 Small, then a real `mkl_malloc` load failure.
    That was caught (Base fallback), but the OCR process also died and one 503
    stopped the camera. Both are fixed above.
  - Final sequence: 12/12 answered (all 200, max 1 in flight, correct voices,
    listening resumed). Arabic fell back to Base with the visible notice
    because of low memory.
- **Search quality** (`--retrieval`): 5/8 → 6/8 after fixes; 5/5 signs stored;
  the remaining failures are honest. See `PRODUCT_ACCEPTANCE.md`.
- `--languages` regression passed: retention bound, cross-session denial,
  expiry and deletion.

### Remaining PDF items blocked on physical devices, people or a team decision

- **M02 transport:** WebRTC/RTSP/HLS versus the approved sampled JPEG.
  Professor/team decision.
- **M01/M03/M15/M18/M22:** native iPhone streaming, speech and accessibility
  need a Mac with Xcode and a real iPhone.
- **D03 user feedback and real-world accuracy:** need consenting participants
  and real scenes.
- **D02/D04:** final presentation and live demo (a draft exists in
  `PROJECT_PRESENTATION.md`).
- **Windows physical acceptance:** microphone/VAD in the room, speaker echo,
  camera 0, human Arabic dialect, audible Piper quality.

### Exact next steps

1. Restart the 8443 backend so all fixes load. Close idle backends (PID 32948)
   and unneeded memory-heavy apps before Arabic demos, so Small can load.
2. Run the physical acceptance table, recording "Heard by …" per Arabic answer.
3. Measure the real-webcam false-"new" rate of the local-change check (static
   scene for 2 minutes; count stored frames in Diagnostics).

## Claude Code session 3: takeover after Codex's usage limit (2026-11-14)

All of Codex's uncommitted work is preserved. Nothing was committed, pushed,
merged or branched. PostgreSQL was not reset; tests used disposable UUID schemas.
The user's running servers were not touched: PID 27584 serves 8443, and the older
PID 32948 is still alive but not listening. That idle backend holds about 1.5 GB
committed plus an OCR process; closing it is recommended.

### Codex's reported progress, checked against files and results

| Reported | Actual |
| --- | --- |
| Piper fr/ar, speech route, half-duplex fixes, `mode=auto` memory, rolling bound | Present and covered by unit tests. Now also verified in real runs (below). |
| "Final tests pending" | Python 223 → **228 OK** (18 PostgreSQL-DSN skips); frontend 71 → **73/73**; typecheck and build OK. |
| Two detection metadata conflicts | Only one remained: a stale `mpmath-1.4.1.dist-info` beside the 1.3.0 files that sympy 1.14 requires (no orphan files). Removed. A combined-path requirement check across detection, tts and `.venv` is clean, `pip check` is clean in `.venv` and `.venv-ocr`, and the torch/ultralytics/sympy/piper imports work. |
| Arabic STT unreliable for longer phrases | Confirmed and measured on human speech (below). The final run in `data/audit/language-results.json` was Piper-synthetic with WER 1.0. |
| "Actual SQL verification still pending" | Done: `verify_local --languages` against real PostgreSQL passed. |

### Fixes and additions this session

| File | Change |
| --- | --- |
| `backend/ai/ollama_client.py` | **Safety defect fixed.** With no road in the image, French/Arabic answers gave unsafe/safe verdicts ("vous ne pouvez pas traverser en sécurité", "الطريق غير آمن", "no danger ahead"). The shared prompt now also forbids safe/unsafe verdicts and movement advice in any language. 8/8 en/fr/ar safety questions declined, ordinary answers unchanged. The existing rule is kept verbatim. |
| `backend/integration/service.py` | `release_unused_ocr()` closes Paddle OCR processes (~300 MB each) for languages no live session uses. It runs at create, language switch and sweep. The user's server had en+ar+fr OCR processes alive at once. |
| `backend/speech/transcriber.py`, `backend/main.py`, `tools/local_app.py` | Opt-in `WOL_WHISPER_MODEL=base\|small`. The default is unchanged (Base), the selected folder is checked at preflight, and nothing is downloaded. |
| `tools/integration/evaluate_stt.py` (new) | Human-speech Whisper comparison: models/settings, Arabic normalisation, WER/CER/RTF. |
| `tools/integration/evaluate_arabic_ocr.py` (new) | Windows-bridge Arabic OCR under simulated camera degradations (synthetic, labelled). |
| `tools/integration/verify_local.py` | `--speech-language en\|fr\|ar` for hands-free runs (Arabic uses a Piper question). A failed answer case now reports which condition failed, without any text. |
| Tests | `tests/test_whisper_selection.py` (4), OCR release test in `tests/test_local_speech.py`, axe checks for the real start screen and the live answering screen. |
| Docs | `LOCAL_SPEECH.md` measured limitations, `PRODUCT_ACCEPTANCE.md` verification record, `PRODUCT_REQUIREMENTS_AUDIT.md` rows M06/M10/M11/M13/M14/M16/M20. |

### Arabic chain, stage by stage

| Stage | Evidence | Result |
| --- | --- | --- |
| Microphone/VAD | Chrome fake-mic file (Piper Arabic question) | 3/3 automatic segments. Physical mic **not** verified. |
| Whisper | 24 **human** FLEURS MSA clips | Base WER 44.3% / CER 14.3%; beam 5 gives 42.5% / 12.9%; the hint doesn't change long clips (24/24 detected). This is model capacity, not settings. |
| Qwen | Rendered sign; clean and Whisper-like misspelled questions | 6/6 Arabic answers correct; safety defect fixed (above). |
| PaddleOCR | 6 GDI+ signs × 5 degradations, Windows bridge | Words exact 29/30; `٢٠٤` read as `٢٤` (number weakness); 1.4 s per 720p frame. |
| Piper | Round-trip proxy through Whisper | Diacritizer on 28.6% WER vs off 61.2% on answer sentences; kept on. Audible quality not judged. |
| End to end | Real backend + Chrome, three Arabic hands-free cycles | Passed: Arabic Piper voice, max 1 concurrent, listening resumed (97 s for 3 cycles). |

**Whisper Small evaluation.** The user approved evaluating it but not switching.
It was provisioned with a pinned revision and verified SHA-256; parallel range
download was needed because Xet stalled. Full numbers are in `LOCAL_SPEECH.md`.

On human Arabic, WER falls 44.3% → 22.3% and CER 14.3% → 6.6%. Synthetic French
went from 2 errors to 0. But Small's automatic detection labels **the user's own
English recording as Arabic (p = 0.82)**, short questions take ~4.5 s instead of
~1.5 s, and the working set grows by about 180 MB.

**Default stays Base.** Recommended next step, pending user approval: load
Small lazily only for the Arabic speech-language hint.

### Real verification runs (isolated schema, port 8446)

- `--languages` (generated sign frames, real everything else): passed 3 of 4
  runs. One run failed at the fr/ar memory-question assertion; later runs with
  sanitized diagnostics passed. The cause is unidentified (suspects: Piper
  randomness, then Whisper).
- `--webcam 1 --hands-free --browser`: passed. 14/14 real frames current-ready;
  live answers 0.6–2.0 s old; no runtime/network/HTTP errors.
- A memory question with a real view containing no sign correctly returned 404
  (no fabricated evidence).
- Resources: GPU 4.8/6.1 GB; free RAM fell to **340 MB** (Ollama runner 8.7 GB,
  Oracle 2 GB, WSL 1.7 GB, two user backends).

### Exact next steps (session 3)

1. **User:** close the idle backend (PID 32948's terminal). Restart the 8443
   server (Ctrl+C, then `.\start-worldoutloud.ps1`) so the safety-prompt and
   OCR-release fixes load, then run the manual physical test below in all three
   languages.
2. **Decision:** approve or reject "Whisper Small only for the Arabic hint"
   (lazy load, about +180 MB, Arabic WER 44% → 22%).
3. Record dialect Arabic results by stage (mic/VAD, transcript, answer, OCR,
   voice) using `PRODUCT_ACCEPTANCE.md`.
4. If the intermittent `--languages` failure recurs, the verifier now prints the
   failing condition.
5. iPhone/Xcode acceptance on a Mac; then commit only with explicit approval.

### Environment notes for the next agent

- From Git Bash, pass Windows paths to Python (`cygpath -w`); POSIX `/c/...` in
  `PYTHONPATH` silently hides Piper and detection.
- Run Vitest from a `C:\...` working directory (PowerShell). A lowercase `c:`
  cwd loads `vitest` twice and fails every suite with "failed to find the
  current suite".
- Hugging Face Xet stalled at 0 bytes, and bandwidth was about 130 KB/s here.
  Use pinned `resolve/<revision>` URLs with SHA-256 verification.

## Codex continuation: official PDF product audit (2026-11-14)

Claude's changes above/below are preserved. Both pages of the newly supplied PDF
were extracted and visually inspected (including workflow table). New
`docs/PRODUCT_REQUIREMENTS_AUDIT.md` maps all mandatory/bonus requirements,
identifies protocol/native-device/submission gates and later user extensions.
Do not claim the entire PDF is fulfilled: WebRTC/RTSP/HLS vs approved sampled-JPEG
transport and physical iPhone/accuracy/user-feedback acceptance remain open.

### New implementation underway

- Actual Chrome inventory: local en-US/en-GB voices; Google French is remote;
  no local French/Arabic. Windows SAPI inventory also English only.
- Researched official Piper/Windows/Kokoro sources. Selected Piper as CPU fallback
  for missing fr/ar only; existing native English stays. Installed `piper-tts1.8.0`
  and `pathvalidate3.3.1` under ignored `data/runtime/tts` using --no-deps, reusing
  backend ONNX Runtime. Official versioned/checksummed fr_FR-siwis and ar_JO-kareem
  exports/model cards are under ignored models/tts; no automatic download at runtime.
  Download sessions46129/57435 completed; DO NOT repeat these downloads.
- Added local speech service (one CPU model cached, two ONNX threads); authenticated
  `/sessions/{id}/speech` accepts only a stored question ID, reads that session's
  actual generated answer and rechecks expiry after synthesis. Audio bounded8MiB,
  in memory only. Browser fallback awaits playback, supports cancel and revokes URL.
  Arabic's automatic diacritizer download is explicitly disabled.
- New optional en/fr/ar STT hint retains Whisper Base; automatic remains default.
  Scoped VLM context explicitly requests detected/selected language.
- Natural past-question `mode=auto` adapter uses bounded Mira session/time/text/
  object search. Explicit historical IDs and legacy current mode remain compatible.
  Historical/current mode and provenance remain explicit; no stale-current fallback.
- Fixed replay while listening (now half-duplex), timeout cancels playback, bounded
  manual audio capture, native mic-track pause/resume, microphone retry control,
  and generation guards against old-session callbacks.
- Corrected rolling memory bound: 100 TOTAL frames including Q&A-cited frames.
  If every slot is pinned, new evidence remains current in memory without falsely
  acknowledging a stored/deleted frame. Actual SQL verification still pending.
- OCR summary/search uses >=0.7 confidence; complete raw OCR text/lines/polygons
  remain in the original evidence payload. This threshold is policy, not measured
  confidence calibration. OCR text is untrusted supporting data in VLM context.

### Real diagnostics this continuation

`tools.integration.evaluate_languages` ran actual components on EXPLICIT synthetic
speech/signs/red-circle scene (no physical device/personal recording):
- Windows synthetic English: Whisper exact reference,0 CER/WER; Qwen red/English.
- Piper synthetic French: Whisper exact reference,0 CER/WER; Qwen rouge/French.
- Piper synthetic Arabic: Whisper Arabic words correct; missing final question
  punctuation: raw CER1/15 and WER1/3. Qwen Arabic answer correctly says red.
- English and accented French signs exactly recognized; blank false lines0 each.
- Initial Arabic test fixture INVALID: Windows Pillow has no libraqm, rendered
  disconnected/unshaped glyphs. Preserved invalid results privately for audit.
  Native Windows GDI+ RTL-shaped sign visually inspected, then ONLY Arabic OCR
  rerun: exact `مرحبا بالعالم`, confidence0.956, CER/WER0, blank false lines0.
  This is one synthetic readable sign per language, not real-camera accuracy.
- Actual Piper produced valid fr/ar WAVs; measured first-use generation in full
  diagnostic fr2.939s/ar3.626s. Audible intelligibility remains manual acceptance.
- Results: ignored `data/audit/language-results.json`; no private transcripts/media.
- Most recent focused Python76 passed; frontend targeted21/18 overlap counts and
  typecheck passed before the newest speech/memory/replay tests. Final tests pending.

### Exact next work

1. Finish new tests and run targeted regression/build once source stabilizes.
2. Extend existing isolated-schema real harness for fr/ar speech output, auto
   memory, wrong-session speech, total memory bound and three hands-free cycles.
   Existing production server8443 PID27584 at latest read; do not kill it.
3. Write speech setup/comparison/results/manual acceptance and presentation/demo
   artifact. Update audit statuses from actual verification.
4. Check git diff/ignored secrets, preserve all files, no commit/push/merge/PR action.

## Status at a glance

| Milestone | State |
| --- | --- |
| One-click Start Live, loopback auth, Whisper/Qwen (Codex) | Done |
| YOLO26n + PaddleOCR runtimes, real inference (Claude #1) | Done |
| **Real webcam frames rejected as blur (user report)** | **Fixed; verified on a real webcam** |
| **Current-view questions independent of memory storage** | **Done; verified real models** |
| **Hands-free voice loop (VAD → Whisper → Qwen → TTS → listen)** | **Done; verified in Chrome with recorded speech** |
| **Main UI rebuilt as live assistant** | **Done** |
| Codex: Piper fr/ar, spoken memory, multilingual tests | Done; real-run verified in session 3 |
| Real retention/security SQL (100 bound, cross-session, expiry, revocation) | **Verified (session 3)** |
| Arabic STT on human speech | **Measured: Base WER 44%**; Small evaluation (see below) |
| Multilingual safety prompt defect | **Fixed and re-verified (session 3)** |
| Physical microphone + audible TTS + echo on the user's laptop | **NOT verified — needs the manual test below** |
| Native iPhone (Xcode) | **NOT verified** |

## User-reported failure and root cause (measured)

User: 63 frames processed, 0 stored, reason `blur`, no useful answers.
Mira's selector rejects Laplacian variance < 65 measured at native ≤1280 px.
Real webcam (camera index 1, static clear scene, browser-like JPEG q80):
native **20** (always rejected); Gaussian σ2 copy 1.5; 21 px motion copy 2.1.
At 640 px analysis width: clear **51**, blurred **5.5–5.9**. The metric separates
sharp/blurry ~10×; the absolute threshold was wrong for 720p webcams. Also, current
questions required a *stored* frame < 5 s old, so rejection blocked every answer.

## What Claude changed (session 2)

| File | Change |
| --- | --- |
| `backend/integration/selection.py` (new) | `CalibratedFrameSelector` wraps Mira's unchanged selector: sharpness at 640 px, floor 10, relative `motion_blur` < 40% of stream median, `dark` < 20 brightness; Mira's interval/duplicate/enhancement reused with her blur check disabled. Mira defaults untouched. |
| `backend/integration/service.py` | Uses the calibrated selector; memory heartbeat 10 s; rolling 100-frame memory (never prunes frames cited by answers; old 429 storage cap removed); `self.current` = newest quality-checked live frame (in memory); ack adds `current_ready` + `quality`; `select()` returns 4-tuple with provenance; current mode uses live frame ≤ 5 s, explains blur/dark/stale 404s. |
| `backend/integration/routes.py` | Provenance in VLM context (live age; same-frame YOLO/OCR as "may be wrong" data); response adds `evidence_source`, `evidence_age_seconds`, `frame_sequence`, `perception`; `frame_id` null for unsaved live frames. |
| `web/dashboard/src/services/voiceActivity.ts` (new) | Local VAD state machine, WAV encoder/resampler, `HandsFreeListener` (AudioWorklet via Blob, ScriptProcessor fallback, echo cancellation, pre-roll, half-duplex pause/resume, push-to-talk). |
| `web/dashboard/src/components/LiveAssistant.tsx` (new) | Main live UI: large preview, LIVE + timer, view-ready chip, phase banner, transcript/answer, Tap to ask, toggles, indicators, collapsible "What the camera sees" and Diagnostics. |
| `web/dashboard/src/LocalWorkspace.tsx` | Same session logic; new layout (top bar with single Stop Live, start card, memory/history collapsible). |
| `web/dashboard/src/services/desktopTesting.ts` | `currentAt`/`quality` from acks (falls back to `stored` for old servers), ask outcomes, `submitAudio`, awaitable `speak()`, live `frame_id:null` accepted, `.wav` naming. Old `DesktopTesting` panel (advanced workspace) still works. |
| `web/dashboard/src/styles.css` | Appended scoped `wol-*` styles (responsive, focus-visible). |
| Tests | New `tests/test_live_selection.py` (7), `src/tests/voiceActivity.test.ts` (6), `src/tests/liveAssistant.test.tsx` (2), `src/tests/audioFixtures.ts`; one message regex updated in `desktopTesting.test.tsx`. |
| `tools/integration/verify_local.py`, `browser_probe.mjs` | `--webcam N` real frames (memory only), blurred-frame rejection check, `--hands-free` Chrome run with the consented recording as synthetic mic (`--use-file-for-fake-audio-capture`). |
| Docs | `ASSISTANT_API.md` (ack/ask fields, hands-free section), `INTEGRATION_GUIDE.md` §8 steps, this file. |

Session 1 (same day) changes remain: Paddle oneDNN env flag, `YOLO_OFFLINE=1`,
voice-priming fix, runtimes in ignored `data/runtime/detection` and `.venv-ocr`.

## Tests (automated; mocked inference/devices)

- Python `unittest discover -s tests` (PYTHONPATH `.;tests`): **215 OK, 18 skipped**
  (PostgreSQL suites need `MIRA_TEST_DSN` *_test DB; not created on the user's server).
- Dashboard `npm test`: **68/68**; `npm run build` OK; `node --check` OK; `git diff --check` clean.
- `.\start-worldoutloud.ps1 -CheckOnly`: PostgreSQL 18.6, Whisper, Qwen, TLS, "YOLO26n CPU, OCR enabled".

## Real verification (actual models)

- Real webcam (index 1) in-process: original selector 25/25 `blur`; calibrated
  25/25 usable (1 new, 2 heartbeat, 22 duplicate), median sharpness 47; σ3 and
  15 px motion copies 25/25 rejected.
- `verify_local --consent --webcam 1 --hands-free --browser` with YOLO26n + OCR on,
  isolated schema, port 8445, cleaned up — **passed**:
  - blurred webcam frame → `blur`, sharpness 2.4, `current_ready:false`
  - 21 real webcam frames: 21 current-ready, 4 stored, 17 duplicate; median sharpness 92
  - 2 current answers from **live, unsaved** frames 0.34 / 0.42 s old (Qwen cold
    15.1 s, warm 4.4 s; Whisper ~1.1–1.3 s); historical answer 5.5 s with perception
  - YOLO found 0 objects and OCR 0 text in that real view (camera view content; not an error signal)
  - Chrome hands-free (synthetic camera; consented recording looped as synthetic
    mic): 2 automatic questions, both 200, **max 1 concurrent**, phases Listening →
    Hearing → Thinking → Speaking; headless Chrome had a local voice ("Speaking answer");
    Stop Live deleted session, Start restored. Only network failure = canceled
    in-flight frame upload at Stop (intended).
  - Codex's synthetic-media browser check: pass (LIVE badge, memory summary visible).

**Not verified:** physical microphone, audible speakers/echo, real room noise,
camera index 0 (held by the user's running browser), the user's actual scene.

## Manual test for the user (physical devices)

1. Ctrl+C the running backend (PID 32948 at check time) — backend code changed;
   then `.\start-worldoutloud.ps1`. Hard-reload the tab if it was already open.
2. Consent → Start Live → allow camera, then microphone.
3. Expect LIVE + timer and the view chip **Ready · x s** within ~2 s.
   Cover the lens → "Too dark"; wave the camera → "Moving/Too blurry".
4. Wait for **Listening**, then ask "What is in front of me?" without clicking.
   Expect Hearing → Thinking → spoken answer → Listening again. Ask 3 times.
5. With speakers (not headphones) confirm the answer does not trigger a new question.
6. Toggle Hands-free off → Tap to ask → speak → Send question.
7. Stop Live → camera light off, mic indicator off, "evidence were deleted".
Report: Diagnostics values (sharpness/baseline, mic level/threshold/noise floor)
if any step fails.

## Remaining problems / risks

1. Physical acceptance pending (above). VAD thresholds (start 3× floor, min RMS
   0.01, 1 s end silence) are untested against real room noise and AGC.
2. Laptop speakers + echo: half-duplex prevents self-triggering, but no barge-in.
3. If no local voice exists for the answer language (e.g. Arabic on Windows),
   the answer is shown, not spoken; listening resumes.
4. Session expiry (15 min) replaces the session and restarts camera/mic (Codex flow).
5. Paddle oneDNN workaround and calibrated thresholds need Mira/Karim review.
6. Old backend must be restarted for any of this backend code to apply.

## Exact next steps

1. Run the manual test; tune `defaultVad` in `voiceActivity.ts` only from measured
   Diagnostics values; tune selection constants only from real-scene measurements.
2. Optionally measure CPU/RAM over 5 minutes live (YOLO+OCR on stored frames, Whisper, Qwen GPU).
3. Commit only with explicit user approval; staged files must exclude data/, models,
   `.venv-ocr`, `.env`, PEM files.

## Git status (uncommitted, nothing staged)

Modified (tracked): `.gitignore`, `README.md`, `backend/integration/{ocr_bridge,routes,service}.py`,
`backend/main.py`, `docs/{ASSISTANT_API,INTEGRATION_GUIDE,INTEGRATION_REPORT}.md`,
`tests/test_integration.py`, `web/dashboard/README.md`, `web/dashboard/src/{App,RealWorkspace}.tsx`,
`src/services/backendServices.ts`, `src/styles.css`, `src/tests/{backendServices.test.ts,ui.test.tsx}`.
Untracked: Codex's `backend/integration/local.py`, `start-worldoutloud.ps1`,
`tests/test_local_app.py`, `tools/local_app.py`, `tools/integration/*`,
`src/LocalWorkspace.tsx`, `src/components/DesktopTesting.tsx`,
`src/services/{desktopTesting,localSession}.ts`, `src/tests/{desktopTesting,localWorkspace}.test.tsx`;
Claude's `backend/integration/selection.py`, `tests/test_live_selection.py`,
`src/components/LiveAssistant.tsx`, `src/services/voiceActivity.ts`,
`src/tests/{voiceActivity.test.ts,liveAssistant.test.tsx,audioFixtures.ts}`; this file.
No commits, pushes, merges, branches or PR changes.
