# WorldOutLoud native iOS full-system integration

Date: 25 November 2026. Source integration commit:
`9ff39c047e4bd709430fb602612cfd27112fde1a` (freshly fetched at task start).
Branch: `feature/karim-ios-full-system-pairing`.
Worktree: a separate `WorldOutLoud-iOS-FullSystem` git worktree of this repository.
No commit, push, merge, stash, reset, clean or changes to existing worktree files.

## Result and acceptance scope

Native six-digit pairing, consent, bounded JPEG ingestion, fail-closed server
preview, stream-backed spoken questions, memory modes and Apple TTS are implemented.
The app remains SwiftUI/AVFoundation, with no WebView and no phone AI models.
Simulator tests use explicitly labeled fixtures; physical iPhone-to-Mac model
acceptance is not claimed. The known upstream seven backend fixture failures
remain visible and unchanged. Verification results below distinguish full runs
from focused reruns and do not count an adjusted fixture as a clean suite.

## Original frontend and preservation

The original app has a NavigationStack, reusable Ocean presentation components,
a camera manager/controller with a synchronized latest-JPEG pipeline, a separate
native recorder and an exclusive audio-session lease shared with AVSpeechSynthesizer.
Snapshot clients, a legacy streaming transport boundary and development scenarios
already existed. The integration branch added manual session capability plumbing.

All three original worktrees were inspected before edits. Their dirty-file hashes
were recorded in `/tmp/wol-ios-preservation.json`; repeated comparisons matched.
The new worktree was based on the remote integration head, not the older detached
installations. Three-way reconciliation preserved the uncommitted Ocean theme,
Home/Help, camera, recording, answer, settings and accessibility improvements.
Conflicting presentation files were reviewed against newer services: newer
network/session services remain intact, and the normal six-digit Live flow replaces
manual credential entry without deleting the legacy component tools.

The original scheme's enabled TTS diagnostic flags were deliberately not copied
into the new normal launch scheme. No signing secrets were copied. Existing UI
tests and their full audits remain; no audit or assertion was removed to get a pass.

## Latest backend and web trace

FastAPI composes the legacy assistant and opt-in IntegrationService. PostgreSQL
stores session-scoped redacted frames, OCR evidence, objects, remembered text and
questions. Mira's selection/deduplication, YOLO, YuNet/pose privacy, Karim's isolated
PaddleOCR process, Whisper and Ollama/Qwen remain server responsibilities.

The browser uses `localSession.ts` → POST `/local/bootstrap` with X-WOL-Pair and
browser Origin → LocalAccess.redeem → HttpOnly Secure SameSite cookie plus CSRF.
POST `/local/session` requires consent, cookie, Origin and X-WOL-CSRF, then returns
a scoped session bearer. `desktopTesting.ts` uploads sampled JPEGs and posts
multipart audio without an image for stream questions. Mode is current, auto or
historical; optional NDJSON streams answer sentences. The native client uses the
normal final JSON response rather than sentence streaming.

The compatibility inventory was created before native implementation at
`docs/IOS_API_INVENTORY.md`; the shared API contract is updated in
`docs/ASSISTANT_API.md`.

## Native pairing and authentication

The browser flow cannot be reused without fabricating browser-specific headers.
The additive `backend/integration/native.py` adapter keeps those checks unchanged.
POST `/native/pair` accepts six ASCII digits as JSON, shares the existing single-use
15-minute code and five-failure/30-second global lockout, and returns a native
capability. Browser and native grants share the four-grant budget. Grants live
only in backend process memory for eight hours; restart revokes them.

Native requests require the exact enabled LAN origin, a private-network peer,
HTTPS and X-WOL-Native:1. Origin/Sec-Fetch headers are rejected; cookies are ignored.
The custom header is a browser preflight barrier, not authentication/attestation.
No CORS policy or web CSRF/Origin check was loosened. A native capability cannot
be obtained from a browser cookie. Operator credentials never reach the app.

POST `/native/session` requires grant Bearer plus consent=true and en/fr/ar language.
A per-grant lock makes repeated/concurrent Start idempotent and serializes deletion.
DELETE `/native/session` deletes only the owned session; DELETE `/native/grant`
also revokes pairing. Existing `/sessions/{id}` endpoints use the returned session
bearer, not the native grant bearer. Both stay in app RAM; neither is persisted in
Keychain/UserDefaults or URLs. Only a validated HTTPS origin persists.

Optional `--lan-hostname <name>.local` adds an exact, certificate-covered native
alias on the same port. It is explicit configuration, not a DNS wildcard or a
browser-origin expansion. Private peer checks still apply. The default is the
printed LAN IPv4 address.

## Native network and lifecycle architecture

`NativeAPI` uses the existing ephemeral URLSession transport: system TLS validation,
no cookies/cache and redirects refused. It supplies typed grant/session/frame/
answer/runtime/memory models and multipart bodies. It validates capability syntax,
protocol, UUIDs, session expiry, bounded frames/audio, acknowledgment sequences and
answer mode. It handles HTTP statuses, malformed JSON, TLS/network failures and
cancellation without reflecting private vendor errors or logging payloads.

`NativeLiveModel` separates disconnected/checking/ready/pairing/paired/starting/live/
reconnecting/expired/stopped/error states. Live requires consent, microphone and
camera permissions and a server-created session. Backgrounding/locking, leaving
Live and interruptions stop capture, cancel requests, stop speech and clear local
evidence/consent. Re-entry never silently restarts capture. Stop requests deletion;
failed deletion is visibly unconfirmed and retryable, with server expiry as the
remaining bound. Network recovery sends only new frames for up to about 20 seconds;
audio questions are never automatically retried. Session expiration requires fresh
consent; grant expiration/restart requires re-pairing.

## Camera and privacy preview

The existing rear AVFoundation camera is reused. Capture/encoding is off the main
thread, with discarded late AVFoundation buffers and a single newest encoded slot.
Live encodes up to 1280 pixels and quality 0.7 by default, with functional bounded
resolution/quality controls. The pump serially sends one request at a time, normally
at most 2.5 samples/s; low-power mode uses 960 pixels and 1 sample/s. It reads the
newest slot after each acknowledgment and never builds a retry backlog.

JPEG pixels rotate with device orientation; receipt timestamps, monotonic sequence,
encoded dimensions, round trip and processed acknowledgments are tracked. Upright
JPEG/multipart field names match the current backend. Capture direction is sent
as unknown rather than assuming the camera faces the person's direction of travel.
Native motion-derived obstacle warnings are not implemented.

The Live screen has no raw AVCaptureVideoPreviewLayer. It decodes only the matching
server acknowledgment's preview when privacy.status=redacted. Missing/failed/invalid
or stale samples are hidden. A separate deadline clears a preview three seconds
after capture, independently of slow status requests. There is no raw fallback or
raw image persistence. Native does not embed MediaPipe JavaScript/WASM or need its
assets. The separate web assets are nevertheless reused in the new worktree so
switching the backend does not repeat the previous browser missing-assets problem.

## Voice, AI and speech

The existing AVAudioRecorder records M4A/AAC with existing duration/size bounds,
protected temporary storage, interruption handling and deletion. The native flow
loads bounded audio off the main thread, pins current evidence through /prepare,
and posts audio to `/sessions/{id}/assistant/ask` with mode and language_hint.
It never adds an image to a stream-backed request. Current/auto/explicit historical
modes and session memory remain backend-managed. Memory events and frame IDs are
available through Refresh Memory. Historical answers are labeled as historical.

### Automatic conversation (default, matching the web Live Assistant)

Live with the microphone on is hands-free: no Record/Stop/Send. The existing
`VoiceRecordingModel`/AVAudioRecorder and the 200 ms Live monitor drive one
half-duplex loop in `NativeLiveModel.driveHandsFree()`:
listen → speech detected → silence → `voice.stop()` → `/prepare` + stream-backed
`/assistant/ask` → answer shown → AVSpeechSynthesizer (if automatic speech is on)
→ 0.5 s echo guard → listening again. The first listen per session says
"I'm listening. Ask me anything." (en/fr/ar), like the web notice.

`NativeVoiceActivity` (pure struct, unit-tested) ports the web detector
(`web/dashboard/src/services/voiceActivity.ts`) to recorder metering: 0.6 s
noise-floor calibration, start at 3× the floor (≥ -40 dBFS) for 0.2 s, continue at
1.8×, 1.0 s trailing silence (web 0.8 s; metering is smoothed), voiced totals under
0.4 s discarded without upload, 25 s hard cap, and a silent recording recycled every
12 s so the temporary file stays bounded. Existing 60 s/10 MiB recorder limits remain.

Guarantees: one recording and at most one question in flight; never recording
while speaking or processing; no automatic retry of private audio; stale callbacks
are fenced by recorder and microphone generation tokens. Three consecutive failed
questions or microphone interruptions pause automatic listening with on-screen
guidance (the web pauses after repeated failures too); toggling the microphone resumes.
Manual Record/Stop/Send remains only as a Live Settings fallback
("Automatic conversation" off).

### Microphone ON/OFF (native and web)

A prominent button-style toggle (mic / mic.slash icon, text and VoiceOver value)
plus a status line: Microphone off, Requesting permission, Permission denied,
Unavailable, Listening, Hearing you, Processing, Paused while speaking, Manual.
VoiceOver announces key changes. The preference persists (`nativeMicEnabled`).

Off: cancels VAD state, discards and deletes any unfinished or unsent recording,
releases the recorder lease and deactivates the audio session (`driver.cancel()`),
blocks manual and automatic submission, and never restarts listening. Camera
capture, uploads, privacy preview, detection/OCR, memory, diagnostics and the
session continue untouched. A question already uploading may finish and is spoken
per the speech settings (speaker output is separate from the microphone).
On: checks/requests permission (generation-fenced), then resumes listening on the
same session; audio from before muting is never submitted.

Camera-only Live: with the microphone off, Start requests only camera permission.
With it on, a denied microphone no longer blocks Live: the camera streams and the
status shows guidance with an "Open iPhone Settings" button. Consent text covers
spoken questions only while the microphone is on.

Web: `micOn` joins `LivePrefs` (persisted per browser). Off calls the existing
`HandsFreeListener.stop()` — tracks stopped, AudioContext closed, partial utterance
dropped — and discards a MediaRecorder fallback recording; the camera stream,
controller and backend session are not recreated. On creates a fresh listener; if
an answer or question is in progress it starts paused and the existing half-duplex
resume path reopens it. `role="switch"` button with icon and text next to Ask;
Alt+M shortcut; "Microphone off" phase in en/fr/ar; Ask is disabled while off.

Apple AVSpeechSynthesizer uses installed en/fr/ar voices, answer-language matching,
voice selection, adjustable rate, optional automatic speech, Replay and Stop.
Recorder and speech share the existing exclusive lease; the app does not record
its spoken answer. Missing voices produce visible guidance, without cloud or Piper
fallback. OCR/session language, transcription hint and TTS voice are separate.
Arabic answers use RTL presentation. The surrounding interface remains English.

There is no text-question box because the scoped stream question endpoint is audio
based; legacy /ask requires an image. There is no silent snapshot substitution.

## Settings and diagnostics

Settings implement pairing/disconnect, language selections, voice/rate/automatic
speech, protected-preview visibility, low power and JPEG settings. Capture settings
apply on the next explicit session. Diagnostics report measured captured/transmitted/
acknowledged/not-stored/dropped counts, sequence, JPEG resolution, transmission and
verified-preview rates, frame/network and question latencies, last error, session
expiry, backend-reported OCR/detector configuration and actual Qwen/runtime state.
Unknown is distinct from zero/ready; /health proves liveness only.

## Backend changes and justification

- New native adapter: avoids browser header spoofing and reuses existing security policy.
- FastAPI router/middleware registration: applies existing TLS/body limits/no-store rules.
- Optional exact native .local alias and certificate issuance: supports native LAN hostnames
  while preserving browser origin checks.
- Launcher uses getattr(CREATE_NO_WINDOW,0) at all three Windows-only call sites.
- New Mac wrapper reuses installed dependencies and ignored resources, refuses an
  occupied port, and never replaces the working server or installs/downloads models.
- Shared API docs updated; no database schema, model or safety prompt changes.
- The microphone ON/OFF and automatic-conversation work needed no backend change: completed
  utterances use the existing multipart stream-question contract.

## Reused dependencies and local resources

SwiftUI, Foundation/URLSession, AVFoundation, CoreImage, UIKit and Apple speech;
no third-party Swift package or on-phone AI download. Python requirements, OCR
pins, dashboard manifest/lockfile and schemas are unchanged from the working
installation. The wrapper reuses the installed backend .venv, detector target,
original .venv-ocr, model files and existing mkcert CA. Resource symlinks, TLS keys,
node_modules, browser models, dist and build products are ignored, never staged.

## Verification results

Final verification ledger will be inserted here after the simulator runs finish.

## Known limitations and physical acceptance

No physical native acceptance or native-to-real-Qwen inference is claimed. Xcode
recognizes the iPhone 15 Pro but currently reports it unavailable. A Release hardware
build is unsigned; connect/unlock/trust the device and select a signing team before
running. See `docs/IOS_PHONE_PAIRING.md` for exact commands and the 20-step controlled
indoor checklist covering privacy, real speech/vision/OCR, languages, VoiceOver,
rotation, interruption, restart, expiration and cleanup.

Preview is sample-rate server output, not a smooth local masked video. Sentence-by-
sentence NDJSON speech, native motion-assisted obstacle warnings and translated
interface strings are not implemented; final JSON answers, automatic conversation with
a manual fallback, server model processing and memory modes are integrated.
Remaining web-only features: proactive spoken obstacle warnings and their arbiter,
earcon tones, the on-device smooth MediaPipe preview, streamed sentence-by-sentence
speech, Piper voices, keyboard shortcuts and a translated interface. Native VAD uses
200 ms recorder metering, not 20 ms Web Audio frames; it has no pre-roll buffer
(the recording already runs before speech) and no early "pause" prefetch event.
Thresholds need tuning on the physical iPhone in quiet and noisy rooms. Physical Arabic OCR/STT,
face-masking effectiveness and model accuracy require evaluation. Immediate remote
cleanup cannot be guaranteed while offline or after process termination; the server
retention bound still applies. Pairing grants are process-lived, not durable login.

## Changed and added files

Added: `backend/integration/native.py`, `tools/start_native_mac.py`,
`tests/test_native_pairing.py`, `mobile/WorldOutLoud/App/NativeAPI.swift`,
`NativeLiveModel.swift`, `NativeLiveView.swift`, `Views/Components/PremiumTheme.swift`
(preserved Ocean theme), `WorldOutLoudTests/NativeFlowTests.swift`,
`NativeIntegrationTests.swift`, `WorldOutLoudUITests/NativeUITests.swift`, this report,
`docs/IOS_API_INVENTORY.md`, `docs/IOS_PHONE_PAIRING.md`, `HANDOFF.md`.

Modified: `.gitignore`, `backend/main.py`, `tools/local_app.py`, `docs/ASSISTANT_API.md`,
the Xcode project/scheme, app entry, audio/camera services and models, streaming and
voice view models, Home/Camera/Snapshot/Settings/Voice screens, accessible action and
health progress styles, `CameraFramePipelineTests.swift`, `OpeningScreenUITests.swift`,
`StreamingUITests.swift`; web `components/LiveAssistant.tsx`, `components/Icons.tsx`,
`services/preferences.ts`, `tests/liveAssistant.test.tsx` (microphone switch).

Ignored local resources (never stage): `data/` (TLS copies, runtime), `models` and
`yolo26n.pt` symlinks, `mobile/Configuration/Signing.local.xcconfig` (personal team).
