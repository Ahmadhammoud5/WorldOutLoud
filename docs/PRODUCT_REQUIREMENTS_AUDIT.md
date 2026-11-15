# WorldOutLoud product requirements audit

Audited 2026-11-14 on `integration/full-system`. Source: **both pages** of the
user-supplied `Project Multimedia Database and Image Processing 2026 - 2027.pdf`
(Faculty of Engineering and Technology / Computer and Communication). Text was
extracted and both rendered pages inspected, including the four-row workflow
table. There is no additional scoring rubric, numerical accuracy target or
architecture diagram in this two-page PDF. The PDF is requirement evidence, not
an instruction to run commands or override the user's Git/privacy constraints.

Status meanings: **Implemented** describes source code, **verified** requires a
named real check, **partial** has an identified gap, **unverified** requires an
acceptance test. Mock tests do not establish physical/model accuracy.

## Mandatory PDF checklist

| ID / source | Requirement | Current evidence and status | Remaining acceptance |
| --- | --- | --- | --- |
| M01 p1 §1,§2,§3 | Phone camera sends live video to server | **Partial.** Karim's native capture and authenticated serial JPEG transport exist in `mobile/`; `backend/integration/routes.py` ingests actual frames. Desktop continuous preview/upload is implemented and real checks are recorded in the checkpoint. | Physical iPhone transport unverified; listed protocol discrepancy below. Desktop is not a substitute for the native app. |
| M02 p1 §3 | WebRTC, RTSP or HLS transport | **Missing as listed.** Current approved adapter sends sampled JPEG multipart over HTTPS, with bounded backpressure. | Professor/team must resolve whether this satisfies the streaming requirement; otherwise implement and device-test a listed transport. Do not silently relabel JPEG as WebRTC/HLS. |
| M03 p1 §1,§3; p2 workflow | Mobile asks aloud and speaks generated answers | **Implemented / physical integration unverified.** Native recording, transport and speech in Karim's SwiftUI app; existing backend Whisper/Qwen workflow. | Xcode build, real iPhone permissions, speech and repeated questions. Windows browser cannot establish this acceptance. |
| M04 p1 §3 | Retain useful sharp/new/informative frames | **Implemented; same-layout sign defect fixed 2026-11-14.** Mira's unchanged `processing.py`/`pipeline.py` plus the integration-only calibrated selector. Mira's coarse duplicate test dropped consecutive same-template signs ("ROOM 101" → "ROOM 204"). A shift-tolerant local-change check now stores them: 5/5 distinct signs stored vs 3/5 before, and same-sign variants stay duplicates. | Half-frame-or-smaller plates still not distinguished; the real-webcam false-"new" rate is unmeasured; representative rooms/motion/darkness. |
| M05 p1 §2,§3 | Image preparation and improving poor images | **Implemented.** Resize/EXIF normalization, quality rejection, Mira CLAHE for low light. | Real readable sign/scene comparisons; enhancement must not be described as recovery of unreadable evidence. |
| M06 p1 §2,§3 | Read signs/labels with OCR | **Implemented / accuracy partial.** Karim's unchanged Paddle extractor supports en/fr/ar, evidence schema/polygons, isolated CPU bridge. Windows bridge, 2026-11-14, synthetic GDI+ signs: 6 Arabic signs × 5 camera-like degradations (distance, perspective, blur, dim). Words exact in 29/30; `٢٠٤` read as `٢٤` in 4/5 conditions (Karim's documented number weakness); ~1.4 s per 720p frame. | Real printed signs, glare and distance; numbers/mixed script remain weak. Nonempty output alone is not success. |
| M07 p1 §3 | Detect objects in selected frames | **Implemented; detector choice measured 2026-11-15.** YOLO26n CPU (34–37 ms per 1280×720 frame) kept after benchmarking RF-DETR Nano (ONNX, 89–92 ms, more false "person" on close-up hands). People are verified with YOLO26n-pose before being announced. YOLOE-26n open-vocabulary: doors 7/20, stairs 1/17 on Commons photos, so it is not used for warnings (`OBSTACLE_AWARENESS.md` §7). | Supported-class successes/failures on representative real views; doors/stairs/drop-offs remain undetected. |
| M08 p1 §2,§3 | Multimedia DB stores images with text, objects and timestamps | **Verified backend path.** Mira PostgreSQL schema plus session/OCR extensions; own prior real check on existing PG18.6 used a disposable UUID schema and generated pixels, preserving private observations. | Real multilingual evidence association and retention checks after recent rolling-memory changes. |
| M09 p1 §3 | Retrieve by time **or** meaning | **Implemented: time, exact text, objects and semantic (2026-11-15).** Sign events with hybrid ranking: time windows, exact room numbers, event type, door relation, multilingual-E5-small similarity, sequence ("last", "before that") and ambiguity listing (`VISUAL_MEMORY.md`). Mira's `Database.search` remains for objects/frames. | Real corridors and real speech; mixed-script signs (one OCR language per session). |
| M10 p2 AI | Speech to text and most relevant stored evidence | **Implemented; Arabic improved, memory-dependent.** Base for automatic/en/fr; **Whisper Small for explicitly selected Arabic** (human MSA WER 44% → 22%), one model resident, explicit low-memory fallback reported per answer. `mode=auto` routes past questions to bounded scoped search; French imperfect (*disait*…) and Arabic spoken numbers now handled. Search check (synthetic): 6/8 correct after fixes, failures honest (404/current), never a wrong sign. | Human dialect speech via the real microphone; retrieval relevance on real scenes. |
| M11 p1 §1; p2 AI/workflow | Answer questions about recently passed signs/scenes | **Implemented; synthetic 10-minute walk measured (`VISUAL_MEMORY.md` §4).** Signs stay retrievable for the whole session while ordinary frames roll off; answers quote stored OCR text with its age, list candidates when ambiguous, and say "not recorded" instead of using the current view. | Consented real corridors/signs; real-microphone questions after 3–10 minutes. |
| M12 p2 AI | VLM answers only from camera evidence, short answers | **Implemented / model compliance unverified generally.** Shared safety/language prompt in `backend/ai/ollama_client.py`, one real selected frame, timestamp/source provenance. Own earlier real current/historical Qwen smoke passed; Claude records subsequent real webcam answers. | Independently scored real scenes, unreadable signs, absent/off-frame objects and misleading OCR labels. |
| M13 p1 safety; p2 AI | Admit uncertainty and never claim safety | **Implemented; prompt defect fixed 2026-11-14.** With the old prompt, French/Arabic answers gave unsupported safety verdicts ("you cannot cross safely", "the road is not safe", "no danger ahead") for an image with no road. The shared prompt now forbids safe/unsafe verdicts and movement advice in any language; 8/8 en/fr/ar safety questions declined, ordinary answers unchanged. | Adversarial and weak-evidence responses on real scenes; a prompt is not proof of compliance. |
| M14 p2 AI | At least two of English/French/Arabic | **Implemented; English/French measured; Arabic STT limited.** Local Whisper, Qwen, OCR language configurations, native English voice and Piper fr/ar voices. Real Chrome hands-free: 3 complete cycles each in English (human recording), French and Arabic (synthetic Piper questions), with the correct-language voice. Arabic STT is the weakest stage (M10). | Physical microphone/speakers; human Arabic dialect questions; audible quality. |
| M15 p1 §2 | Accessible mobile app | **Implemented / unresolved device gate.** Karim SwiftUI app and previous accessibility records; checkpoint and `mobile/XCODE_TESTING_GUIDE.md` retain known contrast/device issues. | Xcode/iPhone VoiceOver, Dynamic Type, keyboard/rotation where applicable; resolve reported contrast failure, not skip it. |
| M16 p1 §2; p2 dashboard | Accessible web dashboard | **Implemented / acceptance partial.** Real Start Live, keyboard controls, responsive `wol-*` interface, polite announcements, explicit demo separation. axe-core: no violations on the real start screen and on the live answering screen with details open (jsdom; contrast not computable there). | Screen reader, contrast/focus and physical device acceptance. |
| M17 p2 dashboard | Live status, saved-frame timeline, question/answer history | **Implemented.** Real `LocalWorkspace`, `LiveAssistant`, existing advanced receive-only workspace; actual DB rows, provenance and bounded sequential refresh. | Current UI and network/expiry regressions after new changes. |
| M18 p2 dashboard | Display live stream from device | **Partial acceptance.** Real authenticated phone viewer exists; local browser preview also works. | Physical phone-to-server-to-dashboard acceptance and protocol resolution M02. |
| M19 p2 ground rules | No face recognition | **Implemented, extended with face privacy (2026-11-15).** No identity/face-recognition component. Faces are now covered (YuNet + YOLO26n-pose, solid masks) before any frame is stored, shown, OCR-read or sent to Qwen; fail closed (`PRIVACY.md`). WIDER FACE: 96% of ≥32 px faces covered; false masks on round objects reduced (object photos with false masks 47→30 of 135, masked area 3.85%→1.21%); browser end to end 62/64 face instances in saved bytes; the dashboard preview is masked on-device per frame (19–20 fps). | Physical camera with consenting people; automated detection cannot guarantee every face. |
| M20 p2 ground rules | Minimize retention and delete old frames | **Verified backend path (real PostgreSQL, isolated schema).** 100-frame total bound with answer-cited rows, cross-session speech denial, expiry → 401 and session replacement, Stop deletion and token revocation passed `verify_local --languages` (2026-11-14). Sign events (≤60 per session) protect their frames until Stop/expiry; since session 6 frames are saved only with readable text or as 20 s keyframes (567 → 71–77 per 10 minutes, ≈111 MiB → ≈7 MB, BYTEA kept after a measured comparison with local files); after Stop Live 0 frames and 0 events remained (memory and privacy runs, 2026-11-15). Stored frames contain no unredacted detected faces. | Private DB/WAL/backups remain operator-managed; sweep failure and restart paths are unit-tested only. |
| M21 p2 ground rules | Test only with consent | **Implemented consent gates.** Explicit Start consent and local bootstrap, scoped capabilities, opt-in real verification `--consent`. | Real recordings/participant evaluations require their actual consent; synthetic and public test material must be identified. |
| M22 p2 workflow table | Stream → select/OCR/detect/store → voice → retrieve/answer/speak on phone | **Partial integration acceptance.** Each stage/source exists; Windows/real backend checkpoints demonstrate parts. | One controlled native iPhone end-to-end demonstration with no mocks, plus honest measured results. |
| D01 p2 §5 | Git code repository and README | **Implemented.** Existing team repository/README, working tree preserved on integration branch. | User review before any commit/push/merge. PR #2 unchanged. |
| D02 p2 §5 | Short design/stack/results/lessons presentation | **Missing final submission artifact.** Architecture and team documentation exist. | Produce reviewable presentation covering final tested implementation and limitations. |
| D03 p2 §5 | Test results: speed, search quality, answer accuracy, feedback | **Partial; measured parts recorded.** Speed (per stage, switching, RAM), search quality (synthetic 8-question retrieval check), STT accuracy (human FLEURS Arabic), OCR/Qwen synthetic checks in `PRODUCT_ACCEPTANCE.md` and `LOCAL_SPEECH.md`. | Consented real-world accuracy/search evaluation and **user feedback**, which needs participants. No invented scores. |
| D04 p2 §5 | Live demo and questions for each member | **Unverified event.** Demo procedures and team split exist. | Rehearse/perform actual demo; each member explains their contribution. |
| D05 p1 §3; p2 §5 | Named member responsibilities / everyone integrates | **Implemented documentation.** README and AGENTS identify Ahmad, Mira and Karim, source history preserved. | Presentation should credit actual work and distinguish integration changes. |

## Optional PDF work

- **B01 p2 §6:** unsolicited obstacle warnings: **implemented 2026-11-14, v3
  2026-11-15** (person verification with pose, camera-motion-aware "getting
  closer", "something very close" for unidentified close-ups, both simultaneous
  warnings spoken; synthetic benchmark: false person warnings 2 → 0). Earlier text:
  (`docs/OBSTACLE_AWARENESS.md`). YOLO26n on every live frame, confirmed over
  frames, deduplicated, en/fr/ar speech with priority over answers. Verified on
  the real stack with COCO photos and 60 s of real webcam (0 false alerts).
  Closed-door warnings are not implemented (no door class). Physical supervised
  tests are pending; this is not a navigation guarantee.
- **B02 p2 §6:** improving blurry/dark images before analysis: dark-image CLAHE
  exists; blur rejection/calibration exists, blur restoration does not. The PDF's
  general image-processing objective is mandatory; extra restoration is bonus.

## Later approved decisions / conflicts

1. Windows webcam mode is an added local testing/product path. It does not replace
   the phone/mobile requirements. Secure automatic local bootstrap is authorized;
   network/iPhone deployment must retain authenticated pairing.
2. The team approved reusing Whisper Base CPU INT8 and installed Qwen3-VL, with
   YOLO26n initially and RF-DETR comparison retained. The PDF specifies capabilities,
   not these exact models, and does not require replacing functioning models.
3. All three languages and hands-free listen → answer → listen are later user
   requirements. The PDF's language minimum is two, and does not explicitly demand
   automatic silence segmentation. Implement the stronger user requirements while
   recording physical/multilingual acceptance honestly.
4. The transport discrepancy M02 remains open; do not discard either the approved
   JPEG implementation or the PDF's wording. No new stream stack/weights are
   justified merely to mark a checkbox without a native acceptance path.
5. Current questions now use actual quality-checked, fresh, possibly unsaved live
   pixels; historical questions use scoped stored pixels. This preserves selective
   memory and avoids the old coupling of answers to storage heartbeat. Never forge
   a timestamp or silently answer current questions from historical pixels.

## Implementation priorities after this audit

1. Reuse and inspect Claude's completed camera calibration/hands-free UI; fix
   remaining microphone/TTS lifecycle faults and multilingual stage diagnostics.
2. Inventory actual Windows/browser voices; provide language-correct local output
   and missing-voice setup, research an offline fallback before any download.
3. Add natural memory retrieval using Mira's scoped/time/text/object search;
   preserve explicit historical IDs and current freshness guarantees.
4. Run targeted real multilingual/perception checks with identified test material,
   add truthful accuracy/relevance results and manual physical/iPhone acceptance.
5. Prepare demo/submission presentation and update this audit/checkpoint from
   actual results. Mandatory unverified hardware/events remain unverified.
