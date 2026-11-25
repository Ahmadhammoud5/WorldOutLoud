# iPhone test follow-up: warnings, Arabic, text memory, distance, phone load (2026-11-23)

> A second iPhone test found regressions in this work. Frames were dropped, "blurry" was repeated while
> walking, and warnings were missed close to walls and doors. They were fixed the same evening; see
> [LIVE_STABILITY.md](LIVE_STABILITY.md). The phone settings below changed: 30 fps on phones and 960-pixel
> samples.

Branch `feature/web-responsive-ui`. Real iPhone Safari test over LAN found: missed warnings at walls,
closed doors and close objects; intermittent English answers in Arabic mode; text on bottles and other
objects not recalled; no useful distance answers; a warm phone. Each problem was traced, changed and
measured below. Measurements are from this laptop (RTX 3060 6 GB, i7-12650H) with real models unless
marked *mocked* or *emulated*. **Nothing here was validated on a physical iPhone**; see the checklist at
the end. WorldOutLoud is not a mobility aid and is not certified for independent navigation.

Tools (all outputs in ignored `data/audit/`):
`tools/integration/evaluate_close_hazards.py`, `evaluate_arabic_consistency.py`, `e2e_ai_improvements.py`,
`profile_web_workload.mjs`, `check_responsive.mjs`. Unit tests: `tests/test_ai_improvements.py` (mocked).

## 1. Obstacle warnings

### Why close obstacles were missed (measured, not guessed)
The old scenario tool stopped approaches at 0.9 m and skipped the frame-quality check, so the last metre
was never exercised. A new tool runs the production path (browser-like JPEG → sharpness check →
`SessionWorker.observe` with real YOLO26n, pose, motion, YOLOE) on approaches down to 0.25 m with
handheld sway, at 2.5 and 1.25 frames/s, camera direction declared and unknown. Baseline: **38 of 44
approaches missed, including every wall and closed door, also with the direction declared.** Causes:

1. **Camera direction defaulted to "unknown" in the web app.** Named warnings and wall/door looming require
   "camera faces where I walk"; with the default only a box filling 60% of the view could warn.
2. **Approach (looming) was measured from tracked corners.** Plain walls and doors have few: frames were
   "few background features" or "inconsistent motion" even with a real 3–6% expansion, so looming never
   accumulated.
3. **The last metre was discarded.** A wall or door filling the view is low-texture; its sharpness fell
   below the "blur" floor and the frame skipped hazard analysis entirely (and could say "my view is blurry").
4. **Looming needed 3 agreeing frames within 1.6 s**, which slower phone upload rates may never deliver.

### Changes
* **Automatic camera direction** (default): the browser reports a phone's back camera as `environment`;
  that is treated as pointing where the user walks. Laptop webcams stay "unknown". Settings offer
  Automatic / Where I walk / Not sure. Help text updated.
* **Dense whole-view expansion** (`motion.ExpansionEstimator`): the previous frame is zoomed by candidate
  factors and phase-correlated with the current one (sway absorbed); the strongest peak gives the
  expansion, a weak peak means "unknown". Validated on known zooms: within about ±0.03 for walls, doors
  and rooms; pans ≈1.00; ~10 ms CPU. A Fourier-Mellin estimate was tried first and **rejected** (it did
  not recover scale). Masking detected objects out of the estimate was tried and **rejected** (it
  destroyed the correlation); instead a large central non-obstacle object (bottle, phone, book…) means
  "inspecting", and looming is suppressed for 1.5 s.
* **Bright blurred frames still carry whole-view warnings** (never object names). **Flat-view cue**: the
  view becomes one featureless surface within 3 s of measured approach → "something is close".
* Two agreeing frames, window following the real frame rate, time to contact ≤ 3.0 s (2.5 s missed a
  1.25 frames/s wall by 0.01 s). Without a declared/automatic direction only "Careful, something is close."
  (no name, no direction). Doors are never called open or closed (still not separable reliably).
* **Diagnostics per frame and per warning**: detected → proximity evidence → confirmed → generated
  (`awareness.hazard`, `why_silent`, expansion), delivered (browser log with capture→receipt ms) and played
  (speech start ms after capture), in Settings › Developer tools.

### Results (synthetic sequences of real photos and drawings; not physical-world validation)
| Approaches (to 0.25 m) | Before: timely / late / missed | After |
|---|---|---|
| Walls (12) | 0 / 0 / 12 | 10 / 2 / **0** |
| Closed doors (12) | 0 / 0 / 12 | 12 / 0 / **0** |
| Bag on the floor (8) | 4 / 0 / 4 | 8 / 0 / **0** |
| Chair (4) | 2 / 0 / 2 | 4 / 0 / **0** |
| Open doors (8, walking through is not a collision) | 0 / 0 / 8 | 4 / 0 / 4 |

"Timely" = first warning ≥ 1 s before contact. Holds, pans and hand shake: no expansion-based false
warnings. Remaining false warnings come from the unchanged furniture rule (a couch or refrigerator framed
at the bottom of a photo, bags on tables: 8 before and after on the same sequences) and from bringing a
*drawn* labelled bottle close (YOLO does not recognise a drawn bottle, so the "inspecting" rule could not
apply; real bottles are a COCO class). Median production analysis per frame: 103 → 115 ms.

## 2. Arabic answers

**Cause, measured** (`evaluate_arabic_consistency.py`, real Qwen3-VL 4B through the production prompt and
streaming, 20 questions × 2 runs): 36/40 stayed Arabic; **all 4 failures were questions asked after English
conversation turns** (deterministic, both runs), and Qwen copied the English phrasing ("I can see a couch…").
Whisper is forced to Arabic by the hint and was not the cause; English OCR text, long descriptions, Levantine
wording and follow-ups stayed Arabic. In real use this happens after a language switch, because the session
(and its history) survives the switch.

**Changes**: earlier turns in another language are left out of the prompt context; a final language rule
(also in Arabic) sits just before the spatial rule; every streamed sentence is checked before it is spoken
(`backend/integration/language.py`, script- and function-word based, quotes/OCR/brand names allowed); a
whole answer in the wrong language is rewritten text-only by the same loaded model (names, numbers, quoted
text kept; 0.58 s median, same context size so no reload) or replaced by a fixed sentence in the right
language. The session language is authoritative unless the question explicitly asks otherwise; the response
`language` is now the answer language, so the voice matches the text.

**After**: 40/40 Arabic, 0 non-Arabic sentences released to speech, median 0.72 s (0.76 before). Rewrite
check: 6/6 English answers rewritten into Arabic with names and numbers kept.

## 3. Automatic text memory
OCR already turned any readable text into events, but (a) answers always said "I saw a sign", (b) nothing
recorded which object the text was on, (c) while two OCR jobs were pending, new views skipped OCR.
Changes: the YOLOE pass that already ran for doors (only on frames with readable text) now also yields the
**object the text is written on** (smallest detected bottle/box/can/jar/cup/book/label/sign/door/paper/screen
containing most text lines, else unknown); **printed facts** (quantities, expiry and other dates) are stored
exactly as read, and a date is explained only when unambiguous (`12/2027` → December 2027; `03.11.2026` is
quoted); a view that arrives while OCR is busy waits for the next slot (newest wins). Retrieval prefers text on
the object named in the question (en/fr/ar, Arabic prefixes such as عالقنينة), answers "I read text on a bottle.
It said …", "the date printed on a bottle was …", asks which one when several match, and says "I read …, but
I couldn't tell what it was written on" when no object was detected. Retention: events (and their protected
frames) are kept for the whole session (15 minutes, newest 60 events); near-identical readings merge.
Real checks: OCR read English labels in all three session languages (confidence 0.97–1.0); a real COCO
bottle with a printed label was associated with "bottle" and read as "MINERAL WATER 500 ml"; real door
photos: "641A" and "P.19" associated with detected doors, EXIT signs with "sign". As measured before, the
door detector finds only some doors, so many door texts remain "unknown object".

**Defects found by the end-to-end run (§6) and fixed**:
* YOLOE detected both the bottle and its label, and the smallest box (the label) won: the text was stored
  as "on a label", and "what was written on the bottle?" found nothing. A detected label inside a detected
  product box now means text on that product. A bare label, where the product wasn't detected, is offered
  for product questions as "couldn't tell what it was written on".
* "500 ml" was taken for a room number, so the bottle text became a "room sign" and answered door
  questions. Quantities and dates are now removed before room-number detection.
* The door plate "641A" (one letter, so a "fragment") was merged into the bottle reading seen 4 s later.
  Readings recorded on two different detected objects now stay separate. Text recorded on a bottle, box or
  screen is never considered door-like.
* Levantine "شو آخر شي قريته؟" ("what's the last thing you read?") was not treated as a memory question.
  قريت/قرأت forms are now recognised, as whole words only, so قريب ("near") is unaffected. The colloquial
  spelling "قانينة" is accepted for bottle.

## 4. Distance and proximity questions
Evaluated: known-size geometry (needs the focal length; browsers do not expose it, and it changes with
model, orientation and zoom), monocular depth models (download, VRAM next to Qwen, metric variants assume
other cameras), browser depth (Safari exposes no LiDAR/ARKit depth to JavaScript), ground-plane geometry
(needs camera height and pitch). None could be calibrated or validated against known distances here, so
**metric distance is rejected**. Implemented `backend/integration/spatial.py`, sharing the warnings' rules
(`awareness.floor_proximity`, `NEAR_FIELD`, approach history, looming): "fills most of the view" → very close;
floor contact low/lower/high in a forward view (floor-standing objects only) → nearby / fairly close /
farther; approach evidence → "seems to be getting closer"; otherwise "I can see it, but I can't reliably tell
how far away it is". Doors and walls use one YOLOE pass, only for such a question. Every relative answer adds
"I can't measure the exact distance"; an undetected object falls back to the VLM with the existing
unknown-distance guard. Qwen never produces the measurement.

The real-model probes found the fallback adding nearness from the image impression ("The table is in front of
you, close to your position" for a table the detector missed). The prompt now asks for position only. The
guard also removes any sentence that claims nearness to the user ("close to you", "is near", "proche de vous",
"قريبة منك"), unless that sentence states the distance is unknown. Nearness between objects ("near the window")
is kept. Answers measured with real models (photo held as the camera view):

| Question | Camera direction | Answer | Level |
|---|---|---|---|
| How far is the chair? | where I walk | The chair appears fairly close. I can't measure the exact distance. | B (floor contact) |
| How far is the chair? | not sure | I can see the chair, but I can't reliably tell how far away it is. | C |
| How far away is the person? | either | I can see the person, but I can't reliably tell how far away they are. | C (ambiguous) |
| Is the table close to me? (not detected) | where I walk | I can't tell how far away it is. | C (VLM + guard) |
| How far is the door? (not detected) | where I walk | I can't tell how far away it is. It is ahead, centered in the view. | C (VLM + guard) |
| À quelle distance est la porte ? | where I walk | Je ne peux pas dire à quelle distance se trouve la porte. Elle est au milieu, devant vous. | C |

No answer contained a number.

## 5. Phone workload (warming)
Profile (`profile_web_workload.mjs`, Chrome phone emulation 390×844, 4× CPU throttle, fake camera, fixture
backend; browser work only — Safari exposes no temperature): the on-device supervisor preview (full-res
draw + BlazeFace every 2nd frame + full-res backup copy + motion, budget up to half the main thread) was the
main load. Also found: portrait frames were shrunk to 405×720 before upload (labels unreadable).

| | Main thread busy | Script | Preview | Camera | Uploads |
|---|---|---|---|---|---|
| Before | 52.6% | 38.8% | 18 fps | 1280×720 @ 20 | 2.5/s |
| After | **38.0%** | **24.7%** | 10 fps (cap 12) | 1280×720 @ 15 | 2.5/s |
| Low Power Mode | **14.9%** | **5.6%** | off (server-redacted frames) | 960×540 @ 10 | 2.5/s |

Changes: preview capped at 12 fps on touch devices (20 desktop), paused when off screen; camera asked for
15 frames/s on phones; backup copy every 6th frame; diagnostics written twice a second; portrait frames keep
1280 on the long side; Low Power Mode setting. Face privacy unchanged and fail-closed in every mode. After
Stop Live no camera stream or video element remains (profiled). Settings › Developer tools shows the phone
workload (camera fps, uploads/s, KB/s, preview fps, JS heap where available).

## 6. End-to-end run (real backend, spoken questions)
`tools/integration/e2e_ai_improvements.py` drives a disposable loopback backend (real YOLO26n, YOLOE, pose,
face privacy, motion, PaddleOCR, Whisper, Qwen3-VL 4B, Piper) through the phone's HTTP API at 2.5 frames/s.
It keeps uploading the view while a question runs, as the phone does. Questions are spoken audio: Arabic
and French from the project's Piper voices, English from the Windows voice. Four runs were made. Each run
found defects, which were fixed (§3, §4, and the two below) before the final run
(`data/audit/e2e-ai-improvements-final.json`).

Fixed from these runs:
* **"No usable camera frame" after a language switch.** Frames queue behind a question's own work, such as
  model loading after a switch. The view the user asked about could then age past 3 s. Freshness for a
  question is now measured from the moment it reached the server, for at most 30 s; the newest frame
  still wins. Part of the earlier failures was the harness itself: it synthesized the question audio after
  refreshing the view.
* **"صف المكان بالتفصيل" ("describe the place") was routed to memory.** The past-tense marker كان ("was")
  matched inside المكان ("the place"). It is now matched only as a whole word.

**Final run**
* **A. Wall, 2.5 frames/s, back camera:** "Careful, something is close ahead." at 2.8 s before contact.
  Frame upload to acknowledgement was 218–1531 ms (median about 310 ms).
* **B. Closed door:** "Careful, there's a door ahead." at 2.8 s before contact.
* **C. Arabic and language switches (16 spoken questions):** EN→AR, AR→FR→AR and AR→EN.
  * 16/16 answered.
  * Every Arabic answer and every streamed sentence was Arabic (sentence tags and script check), each
    with Piper Arabic audio.
  * The French answer was French.
  * No language corrections were needed.
  * Answer time 1.3–2.7 s; 7.1 s for the first question after switching back to Arabic.
  * Switches took 2.7–6.9 s.
* **D/E. Text memory.** The door photo and the bottle were each shown for about 2 s and never "saved".
  * The bottle was stored as text on a **bottle** ("MINERAL WATER 500 ml", quantity "500 ml").
  * The door photo was stored as text on a **door** ("641A").
  * Recall at 1/3/5/10 minutes, 16 questions in Arabic and English: **15/16 correct**, for example
    "About 10 minutes ago, I read text on a bottle. It said "MINERAL WATER 500 ml"." and
    "قبل 10 دقائق تقريبًا، رأيت لافتة على باب. كان مكتوبًا عليها: «641A»."
  * The miss: Whisper heard القنينة ("the bottle") as القناة ("the channel").
* **F. Distance:** see §4.

**Important limit, Arabic speech recognition.** In every run the laptop had only about 1.5 GB of free RAM
(Ollama about 6 GB, VS Code, WSL/PostgreSQL). The transcriber therefore correctly declined to load the
Arabic Whisper-small model and used Whisper-base (`speech_model: faster-whisper-base`). Base transcribed
the synthetic Arabic voice poorly: "كم كرسي في؟" became "كو سيفي", and مكتوب became متوب or مطوب. The answers
were then correct Arabic about a misheard question. Before Arabic testing, close other applications so the
Arabic model can load. Each answer shows "Heard by Whisper Small/Base", with a note when the Arabic model was skipped. Real human Arabic speech was
not tested.

## 7. Repeat on the physical iPhone (not done here)
1. Start with `-Lan`, pair, Start Camera; Settings › Developer tools: camera direction must read
   "forward (automatic)". Arabic answers should say "Heard by Whisper Small" (Base means low laptop memory).
2. Walk slowly toward a plain wall and a closed door (with a spotter, holding the phone at chest height).
   Note where the warning comes. Developer tools › warning log shows capture→receipt and speech start.
3. Arabic: switch to العربية, ask 10 questions (current view, colours, counting, "شو كان مكتوب عالباب؟").
   Every answer must be Arabic.
4. Show a bottle with a label for 2–3 s without saying anything. After 1, 3, 5 and 10 minutes ask "What was
   written on the bottle?", "شو كان مكتوب عالقنينة؟" and "What was the capacity?".
5. "How far is the chair?" with the phone pointing where you walk: expect a relative answer or "I can't tell",
   never a number.
6. Use Live for 10 minutes with and without Low Power Mode and note how warm the phone gets.
7. Lock the phone: Live must stop and the camera indicator must go off.
