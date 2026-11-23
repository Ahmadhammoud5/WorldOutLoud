# Live stability pass after the iPhone test (2026-11-23, evening)

> **Follow-up (same night):** the next iPhone test still showed dropped frames while moving, no warning at a plain
> white wall and a forgotten bottle label. Causes, changes and results:
> [REAL_DEVICE_FIXES.md](REAL_DEVICE_FIXES.md).

Branch `feature/web-responsive-ui`. Nothing here was validated on a physical iPhone. WorldOutLoud is a
prototype and must not be relied on for independent navigation.

## What the iPhone test reported
1. Many camera frames reported as dropped.
2. "My view is blurry" repeated during ordinary walking.
3. No warning when getting very close to a wall, a closed door or an object ahead.
4. A warm phone.

## How it was measured
* **Prerecorded-video tests** (`tools/integration/live_session_replay.mjs`). The real built web app runs in
  headless Chrome with phone emulation: 390×844, touch, back camera reported as "environment", 2× CPU
  throttle. It talks to the real backend and real models (YOLO26n, YOLOE, pose, face privacy, PaddleOCR,
  Whisper, Qwen3-VL, Piper).
  * The camera is a walking video (`tools/integration/make_walk_video.py`): 30 fps, gait bob, sway,
    tremor, motion blur, turns, approaches to a wall, two closed doors and a bag on the floor, and a bottle
    raised to read.
  * The "harsh" variant uses 1/12 s exposure and 1.6× shake. A frame-number barcode lets every upload be
    tied to the ground truth.
  * Some runs add a looped spoken question every ~26 s.
  * Recorded per run:
    * every upload's status and latency, the backend's reason and quality, and the warnings;
    * each warning's spoken outcome, from the app's own log;
    * browser main-thread load, and the camera's release at Stop;
    * laptop CPU, RAM and GPU.
  * Scored by `tools/integration/score_live_replay.py`.
* **Encoding micro-benchmark** (`tools/integration/measure_encode_cost.mjs`, 4× throttle).
* **Real-model checks:**
  * `evaluate_arabic_consistency.py` (40 answers);
  * `e2e_ai_improvements.py --long-side 960`: spoken questions, text memory recall at 1/3/5/10 minutes,
    and distance.
* **Mocked unit tests:** backend 397, web 118.

Limit: the rendered video did **not** reproduce the phone's blur. Only 1 of about 2,700 replay frames failed the
sharpness check, even with the harsh exposure. Real handheld frames alternate sharp and smeared in a way these renderings
do not. The blur and drop causes below therefore come from the code, plus measurements of each piece.

## Root causes and fixes

### Blurred frames were thrown away for warnings (causes 2 and 3)
**Cause.** The detector ran on every frame, but any frame below the blur thresholds was then treated as
"unusable": its detections were discarded and only whole-view looming remained. The thresholds were an
absolute sharpness floor, and a "motion blur" rule (below 40% of the stream's recent median). While
walking, many phone frames fall below them, so chairs, bags and doors went unnamed.

**Fix** (`service.observe`, `awareness.update`):
* Only dark frames skip object analysis.
* Blurred frames go through the same tracker, with the same two-frame confirmation. Severe blur keeps only
  detections with confidence ≥ 0.5.
* Frames are marked `degraded`; they are still never used as question evidence or stored.

### "My view is blurry" had no hysteresis (cause 2)
**Cause.** After any single clear frame, the browser reset its notice record and said "I can see again".
The next 3 s of blur then announced "blurry" again, so the 30 s repeat limit never applied.

**Fix.**
* The backend reports `limited` only when the view has *stayed* poor: dark, or severe blur, in 85% of the
  frames of the last 6 s, over at least 4 s.
* `services/limitedNotice.ts`, a pure tested function, says a notice at most once a minute, and says "I can
  see again" only after 2.5 s of clear view.
* Walking motion blur is never announced.
* Test: a 40 s walk alternating 4 s of blur with 0.5 s clear now produces one notice. Before, it produced
  one per cycle plus "I can see again" each time.

### The camera frame rate was lowered to 15 fps on phones (cause 2)
**Cause.** The previous pass asked phones for 15 fps to save power. iOS can then expose each frame for up
to 1/15 s indoors, which doubles motion blur compared with 30 fps. This is inferred from how iOS applies
the frame-rate constraint; it could not be measured here.

**Fix.** 30 fps on phones (24 in Low Power Mode). To keep the browser load unchanged, the supervisor
preview was capped at 8 fps on phones (measured: 12 → 8 brought main-thread load back from 60.5% to
54–57%).

### Portrait frames were uploaded at full 720×1280 (causes 1 and 4)
**Cause.** The previous pass kept 1280 px on the long side of portrait frames: 3.2× the pixels of the
earlier 405×720. That means more JPEG work on the phone, larger Wi-Fi uploads and longer analysis.

**Fix.** Live samples are 960 px on the long side. Full 1280 px is sent for 3 samples only when the laptop
reports `detail_wanted` (OCR saw text it could not read yet). Measured per sample:

| Size | Encode (4× throttle) | Upload size |
|---|---|---|
| 720×1280 | 37 ms | 123 KB |
| 540×960 | 26 ms | 71 KB |
| 405×720 (older build) | 15 ms | 48 KB |

In the replays, uploads went from 80–88 KB to 41–47 KB. The bottle label and the door plate were still
read at 960 px (OCR confidence 0.99 and 1.0).

### Busy rejections were counted as dropped frames (cause 1)
**Cause.** The single worker rejected a frame (429) whenever any short operation was running, such as a
question's frame selection, a speech plan or a history refresh. The phone counted that as "dropped". The
phone's counter also lumped together busy, network and failed analyses.

**Fix.**
* A frame now waits up to 0.6 s for a short operation. At most one frame waits, so there is no backlog.
* Developer tools › Frames separates: analysed, not saved to memory *by design* (duplicate/interval: still
  checked for obstacles), blurred but still checked, sent at full detail, and lost (laptop busy, network,
  analysis failed, slow encoding).

### Portrait geometry made obstacles look farther (cause 3)
**Cause.** Floor-contact nearness ("near" = contact in the bottom 12%), the walking corridor and left/right
were tuned on landscape frames. A portrait 16:9 frame sees 16/9 more vertically. With the phone at chest
height, tilted 15° down, "near" fired within about 2 m in landscape but only within about 1.3 m in portrait.

**Fix.** These rules use landscape-equivalent viewing angles (`awareness.view_factor`, `angular`). The
whole-view expansion estimator now analyses portrait frames at 108×192 instead of squashing them into
192×108; it was validated on known zooms to within ±0.03. Distance answers use the same correction.

### New hazards with the same words were silenced (found by the replays)
**Cause.** The speech arbiter suppressed any warning whose text matched one spoken in the last 8 s. A
closed door right after a wall ("Careful, something is close ahead." both times) was never spoken: 3 of 26
approaches in the 10-minute run.

**Fix.** Each alert id is a new hazard (the laptop already de-duplicates one hazard), so warnings are not
text-suppressed. Notices still are.

## Results (prerecorded-video tests, same videos and harness before and after)

| Run | Uploads/s | Lost | Upload | Ack median / p90 | Browser main thread | Approaches warned in time | Spoken |
|---|---|---|---|---|---|---|---|
| Before, mild video | 2.15 | 1/385 | 88 KB | 281 / 336 ms | 54.0% | 8/8 | not logged |
| After, mild video | 1.83 | 0/332 | 47 KB | 342 / 445 ms | 56.4% | 8/8 | 8/8 |
| Before, harsh + questions | 2.08 | 3/374 | 80 KB | 289 / 404 ms | 54.8% | 8/8 | not logged |
| After, harsh + questions | 1.85 | 4/332 | 41 KB | 337 / 420 ms | 57.7% | 8/8 | 8/8 |
| After, Low Power Mode | 2.24 | 1/402 | 41 KB | 316 / 362 ms | **22.5%** | 8/8 | 8/8 |
| After, 10 min, harsh + 10 questions | 1.80 | 5/1067 | 41 KB | 343 / 484 ms | 57.0% | 26/26 | 23/26 (silenced as repeats; fixed afterwards) |

* **Warnings.** Capture to start of speech for approach warnings was 0.84–0.90 s median, at most 2.0 s.
  Every approach warned at least 1.1 s before contact (median about 2.6 s).
* **False warnings** on the same sequences:
  * 7–10 per 3-minute run before and after.
  * A toilet and a refrigerator named while walking past them.
  * Three warnings while a bottle is raised to read it: the test image has a person beside the bottle, and
    the detector does not see the drawn bottle, so the "inspecting" rule cannot apply.
  * None while turning.
* **Questions:** all answered, in every run.
* **10-minute run:** backend memory reached a ceiling at about 1.3 GB, the camera was released at Stop, and
  there were no blur notices.
* **Server time.** Uploads per second were lower after the change, because acknowledgements were slower in
  those runs (server median 317–321 ms, against 233 ms in the first run on the same changed code). The
  laptop had under 100 MB of free RAM during those runs (Ollama, VS Code, WSL, Chrome). The cause was not
  isolated.

## Remaining limitations
* The real phone's blur rate, drop rate and temperature can only be checked on the iPhone. Please use
  Settings › Developer tools › Frames during the next test.
* Arabic speech recognition ran on Whisper Base in every run. The laptop's free RAM was too low for the
  Arabic Whisper model, so the transcriber correctly declined to load it. Close other applications before
  Arabic tests.
* The approaches are zoomed photos and drawings, not real walls with depth and lighting.

## Retest on the iPhone
See [PHONE_ACCESS.md](PHONE_ACCESS.md) (start with `-Lan`) and the checklist in
[IPHONE_TEST_IMPROVEMENTS.md](IPHONE_TEST_IMPROVEMENTS.md) §7. In addition:
1. Walk normally for two minutes. Expect no "my view is blurry". Developer tools › Frames should show
   "blurred but still checked" rising, while "lost" stays near 0.
2. Hold the phone upright and walk toward a chair. The warning should now come at about 2 m, not only at
   arm's length.
3. Walk to a wall, turn, and walk to a closed door. Both warnings should be spoken.
4. Use Live for 10 minutes with and without Low Power Mode, and compare how warm the phone gets.
