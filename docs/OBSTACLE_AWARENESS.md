# Assistive awareness: proactive obstacle warnings and concise answers

Updated 2026-11-15 on `integration/full-system` (uncommitted). §7 describes the v3
upgrade (person verification, camera motion, near-field wording, both simultaneous
warnings spoken) and the detector benchmarks.

**This is not a certified mobility or collision-avoidance aid.** It reports what
a camera detector sees. It never says a path is clear or safe, and it does not
replace a white cane or a guide dog. Test only supervised and stationary, with
consenting sighted participants. Nobody walks toward a hazard to test it.

## 1. Why real alerts failed (diagnosed on this laptop, 2026-11-15)

The full chain was traced: camera → fresh frame → quality check → detector →
evidence → confirmation → decision → browser → speech.

| # | Failure point | Evidence | Fix |
| --- | --- | --- | --- |
| 1 | **Wrong or unusable camera.** The app asked the browser for *any* camera. The Integrated Camera delivered pure-black frames (brightness 0) and then failed with `NotReadableError`; the Logitech C270 USB webcam worked (1280×720, brightness 131). | Chrome per-device probe; the Windows PnP list showed both cameras OK and no app holding them, which is consistent with a camera privacy key, shutter or firmware switch. | Automatic fallback to any working camera, a camera choice in Settings (remembered locally), "Camera in use" in Diagnostics, and a black-image explanation in the limited-awareness message. |
| 2 | **Silent degraded perception.** Dark, blurred or stalled frames made awareness "unavailable", shown only as a small chip. | Code path; first real capture was 12/12 frames `dark`. | After 3 s the app **says** "Obstacle awareness is limited: …" (dark / blurred / no new images), then "restored". At most every 30 s. |
| 3 | **Confidence 0.5** (the memory detector's) gated alerts. | Real C270: a clearly visible person scored 0.40–0.43. | Separate awareness pass at 0.25 with per-class floors (chair 0.30, person 0.35, most others 0.35–0.40); 2-of-3 frame confirmation keeps flicker out. |
| 4 | **15 s suppression per label and direction** muted new objects. | Your report; code. | Per-object announcement with re-identification (same object lost and re-found, even after a camera pan) instead of class-wide suppression. |
| 5 | **Warnings dropped:** a 3 s spacing dropped the second warning; a notice could block a warning; at most 2 alerts per frame were *marked* announced but not delivered. | Scenario video: the chairs scene produced no speech. | Queue of 2 warnings (spoken in turn, expire after 6 s); notices never block warnings; only delivered alerts are marked announced; identical sentences merged. |
| 6 | **Warning held forever while the microphone "heard" speech** (a tester talking). | Code. | Held at most 2 s, then it interrupts the recording ("A warning interrupted your question"). |
| 7 | **OCR stalled the obstacle loop.** Every saved frame ran OCR (1.5–3.7 s) on the shared worker. | Real C270: repeated 1.7–3.7 s gaps in the first 20 s after Start. | OCR runs beside the worker (bounded queue of 2) and is skipped on 10 s "heartbeat" re-saves. Afterwards only the first frame was slow (1.8 s warm-up). |
| 8 | **Warning tone possibly silent.** The audio context was created outside a click (browser autoplay policy). | Code. | Primed by the Start Live / Test clicks; state shown in Diagnostics. |
| 9 | **Turning to a plainer scene looked like motion blur for ~2 s.** | Awareness verification. | The blur baseline restarts on scene change or stall (session 3c). |
| 10 | **First French/Arabic warning took 3–4 s** (Piper voice loading). | Scenario video. | Voice warmed at session start and on language change: 0.4 s afterwards. |

## 2. How the awareness layer works now

The layer is `backend/integration/awareness.py`. It runs on every
quality-checked live frame, at about 1.6–2 analysed frames per second on this
laptop. It reuses the loaded YOLO26n (~30–100 ms per frame depending on load).
Qwen is never in this loop.

- **Classes** (people are named only after pose verification, §7). Obstacle-like COCO classes: person, chair, couch, bench, table,
  bed, plant, suitcase, bag, bicycle, motorcycle, car, bus, truck, dog, cat,
  toilet, refrigerator, fire hydrant. TV, laptop, cups and similar are
  background.
- **Likely forward area.** The box centre lies in the central 25–75% of the
  width (or overlaps it by ≥ 8%), and the box reaches the lower half (or covers
  ≥ 8% of the image).
- **Confirmation and freshness.**
  - A warning needs ≥ 2 of the last 3 usable frames, including the current one.
  - Tracks expire after 2.5 s without a match.
  - A gap of more than 2.5 s between usable frames resets everything.
  - Black, dark or blurred frames add no evidence and report `unavailable`.
- **Announcement.**
  - Each object is announced once; up to 2 per frame, the rest on the next
    frames.
  - Approaching first, then centre, then larger boxes.
  - "Appears to be getting closer" requires steady growth (≥ 1.4×) over three
    frames, a steady camera and an uncut box (§7). It is not a distance.
- **Wording.** "Ahead" only after *Camera faces where I walk*; otherwise "center
  / left / right of the camera view".

  | Language | Forward-facing camera | Camera view |
  | --- | --- | --- |
  | English | "Careful, a chair is in the center ahead." | "Careful, a chair is in the center of the camera view." |
  | French | "Attention, une chaise se trouve juste devant." | "Attention, une chaise au centre de l'image." |
  | Arabic | "انتبه، في كرسي قدامك." | "انتبه، في كرسي بنص الصورة." |

- **Diagnostics.** Every candidate on the latest frame shows its decision: not an
  obstacle type, confidence too low, outside the forward area, confirming 1/2,
  WARNING, already announced, queued, or merged. Labels and positions only; no
  images are logged.

**Not detectable by this layer:** doors, boxes, walls, stairs, steps, curbs and
drop-offs (no such COCO classes). Qwen can answer *questions* about doors (§4).
These options were researched but not downloaded:
- open-vocabulary detection (e.g. YOLOE / YOLO-World with "box, stairs, door"
  prompts): needs new weights and a CLIP text model;
- monocular relative depth (Depth Anything V2 Small): relative only, extra
  CPU/GPU;
- LiDAR on supported iPhones (§5).

None is justified until supervised tests show which hazards matter most.

## 3. Voice-first behaviour

- **Warnings speak automatically.** English uses the local voice; French and
  Arabic use offline Piper, warmed at start. A quiet two-tone cue, vibration
  where supported, and an assertive screen-reader alert accompany them.
- **Priority:**

  | While… | A warning… |
  | --- | --- |
  | an answer is playing | interrupts it (the answer stays on screen; "Speak again") |
  | a question is being processed | plays first; the answer waits for it to finish |
  | the user is speaking | waits at most 2 s, then interrupts the recording |
  | another warning is playing | queues behind it (at most 2 queued) |

- **No overlap or feedback.** The microphone is muted during every warning or
  notice and for 400 ms afterwards.
- **Known limitation, measured.** A question spoken *while a warning plays* is
  not captured (the microphone is muted). The page says so in the phase line.
  Barge-in is unsafe: Windows speech output bypasses Chrome's echo cancellation.
- **Test warning sound** plays the real tone and a fixed server phrase ("Warning
  sound test. This is not an obstacle warning.") and reports whether playback
  actually started and finished.

## 4. Answers

The concise, task-aware prompt, the detector-grounded path answer and the safety
guard from session 3c are kept. Measured: 18 questions; median 11 words; 0
invented distances; 0 uncaveated "clear" claims.

Door questions on real photos:
- **Open doors:** "Yes, the door is open." / "Oui, la porte est ouverte." /
  "نعم، الباب مفتوح."
- **No door in view:** "No door visible in the image." in all three languages.

Descriptions now use image positions, never nearness.

## 5. iPhone LiDAR depth (investigated, not implemented; Karim's module)

Karim's capture uses `AVCaptureDevice.default(.builtInWideAngleCamera, …)`
(`mobile/WorldOutLoud/Services/Camera/CameraSessionController.swift:74`) and an
`AVCaptureVideoDataOutput` delegate that encodes JPEG
(`Services/Camera/CameraFramePipeline.swift`). The compatible path keeps that
architecture:
1. Discover `.builtInLiDARDepthCamera` (iOS 15.4+, LiDAR Pro iPhones only) with
   `AVCaptureDevice.DiscoverySession`. Fall back to the current device
   elsewhere, and never claim depth there.
2. Add an `AVCaptureDepthDataOutput`, choose an `activeDepthDataFormat`
   (`kCVPixelFormatType_DepthFloat32`), and pair video and depth with
   `AVCaptureDataOutputSynchronizer`.
3. Use only `AVDepthData` with `depthDataAccuracy == .absolute`. Take the median
   of valid pixels inside the forward region, or the alert's box once the
   server returns it.
4. Proposed contract (not implemented): send optional `depth_m`,
   `depth_source=lidar` and `depth_quality` with the frame. The server would
   then say "about N metres" only for absolute LiDAR depth within the sensor's
   reliable range, otherwise keep the current wording.
5. Haptics: `UINotificationFeedbackGenerator(.warning)` per new alert. (Web
   vibration does not work on iOS Safari.)

ARKit `sceneDepth` gives a per-pixel confidence map but takes ownership of the
camera (`ARSession`), which would mean replacing Karim's pipeline. It needs
Xcode and a physical LiDAR iPhone before any claim.

## 6. Measured results

| Check (real frontend + backend + models) | Result |
| --- | --- |
| Scenario video (couch → covered lens → chairs/table/plant → approaching person), English | Couch warning about 0.5–1 s after it appears; "limited: too dark" spoken about 1.5 s after the 3 s threshold; "restored"; chair (centre) and chair (right) spoken; table/plant shown (queue); person, then "getting closer" spoken. All 200, no errors. |
| Same in French and Arabic | Correct-language warnings and notices via Piper. After fixes: couch announced once; first warning 0.4 s after the alert. |
| Warning → spoken question → answer (couch video), en/fr/ar | Detector-grounded spoken answers: "There is a couch on the right of the camera view. The path appears obstructed." (1.3 s) / French (1.3 s) / Arabic with Whisper Small (4.6 s). |
| Real camera (Logitech C270, your room, nobody placing objects), 4 runs of 30–45 s | All frames usable. **One real spoken warning: a person in the centre** (confidence 0.40–0.43 at the old floor, hence slow confirmation, now lowered). No other alerts; a "bed" candidate at 0.26–0.42 stayed below its floor. Sampling about 1.6 fps; after async OCR no stall beyond the first frame. |
| Real camera, Integrated Camera | **Blocked:** pure-black frames, then `NotReadableError`; the app now falls back to the C270. |
| Accessibility | axe-core in real Chrome (contrast on): **0 violations** on the start and live screens, en and ar, desktop and phone. |

**Not yet verified:** a sighted tester placing chairs, bags and people at
walking distance in front of the real camera (detected / missed / latency);
audible output on your speakers; a moving camera; the Integrated Camera after
re-enabling it; the iPhone.

## 7. Smarter detection (v3, 2026-11-15 afternoon)

**Reported failure.** You held an object near the camera and heard "Careful, a
person … getting closer". Two mechanisms cause this:
1. YOLO labels a hand or arm close to the lens as `person`, often at 0.35–0.6
   confidence.
2. The old rule read any sustained box growth as approach, and growth also
   happens when an object is brought toward the lens, when the camera shakes or
   pans, or when a box is cut off by the image border.

**What changed:**
- **Person verification.** A `person` is named only when the YOLO26n-pose
  person in the same box shows a body structure: at least 2 of the groups
  head / shoulders / hips / legs, and at least 4 keypoints with confidence
  ≥ 0.5. The pose pass is shared with face privacy, so it adds no model. A hand
  or arm gives at most wrist and elbow keypoints, which is decision
  `person_not_verified`. Without the pose model the old detector-only rule
  applies (`person_check: detector_only`).
- **"Something is very close".** A large central box is announced as
  "Careful, something is very close to the camera." instead of a class name
  when it is either:
  - an unverified "person" covering ≥ 25% of the image, or
  - any obstacle class covering ≥ 60%.

  Close-up classification is unreliable. A verified person keeps its name. This
  is a state, repeated at most every 8 s while it continues. French and Arabic
  wording is fixed server text.
- **Camera motion** (`motion.py`). Sparse optical flow on the background
  (objects excluded) at 320 px, 2–4 ms per frame, gives shift, scale and
  rotation. Track positions follow a pan.
- **"Getting closer" only when the evidence holds:**
  - an announced, named object;
  - three consecutive matched frames growing steadily to ≥ 1.4× the announced
    size;
  - camera measured steady (shift ≤ 4%, rotation ≤ 3°, scale 0.95–1.15);
  - box not cut off by the left, right or top border.

  Otherwise the growth is shown in Diagnostics as "growth ignored: camera
  moving / cut off / inconsistent", and nothing is said. The wording never
  claims who moved; monocular images cannot separate the user's walking from
  the object's motion.
- **Fast approach keeps its track.** Matching now also accepts a same-class box
  that mostly contains the previous one, so a quickly growing box is not
  announced again as a new object.
- **Both simultaneous warnings are spoken.** The dashboard used only
  `alerts[0]`, so a second warning in the same frame was shown but never
  spoken. Every alert of a frame is now delivered, in priority order, through
  the existing queue. A warning held while the user speaks is no longer
  overwritten by a second one.

**Benchmark** (`tools/integration/evaluate_awareness.py`). Ten deterministic
sequences built from real COCO photos at 2 frames/s, browser-like JPEG q80,
1280×720, using the same frames for every pipeline. **Synthetic**: they
reproduce the mechanisms, not your room.

| Scenario | Expected | v2 (before) | **v3** | v3 with RF-DETR Nano |
| --- | --- | --- | --- | --- |
| Hands holding a camera brought to the lens | no person, no "closer" | 3 warnings, **1 false person** ×3 directions | 1 × "something very close" | 4 (incl. chair/table) |
| Hand + bottle brought to the lens | no person | **false person** | 1 × "something very close" | 1 × "very close" |
| Forearm close to the lens | no person | nothing | nothing | 2 false chairs |
| Plate held close | no person | nothing | nothing | nothing |
| Walking toward a person (camera zoom) | person | person ×2, "getting closer" | person ×2 | 6 warnings |
| Static people | person once each | 2 | 2 | 2 |
| Shaking camera, chair + couch | no "closer", no repeats | bed + couch | bed + couch | couch |
| Panning a living room | no repeats | 5 (couch, 2 chairs, table, plant) | 5 | 4 |
| Empty kitchen | no person | refrigerator | refrigerator | refrigerator |
| Person seen from behind, close | person | 3 | 3 | 4 |
| **Totals** | | **2 false person, 0 false closer, 0 missed person** | **0 false person, 0 false closer, 0 missed person** | 0 / 0 / 0 |
| Per-frame CPU (median / p95), final configuration, same run | | 61 / 139 ms (no privacy) | 196 / 274 ms (incl. face privacy: YuNet at 960 px and pose on every frame, motion) | 281 / 363 ms |

Notes on the totals:
- The "chair" in the shaking scene was missed by every pipeline. That is a
  detector-level miss, not an awareness regression.
- "Bed" for the plaid couch is a YOLO26n misclassification.

This run was on a busier machine: YOLO26n alone took 47 ms, against 34 ms in a
quieter run. Through the real browser and backend, the scenario video had a
median upload of 144 ms with frames about every 0.65 s, and all 60 returned 200.

**Raw detector comparison**, on the same frames: frames with a ≥ 0.35 "person".

| | Hands + camera | Hand + bottle | Latency (1280×720, CPU) |
| --- | --- | --- | --- |
| YOLO26n | 12/12 | 3/12 | 34–37 ms |
| RF-DETR Nano (ONNX, Apache-2.0) | 12/12 | 11/12 | 89–92 ms |

**RF-DETR Nano is rejected.** It labelled more close-up hands as people, raised
more spurious chair warnings, and is about 2.5× slower on this CPU. It was
benchmarked from the official ONNX export (`onnx-community/rfdetr_nano-ONNX`,
108 MB, not used at runtime). YOLO26n stays the detector.

**Open-vocabulary detection: doors, stairs, boxes**
(`tools/integration/evaluate_open_vocabulary.py`):
- **Model.** YOLOE-26n-seg prompt-free (official Ultralytics v8.4.0, 4,585
  classes).
- **Material.** 62 openly licensed Wikimedia Commons photos, labelled at image
  level by visual inspection.

| | Found | Notes |
| --- | --- | --- |
| Door photos | 7/20 (conf 0.25), 5/20 (0.4) | 0/12 false doors on photos without doors |
| Stairs photos | **1/17** | 0/10 on corridors without stairs |
| Box photos | 2/3 | |
| Time | 159–166 ms per frame, CPU | It also produced labels such as "orangutan" and "dragon" on indoor photos |

**Decision.** YOLOE is **not used for warnings**. It is far too unreliable for
stairs, a fall hazard, and too slow for every frame. It runs only in the
background memory path, on stored frames that contain readable text, to record
"text on a detected door". Stairs, curbs, drop-offs, walls, closed doors and
boxes remain **not detected**, as the Settings text says.

**Next steps, not implemented:**
- a text-prompted open-vocabulary detector (needs a CLIP text encoder of
  several hundred MB);
- monocular relative depth (Depth Anything V2 Small);
- iPhone LiDAR (§5).

All of these need supervised evaluation before any fall-hazard claim.

## 8. Blind-first wording and audio priority (2026-11-22)

**Wording.** Warnings are short, spoken to the person, and claim a direction relative
to the body only when the user declared that the camera faces where they walk
(Settings → "Camera faces where I walk"). The warning tone already says "attention",
so the old "Careful, …" prefix was removed.

| | Camera faces where I walk | Direction unknown (default) |
| --- | --- | --- |
| English | "Chair ahead." · "Chair ahead, on your left." · "Chair getting closer." · "Something very close ahead." | "I see a chair in the middle." · "I see a chair on the left." · "Something is very close." |
| French | « Une chaise devant vous, à gauche. » · « La chaise se rapproche. » | « Je vois une chaise à gauche. » · « Quelque chose est très proche. » |
| Arabic | «كرسي أمامك، على يسارك.» · «الطاولة تقترب.» | «يوجد كرسي على اليسار.» · «يوجد شيء قريب جدًا.» |

- Previous wording: "Careful, a chair is on the left of the camera view." /
  «انتبه، في كنبة عيسار الصورة.»
- Arabic is now simple Modern Standard Arabic (it was Levantine colloquial). Qwen's
  answers and the interface were already MSA, so one conversation no longer mixed
  two registers. A synthetic Piper → Whisper round trip
  (`tools/integration/evaluate_spoken_arabic.py`, 8 phrases) gave a mean character
  error of 0.149 for the old wording and 0.132 for the new: no loss of
  intelligibility. This is a proxy, not a listening test with Arabic speakers.
- Distances, "safe" and "clear" are still never said (unit test over every label,
  position, direction and language).

**Audio priority** (`web/dashboard/src/services/speechArbiter.ts`). One voice at a
time, most important first:

| Kind | Examples | Behaviour |
| --- | --- | --- |
| Urgent warning | "Person getting closer.", "Something very close ahead." | Interrupts an answer or notice at once; the interrupted answer sentence is said again afterwards. |
| Answer | each streamed sentence | In order. A new question cancels an older answer still playing. |
| Warning | "Chair ahead." | Spoken whenever nothing more important waits (for example while the answer is being prepared); never cut off; never jumps ahead of an answer the user is waiting for. Dropped if it could not start within 6 s (obsolete). |
| Notice | "I'm listening.", "My view is blurry." | Lowest; interrupted by any warning; dropped after 8 s. |

- The same warning or notice sentence is not repeated within 8 s.
- **Why answers go before ordinary warnings (measured):** in a 10-minute session on a video
  with many people, when warnings went first the first answer sound came a median 0.9 s (max
  4.5 s) after the answer was ready. Urgent warnings still go first.
- **While the user is speaking (changed 2026-11-28):** the laptop holds ordinary
  warnings at the source during the user's turn (see "Update 2026-11-28" below);
  the page also no longer replays a held ordinary warning after the question, so
  the answer comes first and no backlog follows it. An urgent warning (measured
  approach, something very close) waits at most 1 s, then interrupts the question
  ("A warning interrupted your question. Please ask again."); an urgent warning
  that arrived during the question is said right after it was sent.
- **Half-duplex:** the microphone is closed whenever anything is playing and
  reopens 0.5 s after the last sound, with a soft "ready" tick. The assistant can
  therefore never transcribe itself. Speaking over the assistant is not heard
  (no barge-in); use Alt+S or "Stop speaking", then speak.
- A latent bug was removed: sending a question used to cancel any speech, which
  could cut off a warning that had just been released after the user finished
  speaking.

## 9. Quiet by default: hazard warnings from evidence, not detections (2026-11-22, round 2)

**Problem reported after physical testing:** the assistant announced most objects it saw
(any confirmed chair, table, person or plant in the central lower part of the view), even
when the camera did not point where the user walks.

### 9.1 Three layers (`backend/integration/awareness.py`)

| Layer | What it does | Evidence used |
| --- | --- | --- |
| A. Perception | YOLO26n objects (now including **handbag**), YOLO26n-pose person check, camera motion from sparse optical flow, and, only when the view looms, the YOLOE-26n prompt-free door/wall detector | live redacted frame, same models as before |
| B. Spatial reasoning | For each confirmed object: in the forward band? standing on the floor or resting on furniture? where is its floor contact in the view? is it approaching? Is the whole view expanding (looming)? | box geometry, other detections, camera motion |
| C. Decision | priority **high / medium / low**; only *high* is spoken; once per object; again only on escalation ("getting closer") | the rules below |

### 9.2 The rules (interpretable, no weighted score)

- **Direction declared.** Named warnings ("a chair ahead") need the user's setting "Camera
  faces where I walk". Without it the path is unknown, so only "Careful, something is very
  close" (a box filling the view) is ever said, with no direction.
- **On the floor, not on furniture.** An object whose base lies inside a detected table, bed,
  couch, chair, bench, desk, toilet, sink or fridge is "on furniture": low priority, never "a bag
  on the floor". The class label is never evidence of the floor: "on the floor" is added only
  when YOLOE's segmentation shows a floor surface (floor, carpet, tiles, pavement…) in a band at
  the bag's base. Otherwise the warning is "Careful, there's a bag ahead." (a bag on a train
  seat was the counter-example that forced this).
- **In the corridor straight ahead.** A near object is spoken only when its base overlaps the
  middle third of the view (33–67% of the width) by at least 10% of the width, or by half its
  own width for narrow objects. Near objects beside that corridor are `beside_path`, silent.
- **Proximity from ground-plane geometry, not size.** For a camera pointing ahead at body
  height, the floor near the user is at the bottom of the view and farther floor is higher up,
  so the image row where an object touches the floor orders objects by distance. It is
  *ordinal*, never metres. Floor contact in the bottom 12% of the view → **near (high)**; 72–88%
  → **may become relevant (medium, watched silently)**; higher → **far (low)**.
- **Approach (high).** Over three steady frames the object grew by ≥ 30% **and** its floor
  contact moved down by ≥ 3% of the view. A pan or tilt does not produce both; a shaking or
  turning camera (measured) disables the check; an object cut off by the left/right/top edge is
  not interpreted.
- **Looming (walls, doors, anything filling the view).** While the camera is measured to move
  straight ahead (no pan, no rotation), the whole background expands. Time to contact =
  frame interval ÷ ln(expansion), from the latest measured frame, after three consecutive
  expanding frames (≥ 3% each) within 1.6 s. It is a time, not a distance, and equals
  distance ÷ speed only at a steady walking speed. Announced when ≤ 2.5 s (the alert itself
  takes about 0.5 s to reach speech). A frame whose motion cannot be measured is skipped, not
  treated as contrary evidence; a measured pan or rotation clears it. The door/wall
  detector then runs once (about 200 ms CPU) to name it: "Careful, there's a wall ahead" /
  "a door ahead", otherwise "Careful, something is close ahead". **No door is ever called
  closed or open**: YOLOE has no door-state classes and none was validated. Plain walls with
  too few visual features give no reliable motion, so the system abstains.
- **No repetition.** An announced object is not announced again while tracked (re-identified
  across short occlusions and pans); a watched (medium) object is announced once, when it
  becomes near or approaching; one escalation "getting closer" at most. **One warning at a
  time:** at most one per analysed frame, and a new named object waits 3 s after the previous
  spoken warning (escalations and "very close" do not wait). A waiting object is spoken later
  only if it is still high priority then.
- **Bug fixed in camera motion (`motion.py`).** Camera translation was measured relative to
  the image corner, so walking straight ahead (an expansion about the centre) looked like a
  large pan: forward motion was classed as "camera moving", which disabled approach and
  looming evidence exactly when the user walks. Translation is now measured at the image
  centre (synthetic check: a 1.15× forward step now reads 0.004 instead of 0.083 (a 1.05× step: 0.028); a real pan
  still reads 0.047).
- **People** follow the same rules: a person in the background (floor contact high in the view)
  is silent.

Wording (en/fr/ar): "Careful, there's a bag on the floor ahead." · "Careful, there's a chair
directly ahead." · "Careful, there's a chair ahead, on your left." · "Careful, the chair ahead is
getting closer." · "Careful, something is very close ahead." · "Careful, there's a wall ahead."
· « Attention, il y a un sac par terre devant vous. » · «انتبه، توجد حقيبة على الأرض أمامك.»

All spoken hazards are high priority, so they may interrupt an answer (the interrupted sentence
is repeated afterwards); obsolete ones (> 6 s) are dropped.

### 9.3 Measured (2026-11-22): committed tracker vs the risk layer, same frames

`tools/integration/evaluate_hazards.py --head <export of the last commit>`: 30 public COCO photos
(13 rooms; 7 bags on the floor, 2 raised bags, 2 closed doors, 4 open doors, 1 wall; ground truth
by inspection), run through the real live models (YOLO26n, YOLO26n-pose, camera motion, YOLOE
when needed) as synthetic camera sequences at 2.5 frames/s. *Approach* = walking at 0.75 m/s from
3.0 m to 0.9 m, rendered as a zoom, so the true time to contact is known. **These are synthetic
sequences of real photos, not a physical test**: the zoom does not reproduce floor parallax.
Camera set to "faces where I walk" unless stated.

| Scenario | Committed (before) | Now |
| --- | --- | --- |
| A/E Rooms, camera held 4 s (13 photos) | 25 warnings, 11 photos | **12 warnings, 8 photos** |
| I Rooms, camera panning | 34 warnings | **14** |
| I Rooms, camera shaking | 35 warnings | **14** |
| Several warnings in the same instant | up to 2 per frame | **never** (one at a time, 3 s apart) |
| B Bag on the floor, approach (7) | 6 bags + 1 chair named, all at the start (3.6 s before contact), wording "a suitcase is in the center ahead" | 5 bags + 1 chair named when near (3.2–3.6 s), 1 by looming (2.0 s); **"on the floor" said once (1/7), and only where floor was segmented** |
| B Bag raised (on a seat / table) | no warning on approach; warned when held | never "on the floor"; 1 named "bag ahead" (the table was not detected), 1 "something close ahead" |
| C Wall, approach | **no warning** | "Careful, something is close ahead" at **2.0 s** before contact |
| D Closed doors, approach (2) | **no warning** | "something is close ahead" at 2.0 s (2/2) |
| D Open doors, approach (4) | no warning | 1 "Careful, there's a door ahead", 3 "something is close ahead", at 2.0 s |
| Camera direction unknown, all approaches (16) | 7 warned (every floor bag: "a suitcase is in the center of the camera view") | **15 silent**, 1 "Careful, something is very close." |
| "closed door", "path is clear", "safe", distances | never | never |

Reading the remaining room warnings: they are near objects at the bottom of a photo taken at
body height (a bed, a person, a dog, a fridge at the bottom right). For a camera that really
faces where the user walks, these are near and in the walking corridor, so warning once is the
intended behaviour; whether they are *too* eager can only be judged physically.

**Known limits shown by this run.**
- *Floor recall is low.* YOLOE segments floor at the base of only about 1 in 5 floor bags, so most
  floor bags are announced as "a bag directly ahead" without "on the floor". Precision was kept
  (no raised bag was ever called "on the floor"); recall was not reached. A dedicated floor/stuff
  segmenter (ADE20K-class) was considered but not adopted: not provisioned, no measured gain yet.
- *Naming walls and doors.* The view-filling surface was named in 1 of 7 looming warnings
  (YOLOE prompt-free misses most walls and doors at close range); the rest say "something is close
  ahead", which is honest but less informative.
- *Open doors also loom.* A zoom toward an open doorway expands like a wall, so it is warned as
  "something is close ahead". Physically, walking through an open doorway produces different
  motion (the opening does not expand uniformly); not verified.
- Looming needs visual texture: plain walls give no reliable expansion; the system then abstains.

**Live path, real frontend (`verify_local --browser --monitor-seconds 60`, prerecorded COCO
scenario video, camera declared forward).** Seven warnings in 60 s, one per object: couch,
chair, table, person, toilet, then couch and chair again after the video looped (new session
objects). Twice a second object waited for the 3 s gap (`queued_after_recent_warning`). The lens
covered for 6 s gave "It's too dark for me to see. I can't warn you about obstacles." each time.
Frame upload + server analysis 215 ms median (YOLO26n 196 ms median); with the two-frame
confirmation at 0.4 s per frame, **a warning is spoken about 0.5–0.6 s after the object enters
the view**; speech starts at once when nothing else is speaking.

## Update 2026-11-23: walls, closed doors and close objects

The iPhone test showed missed warnings at walls, closed doors and close objects. Causes (measured), the
changes (automatic camera direction from the back camera, a dense whole-view expansion estimate, warnings
from bright but low-texture close frames, a flat-view cue, a two-frame looming rule with time to contact
of 3.0 s or less) and before/after results are in IPHONE_TEST_IMPROVEMENTS.md (archived: `git show ffd3a9b:docs/IPHONE_TEST_IMPROVEMENTS.md`) §1.
Every frame's acknowledgement now carries `awareness.hazard` (including `why_silent`). Not validated
on a physical phone.

## Update 2026-11-26: walking questions and what happens next

**Why a chair ahead was not mentioned.** Proactive named warnings need a forward camera, the central corridor, a
floor object and proximity (floor contact in the bottom 12%, or measured approach), so a chair a few metres ahead
is watched silently by design. A question was the way to hear about it, but "Is there anything in front of me?",
"what's directly ahead?", "quelque chose devant moi" and "في شي قدامي" were not recognised as path questions (they
went to the VLM as general questions), and the question zone required the base in the lower half of the view.

**Now.** `intent.PATH` recognises these (en/fr/ar, Lebanese ق heard as ك); a plain "what is in front of me?" stays a
general question. A path answer comes from the same-frame detections (no VLM guess) with the base anywhere below 40%
of the view in the central band: "There's a chair directly ahead of you. Be careful." (side objects: "There's a chair
ahead, on your left. It may be in your way."), plus at most one other object ("There's also a table on your right.").
The named objects are passed to the live tracker (`AwarenessTracker.mention`): the unchanged chair is not announced
again, and growth over frames with the camera measured steady says "Careful, you're getting closer to the chair."
(new wording in all three languages). A turn or pan never counts as approach. Urgent rules are unchanged: the 100
hazard scenarios give the same warnings as before apart from that wording.

Real backend, synthetic camera sequences of one real living-room photo (hold → question → zoom toward it → pan), not a
physical walk: English and French (automatic language) and Lebanese Arabic (Arabic selected): the answer named the
chair straight ahead and the table on the right; no repeat while holding still; "getting closer to the chair" once
during the approach, spoken with Kokoro af_heart / ff_siwis and Piper Arabic; no approach claim during the pan
(foreground chairs brought into the path by the turn were announced at their new position). In automatic mode Whisper
Base misheard the synthetic Lebanese question in one of two runs; with Arabic selected (Whisper Small) it was correct.

## Update 2026-11-28: quiet while the user speaks, fewer repeats

**Reported.** Warnings and other announcements interrupted the user while they asked a question, and after the
question a held warning was spoken before the answer.

**Cause (code).** The laptop kept generating and *consuming* ordinary warnings during the user's speech: the
page held them, then replayed one after the question. A chair announced during the question was therefore spoken
late and in front of the answer, and it could not be announced again later because the tracker had marked it as
said.

**Now.**
- `POST /sessions/{id}/prepare` (sent by the web page and the native app when speech starts) marks the user's
  turn. While it lasts (10 s after speech start, or until the question is saved, at most 20 s),
  `AwarenessTracker` keeps evaluating every frame but holds ordinary warnings with the decision `held_user_turn`
  and does not mark them announced. Only an escalation (measured approach with a steady camera) and the urgent
  rules still go through.
- After the turn, a held obstacle is announced once **only if it is still in the way**; an obstacle that left the
  view during the turn is never mentioned.
- The page keeps only a recent urgent warning held during the question (`warningPolicy.pickHeld`); ordinary
  ones are dropped.
- The size recorded when an obstacle is announced is the largest of its last few observations. Without this,
  detection jitter after the hold produced a false "getting closer" for a stationary chair (seen in the real check
  below).
- Signs are never announced on their own (no automatic sign narration exists in the backend, web or native app);
  they are stored silently for memory questions. Answers read written text only when the question asks about text,
  a sign or a label (`intent.TEXT_POLICY`).

**Checks.**
- Unit: `tests/test_live_turn_and_recall.py`, `web/dashboard/src/tests/liveAssistant.test.tsx`, `warningPolicy.test.ts`.
- Real backend, synthetic camera (one living-room photo with a chair, small shake, 16 s, `/prepare` at the
  start): 0 warnings during the turn and "chair ahead" once after it (the earlier code announced and consumed the
  warning during the turn; that was found by reading the code, not measured on the real backend). A stationary
  chair held 30 s (hand shake, and walking-like shake with dropouts) gives one chair and one table warning, no
  repeat and no "getting closer".
- Not a physical walk. Not verified on an iPhone.
