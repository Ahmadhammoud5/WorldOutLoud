# Real iPhone failures: frame drops while moving, plain white walls, bottle-label memory (2026-11-23, night)

Branch `feature/web-responsive-ui`, on top of checkpoint `ffd3a9b`. **Nothing here is validated on the physical
iPhone yet**: the retest at the end is the acceptance check. WorldOutLoud is a prototype and must not be relied on
for independent navigation.

Evidence types used below:
- **mocked**: unit tests;
- **real photos**: openly licensed Wikimedia Commons and COCO images, through the real models;
- **replay**: the real web app in headless Chrome with phone emulation, the real backend and models, and a
  rendered video;
- **phone**: your physical iPhone. There is none yet.

## 1. Frames reported as dropped while the camera moves

**What the app did when the camera moved:**
- **The preview froze.** It reused the laptop's face-privacy regions only while it could follow the camera's motion
  since the last checked frame (a ±20% search in an 80×45 thumbnail), and only while those regions were under 1.5 s
  old. Moving the phone, or a real Wi-Fi round trip, breaks either condition. Every such frame was *held*, not
  shown, and Developer tools listed it as "held". On the phone that looks like dropped frames exactly when the
  camera moves.
- **The camera chip said "Moving — hold steady".** It also said "Sample rejected: motion_blur" for every
  motion-blurred frame, although those frames are analysed for obstacles.
- **One slow upload blocked fresh frames for up to 20 s** (the upload deadline) before new pixels were sent.

**Measured in replay** (portrait 720×1280 moving-camera video from real photos, `make_motion_video.py`; Chrome
fake camera; 2× CPU throttle):
- The laptop itself did not drop frames while moving: 0 of 173 lost, 2.4 uploads/s, server about 175–200 ms per
  frame, whatever the movement.
- The phone-side causes above are therefore the likely ones.
- iPhone Safari's own load and the real Wi-Fi could not be reproduced here.

**Changes:**
- **Privacy mosaic instead of freezing.** When the view moved too far, or the server regions are 1.5–6 s old, the
  preview shows *this* frame as a coarse mosaic (16 blocks across the short side) with this frame's on-device face
  detections masked on top. Faces stay unidentifiable and motion stays visible. It still fails closed: with a
  detector error or no 2D canvas the frame is grey, and server regions older than 6 s stop the preview.
  `smoothPreview.ts`.
- **Upload deadline 6 s** after the first analysed frame (was 20 s). A timed-out sample counts as `network
  (timed out)` and the next sample uses new pixels. Recovery is unchanged: retries every 2 s for about 20 s.
- **Developer tools › Frames separates every outcome:**
  - analysed: clear, motion-blurred, blurred, plain surface, overexposed (all still checked for obstacles) and dark;
  - not saved to memory by design;
  - lost: laptop busy, network (timed out), analysis failed;
  - late (analysis more than 3 s after capture);
  - preview frames held per second, and frames shown as a mosaic per second.
- **Camera chip:** "Moving · obstacles still checked" instead of "Moving — hold steady".
- **The "Phone workload" line** now shows the camera rate that is really requested: 30, or 24 in Low Power Mode.

**Results (replay, same video and settings, before and after):**

| | Uploads/s | Lost | Preview fps while moving | Preview frames held/s while moving | Mosaic frames/s |
|---|---|---|---|---|---|
| Before | 2.43 | 0 / 173 | 5.5–7.4 | 0.2–2.0 | — |
| After | 2.30 | 0 / 162 | 7.3–7.8 | 0 | 0.1–4.0 (most during rapid rotation) |

With Wi-Fi-like conditions (150 ms added latency, 20 Mbit/s, and a 6 s network outage 30 s in; after the change
only):
- round trip 250–270 ms median;
- no preview frames held, and mosaic frames at 0.5–2/s while panning (6.5/s while the network was down);
- 3 uploads failed during the outage, and the first analysed frame came 0.6 s after the network returned.

Server time per frame was about 40 ms higher in the after run (free RAM 210 MB against 709 MB). The new plain-view
check measured 3.4 ms median (24 ms at most) per frame in the replay.

## 2. Plain white wall: no warning

**Why nothing was said:**
1. The object detector has no "wall" class.
2. Whole-view expansion needs image structure. Walking at a wall that fills the view gives no measurable expansion,
   because a uniform surface shows no change in scale.
3. The old flat-view cue needed a grey-level spread below 8 over the whole frame *and* a measured expansion just
   before. Real close walls have light fall-off, vignetting and shadows, so the spread is above 8.
4. The same frames fall below the sharpness floor and were labelled "blur", so a sustained wall view produced "My
   view is blurry".

**What RGB can and cannot do.** A single camera cannot measure the distance to a uniform surface. It can tell that
one plain surface fills the view, separately from blur (a blurred scene keeps its large bright and dark regions),
darkness and overexposure (clipped pixels). The camera's tilt adds real geometry:
- A phone at chest height pointing roughly level sees the floor from about 2–3 m onward (portrait vertical field of
  view about 65°, landscape about 50°).
- So a view filled by one plain surface while pointing level means a surface within about 2–3 m, in the way.
- Pointing up means a ceiling, and pointing down means the floor.
- A blank sheet held in front of the lens looks the same as a close wall. The warning therefore says "may".

**Alternatives considered and not added:**
- A monocular depth model, such as Depth Anything V2 Small (about 100 MB): on a uniform wall its output is a guess
  (there is nothing to infer depth from), and it competes with Qwen for the 6 GB of video memory.
- Safari has no depth API: no WebXR depth on iOS, no LiDAR.
- Karim's native app could use ARKit scene depth on LiDAR iPhones, or AVFoundation depth from the dual cameras. That
  is the reliable route to metric distance, but it is not implemented, and `mobile/` was not modified.

**Changes:**
- **`surface.py`:** an illumination-robust plain-view test.
  - It splits a 128-px view into 10×6 cells and fits a smooth (quadratic) lighting surface to the cell means.
  - A cell is plain when its fine detail is under 2.5 grey levels and its mean is within 8 of the lighting fit.
  - The view is plain when 85% of all cells and 90% of the central cells are plain, and overexposed when 35% of
    pixels are clipped.
  - It takes about 3 ms per frame (median in the replay).
- **Labels:** plain frames are labelled `plain`, never "blur", and overexposed ones `bright`. A sustained plain view
  says "I can only see a plain surface. I can't see what is ahead." (at most once a minute).
- **Phone sensors (`deviceMotion.ts`):** camera elevation from `DeviceOrientation` and movement from `DeviceMotion`.
  iOS asks permission once, from the Start tap, and only two numbers per sample are sent.
- **Warning (`AwarenessTracker.plain_surface`):** "Careful, a wall or another plain surface may be directly ahead."
  (also in French and Arabic). It needs one plain surface filling a forward view, plus one of:
  - the camera pointing level;
  - without tilt, a measured expansion just before;
  - without tilt, the phone moving while the surroundings left the view.

  It never warns when the camera points up or down. It needs 2 consecutive plain frames, or 1 when the camera is
  level and an expansion was measured. It is said once per situation (re-armed after 2 s of a non-plain view) and
  shares the 8 s wall/door cooldown.

**Results** (`evaluate_plain_surfaces.py`, real photos):

| Test | Result |
|---|---|
| Plain wall and door views (14 windows chosen by edge density, labelled by eye) | 14/14 plain |
| Close real white-wall crops | 3/3 plain |
| 166 corridor/door photos | 0 plain |
| Same photos, defocused 8 px / motion-blurred 61 px | 0 plain |
| Same photos, defocused 16 px (extreme) | 1 plain |
| Same photos, overexposed 3× | 0 plain, 136 overexposed |
| Sky windows | 4/6 plain (tilt needed to rule out) |
| Walls with an edge, corner or object | 5/8 plain |
| Approaches (3 s zoom into each plain window, 2.5 samples/s), camera level | 14/14 warned, on the first plain frame |
| Same, no tilt reading | 12/14 warned, 0.4 s after the view became plain |
| Same, camera tilted up 50° (ceiling) | 0/14 warned |

A zoom into a still photo is not a walk: there is no parallax, no auto-exposure change and no focus change. An
iPhone walking test is required.

**Remaining limitations:**
- Without the tilt permission, a wall approached straight on with nothing else in view is not warned about. Only "I
  can only see a plain surface" is said, after about 4 s.
- A blank sheet of paper or a large poster held close looks like a wall.
- Glass doors and mirrors are not plain and are not covered.
- No distance is ever stated.

## 3. Bottle-label memory

**Why the label was not recalled** (from the code path; the session was deleted, so no stored data was left):
1. **Screen lock.** The app did not keep the screen awake. iPhone auto-lock (often 30 s or 1 min) hides the page,
   and the app then stops Live and deletes the session and all its memory. Waiting a minute to ask is enough to
   lose everything.
2. **Discovery.** Memory OCR ran only on the first frame of each new scene. That was usually the frame of the bottle
   still being raised and blurred. The steady frames that followed were duplicates and were never read. Re-reading
   needed the first OCR to have seen fragments of text.
3. **Queue.** While the camera moved, generic new views replaced the waiting bottle frame in the single OCR waiting
   slot.
4. **Present tense.** "What *is* written on the bottle?" went to the current view, where the camera now showed
   something else.
5. **Labels.** "What did the label say?" did not match text stored on a bottle.
6. **Room-sign confusion.** A real label with analysis figures ("45", "42", "165") was stored as a room sign.

**Changes:**
- **Screen Wake Lock** while Live runs. Developer tools shows its state, and the app tells the user to set Auto-Lock
  to Never if the phone refuses.
- **Targeted reading.** When a text-carrying object (bottle, cup, book, phone, laptop, TV…) is detected in a steady,
  usable view, its region is read enlarged (up to 2.5×, 960 px). This happens at most every 3 s, with priority over
  generic new views. The phone sends full-detail frames for 2.5 s as soon as such an object is seen, without
  waiting for a low-resolution read to succeed.
- **Present tense:** answered from memory when the named object is not in the current fresh view and memory holds
  matching text.
- **Labels and room signs:** "label" questions match product text, and text on a product is never a room sign.

**Results.**

*Reading (real photos, real YOLO26n and PaddleOCR, `evaluate_bottle_reading.py`, 540×960 and 720×1280 phone
frames):*
- Printed labels were read and attributed to the bottle: "HOT SPRINGS THERMAL WATER … Mineral Content … ARKANSAS",
  "59c Nursmatic CLEAR PLASTIC NURSER …" and "MOP 28/ … Bottle 5% Government Tax".
- Region reads took 0.4–2.6 s against 0.6–6.0 s for the whole frame, with similar accuracy on these large labels.
- The vertical brand name "Vitalis" was not read in any mode.
- Embossed glass gave nothing, so nothing was invented.
- A museum catalogue number beside a bottle was read but not attributed to the bottle.

*End to end (`e2e_bottle_memory.py`).* Real backend and models. The jug photo was streamed as the phone streams it
(portrait, about 2.5 samples/s, full detail when asked): raised with motion blur, held 2.4 s, then the camera
panned across 20 other real scenes, some with their own text. The questions were spoken, in English with the
Windows voice and in Arabic with Piper. The user never asked to save anything.

| When | Question (what Whisper heard) | Answer | Source |
|---|---|---|---|
| 1.0 min | "What was written on the bottle?" | "About a minute ago, I read text on a bottle. It said "WATER calcium THERMAL … ARKANSAS …"" | memory |
| 1.0 min | "What is written on the bottle?" (present tense) | same | memory |
| 1.2 min | "شو كان مطوب على القانينة" (misheard) | "قبل دقيقة تقريبًا، قرأت نصًا على قنينة. كان مكتوبًا عليها: «WATER calcium THERMAL …»" | memory |
| 1.2 min | "شمتواب على القنينة اللي شفناها" (misheard) | same | memory |
| 5.2 min | "What did the label say?" | "About 5 minutes ago, I read text on a bottle. It said …" | memory |
| 5.3 min | "ما ذا كان مكتوب على الزجاجة" | "قبل 5 دقائق تقريبًا، قرأت نصًا على قنينة …" | memory |
| 5.2 min | "What did I read a minute ago?" | the sign read about a minute earlier, which is correct for that question | memory |

- **Database:** PostgreSQL held one event linked to the bottle, with confidence 0.98, and separate events for the
  signs in the other scenes.
- **Frames:** none lost in 705 uploads. 112 were sent at full detail while readable objects were in view.
- **Answer time:** 0.1–2.3 s from memory, with one at 8.3 s.
- **Defects found and fixed after this run:**
  - the label was stored as a "room sign" because of its figures;
  - the full 35-word label was read out (spoken quotes are now cut to the first 14 words, followed by "…").
- **Whisper:** it ran the Base model throughout, because laptop RAM was too low for the Arabic model.

## 4. Regression (this pass)
- Backend: 415 tests OK, 19 skipped. That includes 18 new tests in `tests/test_real_device_fixes.py` and
  `test_event_memory.py`, plus the privacy, LAN security and cleanup tests.
- Web: 122 tests OK, including new tests for the tilt sensor and the preview mosaic. TypeScript compiles and the
  production build succeeds.
- Responsive and accessibility layout check (`check_responsive.mjs`, 52 views): no overflow, no small targets, no
  covered controls, no page errors.
- `pip check`, `node --check` and `git diff --check` are clean.
- Note: run the web tests from PowerShell (`npx vitest run`). Under Git Bash's `/c/...` path, Vitest loads itself
  twice and every file fails with "failed to find the current suite".

## 5. Retest on the iPhone
Start with `.\start-worldoutloud.ps1 -Lan` (see PHONE_ACCESS.md). At Start, allow camera, microphone **and Motion &
Orientation**. Then check Settings › Developer tools.
1. **Moving camera:**
   - pan slowly, pan fast, walk, and turn the phone;
   - the preview should keep moving (a coarse mosaic while moving fast), and "lost" in Frames should stay near 0;
   - note the Frames line and the "Camera preview" mosaic and held counts.
2. **White wall:** hold the phone upright, pointing level, and walk slowly toward a plain wall from about 3 m. You
   should hear "Careful, a wall or another plain surface may be directly ahead." once.
   - Repeat with the phone pointing at the ceiling: there should be no warning.
   - Hold a white sheet close to the lens: a warning is possible, and that is a known limitation.
   - Note "Screen awake / tilt sensor" and "Why no warning".
3. **Bottle:**
   - Show a labelled bottle steadily for 2–3 s, then look elsewhere for a minute.
   - Ask "What was written on the bottle?" and "What is written on the bottle?", then the same in Arabic.
   - Ask again after 5 minutes.
   - The screen must stay on: Developer tools should show "Screen awake: on". Otherwise set Auto-Lock to Never.

## 6. Remaining work and tests that need the iPhone

- Everything above, on the physical iPhone over your Wi-Fi.
- iOS behaviour to confirm: the Motion & Orientation prompt, Wake Lock (Safari 16.4 or later, and possibly not in
  Low Power Mode), the preview mosaic frame rate, and warmth.
