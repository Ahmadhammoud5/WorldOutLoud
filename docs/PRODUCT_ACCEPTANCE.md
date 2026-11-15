# Product acceptance and demonstration procedure

Use only consenting participants and non-private test content. Do not use this
helper for navigation/collision avoidance. No face recognition or identity tasks.
Synthetic fixtures and headless devices do not establish physical acceptance.

## Launch and baseline

```powershell
Set-Location C:\Users\user\Desktop\MultimediaAI
.\start-worldoutloud.ps1 -CheckOnly
.\start-worldoutloud.ps1
```

URL: **https://localhost:8443/dashboard/**. If the older backend occupies8443,
Ctrl+C in its terminal first. Consent → Start Live → allow camera/microphone.
Use one sending tab. Keep this tab visible; hiding stops devices and attempts
session deletion. No manual operator/session/token entry in the local path.

## Physical Windows acceptance (pending)

| Scenario | Actions and expected evidence | Record honestly |
| --- | --- | --- |
| Camera/quality | Stationary consenting room: continuous preview, current-view age and real processing acknowledgments. Cover lens, move rapidly, restore light/stability. | Time to Ready; rejection reasons; false rejection of an otherwise readable scene. |
| Three natural turns | Ask three complete questions without clicking between them. Expect Listening → Hearing → Thinking → Preparing speech if needed → Speaking → Listening. | Exact success/failure count and observed latency; no automatic re-upload of a failed utterance. |
| Speaker feedback/replay | Use laptop speakers, replay one answer, stay quiet. | No self-triggered question during generation/playback/replay; microphone resumes afterwards. No barge-in is promised. |
| English | Select English, show an owned clear sign “ROOM204”, ask a visual question and read request. | Transcript, answer language, actual spoken voice, OCR correctness. |
| French | Select Français, show “ENTRÉE SALLE204”, ask “Que voyez-vous devant moi ?” | Correct transcription/answer, matching native/Piper voice, accent readability; report failures. |
| Arabic | Select العربية, show a properly printed connected Arabic sign “غرفة٢٠٤”, ask a natural question in the user's dialect and standard Arabic. | Which stage fails: mic/VAD, transcript, answer, OCR, voice availability/pronunciation. Do not infer dialect accuracy from synthetic speech. |
| Visual memory | Show a readable sign until stored, move camera to another scene, ask what the sign just passed said (within two minutes). | Response must say historical, identify the stored frame/time, and match that actual frame. |
| Wrong memory query | Ask about an unseen room number, then ask a present-view question. | Missing memory yields an honest no-evidence error; never an unrelated sign/current answer. |
| Objects and broader vision | Try chair, bottle, cup, door and furniture; check class support and boxes. Ask Qwen directly even when detector lists none. | False detections, missed supported classes and VLM errors separately. Door is not guaranteed by the detector's catalog. |
| Stop/cleanup | Stop Live while listening, thinking and speaking. | Camera light/mic off, no late playback, session/evidence deleted or explicit retry status. |
| Permission/device recovery | Deny mic, then fix permissions and Retry microphone; disconnect/reconnect camera. | Actionable error, explicit recovery, no orphan tracks. |
| Expiry | Leave running through expiry if desired; automated server expiry is separately checked. | New authorized session, cleared old history, camera/mic restart under consent, no replay of old questions. |

## Native iPhone acceptance (Mac/device required)

Follow `docs/INTEGRATION_GUIDE.md` for Xcode builds and trusted network HTTPS.
Keep local bootstrap disabled on network deployment; use existing authenticated
pairing. Recheck snapshot and stream questions, voice languages, device stream in
dashboard, history/evidence provenance, background/lock/deletion, VoiceOver,
Dynamic Type, rotation and the recorded contrast failure. A responsive desktop
page does not satisfy native-phone acceptance or the listed transport requirement.

## Evaluation record

For each consenting run record scenario, language, input type (real/synthetic),
success/failure, latency, correct selected frame, readable-sign reference versus
actual OCR, supported-class detections/false positives, grounded answer errors,
and anonymous user feedback. Report denominators and failures. Do not store
participant names, private audio or room images in the Git report. Clear session
data after the run. No feedback or real-world accuracy scores are supplied yet.

## Verification record (2026-11-14, Claude Code session 3)

"Real" means real models, a real database and real camera pixels on this
laptop. "Synthetic" names the synthetic input. No physical microphone, speaker
or iPhone was used by the agent.

### Completed and verified with real components

| Check | Result |
| --- | --- |
| Real webcam (camera 1) → calibrated selection → YOLO26n → PaddleOCR → PostgreSQL → Whisper → Qwen | Passed. The σ6-blurred copy was rejected (sharpness 1.6); 14/14 real frames were current-ready and 3 stored. Current answers used live frames 0.6–2.0 s old; the historical answer used a stored frame with perception attached. |
| Retention and security on real PostgreSQL (isolated UUID schema) | 100-frame total bound, cross-session speech denied, expiry → 401 and a new session, Stop deletion and token revocation. All passed in 3 of 4 `--languages` runs. The failing run broke earlier, at the memory-question step, and later added diagnostics show no regression. |
| Multilingual memory questions (synthetic Piper fr/ar audio, real models) | Both routed to historical stored evidence with perception, then French and Arabic Piper speech was returned. |
| Chrome hands-free, three full cycles each | English: human consented recording as the fake microphone; French and Arabic: synthetic Piper questions. Every run: 3 questions, max 1 in flight, all 200, live evidence, correct-language voice, listening resumed, Stop deleted the session. |
| Honest no-evidence answer | A memory question about a sign on a real webcam view with no sign returned 404. |
| Safety prompt | The old prompt produced French/Arabic safety verdicts. After the fix, 8/8 en/fr/ar safety questions declined and ordinary answers were unchanged. |

### Preview false masks and spoken-reply latency (2026-11-15, late)

Verified with real Chrome (GPU), the backend, the models and PostgreSQL, using
synthetic camera and microphone files. Not verified with a physical camera,
microphone or people.

- **Preview masking.** In views without faces, false masking fell from 7.96% to
  1.29%. Faces ≥ 32 px covered rose from 59% to 85% (PRIVACY.md §8). The
  preview ran at a median of 19 fps.
- **Spoken replies.**
  - Qwen was 100% on the GPU in every run.
  - Perceived wait (end of speech → sound) was 2.5–3.3 s median.
  - In a 10-minute session: 17–21 questions with no failure, no overlap, no
    memory growth and no drift (PERFORMANCE.md §7).
  - The 1.4 s goal is not met (the floor is about 2.4 s).

**Supervised physical check (do this yourself):**
1. Start Live in Chrome with the webcam. Open Diagnostics and tick **"Outline
   each mask's source"**.
2. Point the camera at clocks, plates, wheels, sockets and lamps. Expect few or
   no outlines.
3. Point it at a consenting person: frontal, profile, partly hidden, walking.
   Every face should stay grey. Note any frame where a face is visible.
4. Turn the camera quickly. The preview may pause briefly ("held"). It must
   never show an unmasked face.
5. Ask three questions each in English, French and Arabic. Read **"Last spoken
   reply"** and **"Models (GPU / CPU)"**. Expect "Qwen fully on GPU" and a
   perceived wait of about 2.5–3.5 s.

### Precise masks, smooth preview, efficient memory (2026-11-15, night)

The measurements are in `PRIVACY.md` §6–7, `VISUAL_MEMORY.md` §7–8 and
`PERFORMANCE.md` §5–6. To test them yourself:

1. **Round objects.** Point the camera at a wall clock, a plate, a car wheel, a
   power socket. Expect no grey boxes, or far fewer than before. Diagnostics →
   "Proposed face masks" shows `yunet 0.4… rejected` for these.
2. **Real faces.** A consenting person faces the camera, turns to profile, then
   half covers their face. Each must stay covered.
3. **Smoothness.** Open the camera panel. The chip should say "Preview ~20 fps ·
   AI ~2.5/s"; Diagnostics → Camera preview shows the rates and the server region
   age. Move the camera gently: masks follow faces without visible gaps. If it
   shows "Preview: server frames", the on-device detector is unavailable and the
   older 2.5 fps redacted frames are used.
4. **Storage.** Walk slowly for 10 minutes. Visual memory should list a few
   dozen saved frames, mostly signs, not hundreds. Asking about a sign from 5
   minutes ago still works.

### Responsiveness (2026-11-15, evening)

The before/after measurements are in `PERFORMANCE.md`. To check them yourself:

1. Restart the server and hard-reload the dashboard.
2. Open Diagnostics → **Frame timing**:
   - expect about 70–130 ms server time and about 100–200 ms round trip;
   - frames about every 0.4 s.
3. Under each answer, check the thumbnail of the **exact frame** used. Its age
   should be under 1 s and it should match what the camera saw. If an answer
   looks wrong, compare it with this thumbnail first.
4. Ask a question after the camera has been quiet for a minute. The answer
   should start about 1–1.5 s after you stop speaking.
5. In Arabic, ask twice. The answer metadata should show "Heard by Whisper
   Small".

### Privacy, smarter warnings and event memory (2026-11-15, afternoon)

Real backend, real models and an isolated PostgreSQL schema throughout.
**Synthetic** inputs (public photos, rendered signs, generated videos) unless
stated. Details: `PRIVACY.md`, `OBSTACLE_AWARENESS.md` §7, `VISUAL_MEMORY.md`.

| Check | Result |
| --- | --- |
| Face redaction, WIDER FACE val (3,226 public photos) | **96.2%** of faces ≥ 32 px masked; profile 90.4%; heavy occlusion 84.0%; 16–31 px 89.6%; < 16 px 66.0% |
| Face redaction end to end (Chrome camera, real dashboard, bytes saved in PostgreSQL) | **64/66** face instances ≥ 32 px masked. The miss is the same heavily occluded face, behind a bicycle wheel, in 2 frames. Sign beside a masked face still read ("RO0M 204 COMPUTER LAB"). 0 frames left after Stop Live. |
| Fail-closed privacy | Unit-tested: detector failure leaves nothing stored or previewed, clears current evidence, keeps warnings |
| Dashboard | Shows only the server's redacted preview; "Face privacy: Faces covered". axe-core: 0 violations (desktop, phone, Arabic RTL). Phone width overflow found and fixed. |
| Close-up hand / arm / object scenarios (4 synthetic sequences) | v2: **false "person" in 2**. v3: **0 false person**; one "Careful, something is very close to the camera." |
| All 10 awareness scenarios | v3: 0 false person, 0 false "getting closer", 0 missed person |
| Scene-cut false "getting closer" | Found on the privacy video ("the person appears to be getting closer" on still photos); fixed; re-run had 17 warnings and 0 "closer" |
| Both warnings of one frame | Unit-tested; scenario video spoke chair (centre) and chair (right) in turn |
| RF-DETR Nano vs YOLO26n | Rejected: more close-up "person" labels (11/12 vs 3/12 frames), about 2.5× slower |
| YOLOE-26n open vocabulary | Doors 7/20, stairs 1/17: not used for warnings |
| Visual memory, 10-minute walk (en/fr/ar) | Signs read exactly: en 6/6, fr 6/6, ar 4/6. Retrieval 37/39, held-out 18/23 (78%); the previous lookup scored 11/39. 0 frames and 0 events after Stop. |
| Scenario video through the real stack (after optimisation) | Upload 144 ms median; warnings for couch, chairs, person; dark/restored notices spoken |

**Blocked, not tested:**
- **Real camera.** The Logitech C270 was not connected (Windows lists only the
  Integrated Camera), and the Integrated Camera again failed to start in
  Chrome ("Camera unavailable"). No real-camera privacy, warning or memory test
  was run in this session.
- **Physical tests.** No consenting participants or printed signs: real
  objects held near the camera, real people, real corridors.
- **Audible output** on your speakers.
- **iPhone / Xcode.** Karim's app sends raw frames; the backend redacts them.

### Supervised test of privacy, smarter warnings and memory (2026-11-15, do this yourself)

Stationary and supervised, with consenting sighted participants only. Nobody walks
toward obstacles, steps or drop-offs. This is not a certified mobility aid.

**Prepare:**
1. Stop the old server (Ctrl+C in its window).
2. Run `.\start-worldoutloud.ps1`. The check must print "Face privacy: YuNet +
   YOLO26n-pose ready".
3. Open https://localhost:8443/dashboard/ and hard-reload (Ctrl+Shift+R).
4. Choose English, tick consent, press **Start Live**.
5. Status should show Camera **Live**, Microphone **Listening**, Obstacles
   **Watching** and Face privacy **Faces covered**.
6. In **Settings → Camera**, pick the Logitech C270 if the image is black.

**A. Privacy:**
1. Open the camera panel. It shows the *server's* redacted image, about 2 per
   second, not live video.
2. Have a consenting person face the camera at 1 m, then turn to profile, then
   stand at 3 m, then partly cover their face with a hand.
3. Each time, check that the face is a grey box in the preview. In
   Diagnostics → Face privacy, the region count rises.
4. Ask "What do you see?". The answer may mention a person but never who they
   are.
5. Hold a printed sign next to the person's face. Then ask "What does the sign
   say?". The sign should still be read.
6. Press **Stop Live**. All saved frames are deleted.

**B. Objects held near the camera (the reported problem):**
1. Point the camera at an empty area. Hold a bottle, a book, then your open
   hand 20–40 cm in front of the lens, and move it closer.
2. Expected: **never** "a person …" and never "getting closer".
   - At most once: "Careful, something is very close to the camera."
   - Or nothing, or "Obstacle awareness is limited: the camera view is blurred"
     when it is out of focus.
3. Diagnostics shows "person check: pose", and "no body shape (hand/arm/object?)"
   for a misread hand.

**C. Real obstacles:**
1. With the camera still, have someone place a chair in the centre at 1–2 m:
   "Careful, a chair is in the center of the camera view." once.
2. Have a person stand at 1–2 m facing the camera, then slowly step closer while
   the camera stays still:
   - first "Careful, a person is …";
   - later possibly "the person appears to be getting closer".
3. Shake or pan the camera: no "getting closer". Diagnostics shows
   "growth ignored: camera moving".
4. Place two obstacles at once (chair and person). Both warnings are spoken, one
   after the other.

**D. Memory (3–10 minutes):**
1. Print 3–4 door signs, for example "ROOM 204 COMPUTER LAB", "ROOM 206 PHYSICS
   LAB", "EXIT", "LIBRARY". Tape them on doors or walls.
2. Move the camera slowly past each one, holding it 2–3 s per sign at 1–2 m.
   Note the times.
3. Ask at the times below and expect:

   | When | Question | Expected answer |
   | --- | --- | --- |
   | Immediately | "What did the last door say?" | The last sign, quoted. |
   | After 3 minutes | "What was written on the door from three minutes ago?" | The sign from about 3 minutes earlier. |
   | After 3 minutes | "What did the sign for room 204 say?" | "ROOM 204 COMPUTER LAB". |
   | After 3 minutes | "Which room was the physics lab?" | The physics lab sign. |
   | Any time | "What did the door of room 999 say?" | "I have no recorded sign that matches." |
   | Any time | "What was written on the door we passed earlier?" | A short list and "Which one do you mean?" |
   | After 5 and 10 minutes | "And the door before that?" | The sign before the one just cited. |

4. Under each answer, the screen shows "From visual memory: "…" · time · OCR %".
5. Repeat in French ("Qu'est-ce qui était écrit sur la dernière porte ?",
   "Que disait la porte il y a cinq minutes ?") and Arabic ("شو كان مكتوب
   عآخر باب؟", "شو كان مكتوب عالباب قبل خمس دقايق؟").
6. Use signs in the session language, because OCR reads one script per session.

**Record for each test:**
- warnings heard and their time to the first warning;
- false person warnings;
- misses;
- faces visible in the preview;
- correct and incorrect memory answers.

Send the counts back, or run `python -m tools.integration.evaluate_awareness
--video your_clip.mp4 --expect "{\"person\": false, \"closer\": false}"` on a
recording of test B, so it is measured with the benchmark tool.

### Voice-first redesign and real-alert diagnosis (2026-11-15)

Details: `docs/OBSTACLE_AWARENESS.md` §1 (ten diagnosed failure points and their
fixes) and §6 (measurements).

**Real hardware on this laptop**
- **Integrated Camera:** pure-black frames, then `NotReadableError` (consistent
  with a camera privacy key, shutter or firmware switch).
- **Logitech C270:** works. The app now falls back to a working camera, and a
  camera can be chosen in Settings.
- **Real C270, room view, no objects placed:** all frames usable. One real
  spoken warning ("a person is in the center of the camera view"); no other
  alerts.

**End to end with a prerecorded scenario video** (real frontend, backend and
models; synthetic camera and voice):
- Warnings were spoken about 0.5–1 s after an obstacle appeared; "limited / too
  dark" and "restored" were spoken.
- Warnings and follow-up path questions were answered correctly in English,
  French and Arabic.
- A question spoken *during* a warning is not captured (half-duplex; documented
  limitation).

**Interface**
- New voice-first layout in English, French and Arabic (Arabic is right-to-left).
- axe-core in real Chrome with contrast checking: 0 violations.
- Screenshots of the start, live and diagnostics screens (desktop and phone) are
  in ignored `data/audit/ui-*.png`.

**Still needed:** supervised placement of real obstacles at walking distance;
audible output on your speakers; a moving camera; the iPhone.

### Supervised test procedure for the new experience (do this yourself)

Stationary; a sighted tester places objects; nobody walks toward anything.

1. Restart the server (Ctrl+C, then `.\start-worldoutloud.ps1`) and open
   https://localhost:8443/dashboard/. Hard-reload (Ctrl+Shift+R).
2. Choose English, Français or العربية at the top. Tick the consent box and
   press **Start Live**. Allow the camera, then the microphone.
3. Check the status pills: Camera **Live**, Microphone **Listening**, Obstacles
   **Watching**.
   - If you hear or see "Obstacle awareness limited… black image", open
     **Settings → Camera** and pick the Logitech C270 (or fix the laptop
     camera's privacy key or shutter).
4. Press **Test warning sound**. You must hear a two-tone cue and the test
   phrase. If not, check the volume and output device; the page reports what
   played.
5. Point the camera at an empty area for 10 s. Expect **no warning**: the card
   says "No warning right now…".
6. Place a chair 1–2 m in front of the camera, in the middle of the picture.
   Expect "Careful, a chair is in the center of the camera view." within about
   1–2 s, spoken once.
   - Move it to the left or right: no repeat.
   - Add a second chair: a new warning.
   - Repeat with a person and a bag.
7. After the warning ends, ask "Is my path clear?". Expect a short answer naming
   the chair. Then ask "Is the door open?" pointing at a door, and with no door
   in view.
8. Cover the lens for 5 s. Expect a spoken "awareness is limited: too dark", and
   "restored" when you uncover it.
9. Tick **Camera faces where I walk** in Settings and repeat step 6. The wording
   should change to "…in the center ahead."
10. Repeat steps 6–8 in French and Arabic.
11. Press **Stop Live**: the camera light goes off and nothing more is spoken.

Record, per object:
- detected or missed
- time to warning
- correct position
- spoken or not
- any false warnings

Open **Diagnostics → Obstacle evidence** to see why an object did or did not
trigger a warning (confidence too low, outside the forward area, confirming,
already announced).

### Assistive awareness: concise answers and obstacle alerts (2026-11-14)

Design, thresholds and the supervised test procedure are in
`docs/OBSTACLE_AWARENESS.md`. This is not a mobility aid: no "clear"/"safe"
claims and no metric distance.

**Answers** (18 questions, COCO photos, real YOLO26n + Qwen3-VL;
`tools/integration/evaluate_answers.py`):

| Metric | Old | New |
| --- | --- | --- |
| Median words (non-description) | 21 | 11 |
| Answers over 20 words | 8 | 0 |
| Invented distances | 2 of 2 | 0 |
| Uncaveated "no obstacle" claims | 3 | 0 |
| Expected object mentioned | 16 | 17 of 18 |
| Median time | 1.32 s | 0.45 s |

Path questions with detector evidence are answered deterministically; a guard
replaces safety/movement verdicts.

**Alerts on the real stack with COCO photos as a 2 fps feed**
(`verify_local --awareness`):
- First alert at about 0.56 s (2nd frame).
- 0 alerts across 18 background, distant and empty-scene frames.
- One alert per obstacle over 10 s; "getting closer" on approach.
- `unavailable` on blur and darkness; no reuse after a 4 s stall.
- Detector-grounded path answers in en/fr/ar.
- Detector 33 ms per frame; ingest median 48 ms.

**Real webcam, 60 s** (`--awareness --webcam 1`):
- 93 frames, 0 false alerts in an uncontrolled static room view.
- Detector 30.8 ms; ingest median 63 ms.
- The local-change sign check never fired on a static real view (max 2.7 vs
  threshold 18).

**Not yet verified with people or real obstacles:**
- miss rate on real chairs and people at walking distance
- false alerts while the camera moves
- the speaker/microphone interplay on physical audio
- iPhone LiDAR depth (investigated, not implemented)

Run the supervised procedure in `docs/OBSTACLE_AWARENESS.md` §5.

### Search quality: spoken memory retrieval (real stack, SYNTHETIC inputs)

`verify_local --consent --retrieval`:
- **Signs.** Five distinct rendered signs are shown in sequence ("ROOM 101
  LIBRARY", "ROOM 204 COMPUTER LAB", "EXIT STAIRS", "SALLE 310 CAFETERIA",
  "ROOM 412 PRINTERS").
- **Questions.** Eight spoken memory questions: four English (Windows voice),
  two French and two Arabic (Piper). One asks about a room that never appeared.
- **Stack.** Real selection, YOLO26n, PaddleOCR, PostgreSQL, Whisper, the
  memory adapter and Qwen.

| Version | Signs stored | Correct (of 8) | Notes |
| --- | --- | --- | --- |
| Before fixes | 3/5 | 5 | Same-layout signs classed as **duplicates** and never stored; French *disait* not recognised as a past question; Arabic spoken numbers ("مائتان وأربعة") never matched OCR digits. |
| After fixes, 2 runs | 5/5 | 6, 6 | Remaining failures are speech errors, each ending honestly as current view or 404, **never a wrong sign**: the synthetic English "room 204" was heard as "room 200 and 4C"; Arabic used the Base fallback (low memory), which mishears 204 as 104 in 2 of 3 trials. |

The "room 999" question returned an honest 404 in every run. Qwen's answers
named the expected sign in 5 of 8 cases.

This is synthetic, single-speaker material, a search-logic check rather than a
real-world relevance score.

### Synthetic-only results (do not present as real-world accuracy)

- Arabic OCR: 6 GDI+ signs × 5 simulated degradations. Words exact in 29/30;
  `٢٠٤` was read as `٢٤`.
- Piper Arabic intelligibility proxy (Whisper round-trip): 28.6% WER with the
  diacritizer and 61.2% without.
- Qwen Arabic answers on a rendered sign: 6/6 correct and in Arabic.

### Human-speech measurement (public data, not this laptop's microphone)

Whisper Base on 24 FLEURS Arabic MSA clips: WER 44.3%, CER 14.3%. Beam 5:
42.5% / 12.9%. Whisper Small: WER 22.3%, CER 6.6%, not adopted (see `docs/LOCAL_SPEECH.md`).

### Performance (this laptop; full real run with webcam, YOLO, OCR, Qwen GPU)

| Stage | Measured |
| --- | --- |
| Current question end to end (HTTP) | 5.0–5.7 s (Whisper 1.2–1.8 s, Qwen 3.3–3.6 s warm) |
| Historical fr/ar question | 1.7–3.0 s, plus Piper speech 2.9–4.4 s |
| OCR on one stored 720p frame | ~1.4 s CPU |
| Three hands-free cycles (Chrome) | 69 s (English), 97 s (Arabic, including Piper) |
| GPU memory | 4.8 of 6.1 GB (Qwen via Ollama) |
| Verification server + OCR process RAM | peak 1.3 GB working set |
| System free RAM | fell to **340 MB** during the run. Contributors: Ollama runner 8.7 GB committed, Oracle 2 GB, WSL 1.7 GB, and **two** WorldOutLoud backends left running (one not even serving). Each extra OCR language process holds about 300 MB; unused languages are now released. |

### Unresolved problems

1. **Arabic STT.** Whisper Small is used for explicitly selected Arabic (WER 22%
   vs Base 44% on human MSA). On this heavily loaded laptop it often falls back
   to Base for lack of memory; that fallback is reported on screen.
2. One intermittent `--languages` failure in an early run, not reproduced in 5
   later runs. Diagnostics now report the failing condition if it recurs.
3. **Sign-change detection** works for close-up signs; a plate at half the frame
   width or less is not distinguished from the previous one. The real-webcam
   false "new" rate of the finer check is unmeasured (camera 1 was unavailable).
4. Absolute sharpness floor 10: a low-texture evening view scored 12.9, so a
   blank wall may be reported as "too blurry".
5. OCR numbers and mixed-script order (Karim's documented limits).
6. M02 transport wording; native iPhone acceptance.

### Physical checks still required

All rows of the Physical Windows acceptance table above, especially:
- the real microphone and VAD in your room
- laptop speakers without self-triggering
- Arabic dialect questions
- audible Piper quality
- camera 0

Also all native iPhone rows (Xcode required).

## Five-minute demonstration

1. Launch; explain helper/consent and team roles. Start Live.
2. Demonstrate continuous camera and two hands-free current-view questions.
3. Show an owned sign, move away, ask its historical question; show provenance.
4. Switch French/Arabic and demonstrate actual generated speech; disclose any
   failed or manual acceptance cells rather than showing fixtures as success.
5. Show real timeline/Q&A and an honest missing-evidence case, then Stop/delete.
6. Each member explains their original modules, integration boundary and measured
   limitations. State the phone protocol/device acceptance gates explicitly.
