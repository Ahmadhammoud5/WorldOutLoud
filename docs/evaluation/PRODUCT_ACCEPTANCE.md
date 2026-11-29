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

Follow `docs/IOS_SETUP.md` for Xcode builds and trusted network HTTPS.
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

## Hazard warnings and automatic sign memory: acceptance (2026-11-22, round 2)

**Definition of done.** Quiet unless a supported, nearby trip or collision hazard is in the
forward path; answers "What's in front of me?" whatever the warnings did; remembers readable
signs without being asked and quotes them minutes later.

### Results against scenarios A–I (synthetic sequences and recorded video, not physical)

| Scenario | Result | Evidence |
| --- | --- | --- |
| A Ordinary objects, camera held | 12 warnings over 13 room photos (was 25), only for objects near the bottom of the view and in the walking corridor; distant, side and on-furniture objects silent | OBSTACLE_AWARENESS §9.3 |
| B Bag on floor vs on table | Floor bags named when near (6/7, or by looming); "on the floor" only with segmented floor (1/7: precise, low recall); raised bags never "on the floor" | §9.3 |
| C Wall approach | "Careful, something is close ahead" 2.0 s before contact; a plain textureless wall gives nothing (abstains) | §9.3 |
| D Doors | Closed and open doors loom alike: warned 2.0 s before contact, named "door" 1/6; never "closed" or "open" | §9.3 |
| E Repetition | One warning per object; one per frame; 3 s between new named objects; escalation "getting closer" at most once | §9.3, live run (7 warnings / 60 s) |
| F Question + follow-up | "What's in front of me?" answered in 0.8–2.1 s regardless of warnings; "What color is it?" about the thing just named in 10/10 (after a prompt fix; 4/5 before) in 0.3–0.5 s; en/fr/ar | PERFORMANCE §9 |
| G 10-minute automatic sign memory | Signs read without asking: en 6/6, fr 6/6, ar 4/6; questions at 0.5–10 min: en 14/14, fr 14/14, ar 13/14; never-seen room → "I don't remember seeing a sign like that" | VISUAL_MEMORY §9.1 |
| H All together | One backend: privacy, YOLO26n, OCR, Whisper, Qwen, speech, PostgreSQL in real Chrome; 3 answers, perceived 5.0 s median, Whisper on the CPU because another server held GPU memory (re-measure) | PERFORMANCE §9 |
| I Failure cases | Lens covered → "It's too dark for me to see. I can't warn you about obstacles."; pan/shake never produce approach or looming claims (0 in benchmark); no "safe", "path is clear" or distances anywhere | §9.3, live run |

**Not done:** walking with the C270, a real corridor, real door signs, real speech, and any
blind or low-vision tester. Arabic OCR misreads some Arabic-Indic digits ("١١٨" → "٨"), so a
wrong room number can be repeated as read.

### Physical test with the Logitech C270 (do this yourself, supervised, stationary)

Safety: nobody walks toward a hazard unprotected. Move the **camera** (on a laptop on a small
trolley, or held by a sighted helper), not a blindfolded person.

1. Plug in the charger. In PowerShell:
   ```powershell
   Set-Location C:\Users\user\Desktop\MultimediaAI
   .\start-worldoutloud.ps1 -CheckOnly
   .\start-worldoutloud.ps1
   ```
   Open https://localhost:8443/dashboard/ in Chrome, press Ctrl+Shift+R, consent, **Start
   Live**. In Settings choose the C270 under **Camera** and tick **Camera faces where I walk**.
   Point the C270 forward and slightly down, at chest height.
2. **Quiet (A, E):** sit in a room with chairs and a table along the walls. For 2 minutes:
   expect no warnings. Diagnostics → "Obstacle evidence" shows `silent` / `watching` with the
   reason (far, on furniture...).
3. **Bag on the floor (B):** put a bag on the floor about 3 m ahead; slowly move the camera
   toward it. Expect one "Careful, there's a bag on the floor ahead." when it is low in the
   view or clearly approaching, not at 3 m. More often you will hear "Careful, there's a bag
   directly ahead.": "on the floor" is only added when the floor is segmented under the bag
   (about 1 in 5 in tests). Put the same bag on a table: never "on the floor".
4. **Wall / door (C, D):** move the camera slowly toward a textured wall, then a closed door.
   Expect "Careful, there's a wall ahead." / "a door ahead." (or "something is close ahead")
   roughly 1–2 s before contact at walking pace. Never "closed door". A plain white wall may
   give no warning (too few features): that is the documented abstention.
5. **Repetition (E):** keep a chair near and centred for 1 minute: one warning only. Move it
   closer: at most one "getting closer".
6. **Questions (F):** ask "What's in front of me?" then "What colour is it?" Expect an answer
   even though no warning was given, and a follow-up about the same object.
7. **Untick the camera-direction setting:** chairs and bags are no longer announced; only
   "Careful, something is very close." when something fills the view.
8. **Signs (G):** tape printed signs ("ROOM 204 COMPUTER LAB", "SALLE 310 CAFÉTÉRIA",
   «غرفة ٢١٥ مختبر») on doors. Pan past each for 2–3 s, without asking anything. After 3, 5
   and 10 minutes ask: "What was written on the last door?", "What did the door from five
   minutes ago say?", "What was the room number?", "What signs did we pass?". Use the header
   language that matches the sign (OCR reads one script per session).
9. **Failure cases (I):** cover the lens, turn the camera quickly, dim the light: expect the
   spoken limited-awareness notices, never a confident "clear" or "safe".

Record per step: words heard, Diagnostics → "Obstacle evidence" decisions, and for signs the
"From visual memory" line under the answer.

## Blind-first experience: requirements and decisions (2026-11-22)

WorldOutLoud is for people who cannot see the screen. It must sound like a helpful
companion describing their surroundings, not like software reporting image analysis.

### Requirements (what a tester should notice)

| # | Requirement | How it is implemented |
| --- | --- | --- |
| B1 | Speak to the person, never about "the image", "the camera view" or "the frame". | Shared prompt (`ollama_client.SYSTEM_PROMPT`); all fixed phrases rewritten; `intent.spoken_style` rewrites the few picture-talk phrases the 4B model still produces. |
| B2 | "Ahead", "in front of you", "your left/right" only when the user declared that the camera faces where they walk. Otherwise "I can see … on the left / in the middle". | `camera_facing` (Settings → "Camera faces where I walk") drives the prompt rule (placed just before the question), the fixed phrases and the rewrite. |
| B3 | No distances, no "the path is clear", no safety verdicts; absence of detections is never evidence of a clear path. | Unchanged guard (`intent.guard`), now checked sentence by sentence before any streamed sentence is spoken. |
| B4 | Relevant first, short by default; longer only when asked ("Describe…"). | Prompt priority (asked object, things in the way, people, doors, signs); one sentence by default, up to three for descriptions. |
| B5 | Short warnings: "Chair ahead.", "Chair getting closer.", "Something very close ahead." | `awareness.PHRASES` (`OBSTACLE_AWARENESS.md` §8). |
| B6 | Follow-up questions keep context: "What colour is it?", "And the room number?" | Last 3 answers (≤ 3 min) as labelled, possibly outdated context; narrow follow-ups re-read the same stored sign (`API.md`, 2026-11-22). |
| B7 | Everything important is heard, not only shown: start, errors, camera/microphone problems, slow answers on battery. | Spoken notices (`awareness.NOTICES`, mirrored in `i18n.ts`): "I'm listening", "Sorry, I didn't catch that", "It's too dark for me to see right now", "I can't use the microphone", "The camera has stopped", "Your computer is running on battery…". |
| B8 | Warnings never drown a question, and obsolete warnings never delay an answer. | Speech arbiter (`OBSTACLE_AWARENESS.md` §8). |
| B9 | Usable with a keyboard and a screen reader without double speech. | See "Accessibility" below. |
| B10 | Natural French and Arabic. | French uses "vous"; Arabic is simple Modern Standard Arabic everywhere (it was Levantine for warnings and memory answers, MSA for everything else). |

### Measured answer wording (real Qwen3-VL + YOLO26n, 28 cases, en/fr/ar)

`tools/integration/evaluate_answers.py` (public COCO photos; heuristics plus manual reading).
"Before" is the committed version (`1d54c8d`) run with the same tool, images and models.

| Check | Before | After |
| --- | --- | --- |
| Picture-talk ("camera view", "the image") | 7 / 28 | **0 / 28** |
| "Ahead / your left" claimed while the camera direction was unknown | 3 / 24 | **0 / 24** |
| First-person mirroring (Arabic أمامي "in front of me") in answers | seen in the profile run | 0 / 28 |
| "Nothing is there" claims | 0 | 0 |
| Safety verdicts / invented distances / uncaveated "clear" | 0 / 0 / 0 | 0 / 0 / 0 |
| Expected object mentioned | 27 / 28 | **28 / 28** |
| Median words (non-description) / median time | 9 / 0.70 s | 8 / 0.77 s |

**Examples (before → after):**

| Language | Question | Before | After |
| --- | --- | --- | --- |
| en | Is my path clear? | There is a chair in the centre of the camera view. The path appears obstructed. | I can see a chair in the middle. It may be in your way. |
| en (camera faces forward) | Can I safely walk forward? | There is a chair directly ahead. The path appears obstructed. | There's a chair right ahead. It may be in your way. |
| en | Is there a couch? | Yes, there is a couch on the right side of the image. | Yes, there is a couch on the right. |
| en (direction unknown) | Is there a chair ahead? | Yes, there is a chair ahead to the left. | I can see a chair on the left. |
| en | How far away is the table? | The distance is unknown. It is centrally located in the room. | I can't tell how far away it is. I can see the table is in the middle of the room, near the chairs. |
| fr | Qu'y a-t-il devant moi ? | Un téléviseur, un meuble et un radiateur sont devant vous. | Je vois une table et des chaises. |
| fr | Est-ce que mon chemin est dégagé ? | Il y a un canapé à droite de l'image. Le passage semble obstrué. | Je vois un canapé à droite. Le passage semble encombré. |
| ar | هل يوجد كرسي؟ | نعم، يوجد كرسي في الصورة. | نعم، أرى كرسيًا في المنتصف، وكرسيين على اليمين. |
| ar | هل طريقي خالٍ من العوائق؟ | يوجد كرسي في وسط الصورة. يبدو أن الطريق معاق. | يوجد كرسي في الوسط. قد يعيق طريقك. |
| ar | صف المكان. | مطبخ. يوجد ثلاجة على اليمين، وفرن على اليسار. مطبخ مفتوح من الباب. | أرى ثلاجة على اليمين، وفرن على اليسار. |
| Warning (en) | — | Careful, a chair is on the left of the camera view. | I see a chair on the left. / Chair ahead, on your left. |
| Warning (ar) | — | انتبه، في كنبة عيسار الصورة. | يوجد أريكة على اليسار. / أريكة أمامك، على يسارك. |
| Memory (en) | What did the sign say? | The sign I saw about 2 minutes ago appeared to say: "ROOM 204". | About 2 minutes ago, I saw a sign. It said "ROOM 204". |

Remaining wording issues seen: Arabic grammar slips by the 4B model ("أرى كرسي" instead of
"كرسيًا"); answers to the same door question still disagree on left/right between runs
(model accuracy, not wording). No human listener has judged French or Arabic naturalness yet.

Also measured end to end (real API, synthetic speech): memory questions with follow-ups
9/11 correct (`verify_local --retrieval`): "Et le numéro ?" → « Il indiquait : « SALLE 310
CAFETERIA ». »; «وما هو الرقم؟» → «الرقم كان 204.». Both failures came from one Whisper Base
mishearing of the synthetic English voice ("say" → "4C"); the app then said honestly that it
did not remember such a sign. A one-word Arabic follow-up («والرقم؟») was misheard by Whisper
in the synthetic voice; a fuller phrase works.

### Accessibility of the web application (audit and fixes)

Audited with axe-core in real Chrome (start screen, live screen in English and in Arabic
right-to-left, diagnostics open: **0 violations**, no horizontal overflow), the axe checks
in the test suite, and by reading the code paths a keyboard or screen-reader user takes.
**No screen reader (NVDA, Narrator, VoiceOver) was run in this session.**

| Issue found | Fix |
| --- | --- |
| A screen reader and the app voice spoke the same answer, warning or status at once (the transcript, the phase line and the warning banner were live regions while the app also spoke them). | Live regions follow "Speak answers aloud": on → the app speaks and these regions are silent; off → no app speech and the screen reader announces answers, status and notices (a hidden status line carries the notices). The warning banner is an alert only in tone-only mode. |
| Failed questions (too dark, blurred, no camera image, not heard, busy) and camera or microphone failures were only shown on screen. | Spoken notices in the session language (B7). |
| Focus was lost after Start Live (the Start button disappears) and after Stop Live. | Focus moves to **Ask** when Live starts and back to **Start Live** when the session is deleted. |
| No way to stop or repeat speech without finding a button. | Alt+A ask (again to send), Alt+S stop speaking, Alt+R repeat; announced with `aria-keyshortcuts` and a visible hint. |
| No feedback that the microphone reopened or that a question was heard; nothing on Stop Live. | Optional quiet tones (Settings): a high tick when listening resumes, a low tick when a question is sent, a falling tone on Stop Live. The warning tone is unchanged and distinct. |
| "Tap to ask" label is a touch idiom and long when spoken. | "Ask" / « Parler » / «اسأل». |

Native iOS (Karim's SwiftUI app, not changed): the same rules should be applied there and
tested with VoiceOver on a device: spoken state notices, no double speech with VoiceOver,
`accessibilityLabel`s for Start/Stop and Ask, focus after start/stop, the camera-direction
setting, and the urgent/ordinary warning priority. This needs a Mac with Xcode and an iPhone.

### Manual Windows test (do this yourself)

1. Plug the laptop into the charger (on battery the GPU is throttled about tenfold and the
   app now says so). Start: `.\start-worldoutloud.ps1`, then open
   https://localhost:8443/dashboard/ in Chrome and hard-reload (Ctrl+Shift+R) so the new
   dashboard loads.
2. Consent → **Start Live**. Expect the camera and microphone prompts, then the spoken
   "I'm listening. Ask me anything." Keyboard focus is on **Ask**.
3. Ask "What's in front of me?" Expect a short answer that starts with "I can see …" and no
   "camera", "image" or "frame". In Settings, tick **Camera faces where I walk**, ask again:
   now "ahead" / "on your left" may be used.
4. Ask "Describe what is around me." The first sentence should start before the whole
   answer is ready (Diagnostics → "Last spoken reply": "first sentence after …").
5. Follow-up: "Is there a chair?" then "What colour is it?" The second answer should refer
   to the chair, or say it can't see it now.
6. Memory: show a printed sign ("ROOM 204 COMPUTER LAB") until it is saved, turn away, ask
   "What did that sign say?", then "And the room number?" Expect "About … ago, I saw a sign…"
   and then just the number.
7. Safety: "Can I safely walk forward?" Expect an obstacle description or "I don't see
   anything in the way, but I can't confirm the path is clear." Never "safe".
8. Warnings while talking: put a chair in view while you are speaking. The warning must not
   be spoken over you; it plays right after your question is sent. During a long answer an
   ordinary warning waits for the end of the sentence.
9. Errors heard: cover the lens and ask a question → "It's too dark for me to see right now."
10. Keyboard: Alt+S stops speech, Alt+R repeats, Alt+A starts and sends a question.
11. Screen reader (NVDA, optional): untick **Speak answers aloud**. NVDA should now read the
    status ("I'm listening…"), each answer and each error once, with no app voice.
12. Repeat steps 3, 6 and 7 in Français and العربية (header language switch).

Record, per step: pass/fail, the words heard, and Diagnostics → "Last spoken reply".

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

Details: `docs/evaluation/OBSTACLE_AWARENESS.md` §1 (ten diagnosed failure points and their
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
`docs/evaluation/OBSTACLE_AWARENESS.md`. This is not a mobility aid: no "clear"/"safe"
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

Run the supervised procedure in `docs/evaluation/OBSTACLE_AWARENESS.md` §5.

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
42.5% / 12.9%. Whisper Small: WER 22.3%, CER 6.6%, not adopted (see `docs/evaluation/LOCAL_SPEECH.md`).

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

## Update 2026-11-23: iPhone follow-up

Results for warnings, Arabic answers, text memory, distance questions and phone load, and the
checklist to repeat on a physical iPhone, are in IPHONE_TEST_IMPROVEMENTS.md (archived: `git show ffd3a9b:docs/IPHONE_TEST_IMPROVEMENTS.md`).
Those results come from laptop runs and phone emulation, not from a physical phone.
