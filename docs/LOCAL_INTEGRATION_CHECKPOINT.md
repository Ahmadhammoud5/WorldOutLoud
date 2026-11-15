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

Remaining review finding: the backend can deliver two distinct obstacle alerts in
one frame, but `LiveAssistant.onAwareness` currently consumes only `alerts[0]`.
The second simultaneous warning can therefore be omitted. This is recorded for
the user's next improvements discussion; publication preserves the tested code.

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
