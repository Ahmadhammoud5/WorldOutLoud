# Assistive awareness: proactive obstacle warnings and concise answers

Updated 2026-11-15 on `integration/full-system` (uncommitted).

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

- **Classes.** Obstacle-like COCO classes: person, chair, couch, bench, table,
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
  - "Appears to be getting closer" requires sustained box growth (≥ 1.4×) over
    two frames. It is not a distance.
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
