# WorldOutLoud iPhone app

Karim's native SwiftUI iPhone app, targeting iOS 18.0 or later with Apple system
frameworks only. Open `WorldOutLoud.xcodeproj` and use the shared **WorldOutLoud**
scheme. Development uses Xcode 27.2 / Swift 6.4.2 on Apple Silicon.


## Latest physical Streaming verification — user reported

Karim personally verified the current presentation on his **iPhone 15 Pro**:

| Check | Result |
| --- | --- |
| Normal-mode Streaming preview visible | PASS |
| Normal-mode Streaming preview moving | PASS |
| Production streaming correctly unavailable | PASS |
| Mock streaming preview remains moving | PASS |
| Delivered-frame counter increases | PASS |
| Preview remains moving after Stop Streaming | PASS |

These user-reported results supersede earlier pending statements for these six
checks. They verify local camera preview and mock frame delivery only. **Real
iPhone-to-website streaming and backend frame receipt were not tested.** Landscape,
maximum Dynamic Type, compact speech controls and missing-server VoiceOver checks
remain separate acceptance work unless explicitly reported elsewhere.

## Stabilization: shared Streaming preview and handoff

**Current QA has one unresolved audit failure.** Latest UI verification:
33 of 34 UI/accessibility tests passed (including the added visible-caption control);
the earlier 132-unit run passed. There is one unresolved contrast
failure in the missing-server screen. The auditor maps an offscreen mock-description
label onto Back-header pixels. No issue was filtered; unsuccessful experiments
were reverted. All six Streaming UI cases, seven focused presentation checks,
final 132-unit rerun and four final build variants passed. OCR: 78 unit tests and
three simple provisioned offline smoke fixtures passed. Dashboard: 38 tests,
TypeScript and production build passed. See the latest testing-guide section for
exact evidence, artifacts and required audit/device follow-up. This is readiness
for contract collaboration, not full QA sign-off or permission to merge.


The Streaming sheet now displays the **same local camera session** as the Camera
screen. A pinned preview stays visible above scrollable status/controls/counters
through idle, connecting, streaming, stopped, failure and retry. Verbose copy is
expandable under Preview and privacy details, after the controls. Its height adapts
to the available sheet height; Back/header stay outside the scroll region. At
maximum Dynamic Type and in landscape, scroll only the controls/evidence area.

`CameraScreen` passes its existing `CameraManager`; it detaches its underlying
preview layer while the sheet presents `CameraStreamingView`, then restores the
binding on dismissal. Both layers use `camera.session`; the sheet creates no
session, input, output, encoder or camera owner. Start/Stop only controls the
existing transport model. No camera start/restart is added on sheet appearance,
state changes or transport retry. The original capture owner still handles
permission, background/foreground and camera exit. Missing/denied camera states
show honest fallback guidance; Simulator never claims to show live pixels.

A compact speech-control row also reproduced an unfiltered inaccessible-text
audit failure. Phone-width answer/speech controls now stack; rows are retained
only on wider layouts. An explicit visible-language-control audit supplements the
existing answer audit. The native speech engine, language behavior and audio
cleanup are unchanged; physical recheck is still required after this layout fix.

The sender abstraction and latest-slot/backpressure behavior are unchanged.
Normal Debug and all Release builds still disable production streaming; explicit
Debug diagnostics still use the memory-only transport. No endpoint, auth token,
wire schema, network implementation or backend/CV/database change was added.

Karim now reports physical English/French/Arabic TTS, Stop/Replay, all mock stream
modes, recovery/cleanup and camera reuse passed; native accessibility checks were
completed. These are **user-reported checks of the preceding implementation**,
not agent-performed acceptance. The six latest checks above additionally verify
the current Streaming preview and mock delivery. Arabic speech remains
somewhat unnatural. Native speech, offline diagnostics, recording states and
cleanup are preserved; stopped recording still exposes disabled Stop and enabled
Record Again with existing state text/accessibility hints. No unrelated screen
redesign was made.

The current moving preview checks passed as reported above; landscape and
maximum-text layout still require the separate physical recheck in [XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md). The
integration handoff (archived: `git show 8c48730:mobile/INTEGRATION_HANDOFF.md`) lists exact backend/auth/session/web
subscription requirements for Ahmad and evidence/database/retention agreements
for Mira. It is a pending-agreement checklist, not competing API documentation.
Components are ready for contract/adapter collaboration, not real streaming.

## Current independent QA (13 November 2026)

The app is implemented with native speech and mock-only streaming diagnostics;
real backend/streaming integration is still pending. Karim reports that his
**physical iPhone 15 Pro** successfully launched the app and verified local camera,
microphone, Record/Stop/Record Again, snapshot pairing, missing-server handling
and disabled production streaming. These user-reported checks were not repeated
by this agent. Native multilingual voice quality, audio interruptions/routes,
VoiceOver and maximum-text physical acceptance remain pending. No physical
screenshots accompanied this QA request, so none was reviewed as new evidence.

A new **Debug-only** entry reuses `AssistantTestScenario`, `AssistantQuestionModel`,
`VoiceRecordingView` and the real `AnswerSpeechService` for offline physical TTS:

```text
--tts-diagnostics en
--tts-diagnostics fr
--tts-diagnostics ar
```

Enable only one flag/value pair in Xcode Run Arguments, select Debug and your
phone, then open **Native Speech Test — Mock Answer** on Home. Each answer is
labelled fictional test data. No camera/audio draft, upload or backend is needed;
there is no autoplay. Speak, Stop and Replay use real AVSpeechSynthesizer on the
phone. Do not use the Simulator-only silent `--speech-test` for physical testing.
No normal/Release behavior or signing setting changed. Unknown language arguments
leave the diagnostic hidden. Existing permission/recording controls remain local
and can test microphone handoff; Record clears the answer before capture.

Streaming flags remain `--streaming-diagnostics` plus `success`, `slow`,
`connect-failure`, `send-failure`, or `retry`. Only an explicit Debug diagnostic
uses the memory transport; normal Debug and Release streaming stay disabled.
No backend integration, protocols, model downloads or teammate changes are part
of this QA. **Stop** deliberately remains visible but disabled after recording;
**Record Again** is the enabled next action. A new accessibility hint and a UI
assertion make this behavior explicit.

Fresh independent QA passed **130 unit tests + 32 UI/accessibility tests (162
total, zero failures/skips)**. Debug/Release Simulator and unsigned Debug/Release
iPhone builds all passed. Release binary inspection confirmed diagnostic flags
are absent; personal project/signing settings are unchanged. The 78 OCR tests,
33 dashboard tests, TypeScript and dashboard production build also passed. Native
results/logs: `/tmp/worldoutloud-qa/Full.xcresult` and accompanying logs. No physical
TTS pass or backend integration is claimed by these automated results.

See the current section at the top of [XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md)
for exact launch setup, all 12 physical acceptance checks, evidence categories,
streaming failure expectations and current verification artifacts. Older result
counts and backend instructions below are historical/future integration material;
do not contact a live backend during this independent QA milestone.


## Current behavior and privacy

The accessible opening screen retains **WorldOutLoud**, **AI Visual Assistant**,
and **Start Camera**. The button now navigates to a local rear-camera preview.
On a physical iPhone, the app requests video permission only after entering this
screen. `NSCameraUsageDescription` is generated from the app target settings.
Denied access offers **Open Settings**; restricted access explains the restriction.
Unavailable hardware, interruption and configuration/runtime failures have clear
messages, and recoverable states offer **Try Again**. Back closes the preview.

The app shares one camera session between `AVCaptureVideoPreviewLayer` and an
`AVCaptureVideoDataOutput`. Selected frames become in-memory JPEGs at approximately
one frame per second, with only the latest JPEG retained. The camera pipeline
does not save images or process OCR. The separate Voice Question screen now offers
temporary local microphone recording, described below. The camera’s Ask a question
button now opens that recorder and pairs a snapshot only when Record is pressed.
The camera workflow now uploads the selected JPEG and M4A only after an explicit
Send to AI. Home Voice Question remains audio-only and local. A fresh install is
unconfigured; saved backend settings also support an explicit health test. The preview does not describe the scene
or provide navigation or safety advice. Production live video transport and visual memory
are not implemented.

Successful camera-question answers offer **Speak Answer**, **Stop Speaking** and
**Replay Answer** using native iOS voices for English, French and Arabic. Speech
starts only on an explicit playback action. See [native answer speech](#native-answer-speech-november-13-2026)
for lifecycle handling, architecture and test coverage.

Camera → **Streaming** now exposes availability and an explicitly enabled Debug
mock diagnostic. Production transport stays disabled because no streaming contract
exists in this checkout. See [streaming foundation](#live-camera-streaming-foundation-november-13-2026).

Simulator deliberately shows **Camera unavailable in Simulator**, with instructions
to use a physical iPhone; it requests no permission and starts no capture session.
It never presents a simulated image as a working camera.

## Architecture (MVVM)

See [XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md) for opening/running the project,
automated tests, physical-device acceptance and debugging. The folders below are
real filesystem folders mirrored by explicit PBX groups in Xcode's Navigator;
this project does not use synchronized folder groups.

```text
mobile/
  WorldOutLoud/
    App/
      WorldOutLoudApp.swift
      AppDependencies.swift
      TestSupport/                 Debug scenarios / explicit streaming diagnostics
    Models/
      Camera/                      CameraFrame, CameraStatus, StreamingFrame
      Audio/                       VoiceRecording, VoiceState, permission, limits
      Questions/                   CameraVoiceQuestion, AssistantReply, AskReply, validation
      Backend/                     HealthStatus, BackendURLValidation
    Views/
      Home/                        OpeningScreen
      Camera/                      CameraView, CameraPreview, CameraStreamingView
      Voice/                       VoiceRecordingView
      Questions/                   SnapshotQuestionView
      Settings/                    ServerSettingsView
      Components/                  AccessibleActionStyle, HealthProgressStyle
    ViewModels/
      CameraManager.swift
      CameraStreamingModel.swift
      VoiceRecordingModel.swift
      SnapshotQuestionModel.swift
      BackendConfiguration.swift
      ServerSettingsViewModel.swift
      AssistantQuestionModel.swift
    Services/
      Camera/                      permission, session, JPEG/frame pipeline
      Audio/                       permission, capture, file decoding/cleanup, native answer speech
      Networking/                  HTTP/assistant clients, frame-streaming transport boundary
      Configuration/               BackendURLStore/UserDefaults persistence
  WorldOutLoudTests/
    Camera/                        camera/session/frame + streaming foundation tests
    Audio/                         original recording tests
    Backend/                       configuration + settings-editor tests
    Questions/                     original question/client tests
  WorldOutLoudUITests/
    OpeningScreenUITests.swift      cross-screen navigation/accessibility suite
  WorldOutLoud.xcodeproj/
  XCODE_TESTING_GUIDE.md
```

**Models** hold immutable metadata/contracts, shared state enums, error types and
URL/snapshot validation. Audio decoding uses file I/O and AVFoundation, so its
implementation lives in Services/Audio; the `AudioRecordingLimits` extension keeps
its existing API. There are no unused Resources/Utilities directories: Info.plist
is generated from the existing target settings and no custom assets are supplied.

**Views** render state, keep focus/navigation-only state and invoke user actions.
`CameraPreview` is the UIKit-specific preview-layer bridge; it does not own capture.
Camera status copy moved to its view model. Server Settings delegates editor
validation/messages and Save/Test/Clear actions to its screen model. The identical
high-contrast button style is shared without changing its layout or semantics.

**ViewModels** are main-actor observable state/action coordinators. Stable names
`CameraManager`, `VoiceRecordingModel` and `SnapshotQuestionModel` are preserved;
they serve as the camera/voice/question view models, not data entities or MVC
controllers. `BackendConfiguration` remains the single shared observable source
of saved-origin/revision/health state; it coordinates injectable persistence and
health clients. `ServerSettingsViewModel` holds only screen-local input/error state
and uses that same shared configuration. There is no second URL or health owner.

**Services** own side effects: capture/session queues, the recording actor and
its temporary files, OS permission requests, URLSession/HTTP decoding and persisted
URL storage. `CameraSessionController` retains its existing AVFoundation service
name; it is not a UIKit MVC controller. `ConfiguredAskService` still cancels a child
request on configuration revision changes and rejects late results. Its multipart,
error, freshness, TLS, timeout and cancellation behavior is unchanged.

**App** contains startup and dependency wiring. `AppDependencies.makeConfiguration`
creates the shared configuration or the existing Debug Simulator mock. Constructor
injection remains at the existing camera, recording, question, transport and store
boundaries; no dependency container/framework was added. TestSupport files are
compiled in the app target behind their original Debug Simulator guards, never as
production mock evidence. Unit tests stay in the unit target; UI tests stay in the
UI target. Original test files/assertions are byte-for-byte preserved after moves.

Data flows from explicit user action → view model → injected service → observable
state → SwiftUI. Camera lifecycle/generation guards and background queues remain
in place. Only Ask selects a camera frame for an upload; only Enable Microphone
requests permission and only Record starts local audio. Stop validates a borrowed
temporary-file result; cancellation/inactivity/navigation removes it. Views make
no HTTP requests or audio capture calls. No feature, endpoint, media upload or
privacy-policy change is part of this refactor. Existing dated results below use
the original flat filenames; use the current tree above to locate their types.

Leaving the screen or making the scene inactive queues session stop. Returning
checks authorization again and restarts when allowed. Interruption end attempts
resume only while requested; runtime failure requires explicit retry. Capture
configuration and blocking `startRunning`/`stopRunning` calls stay off the main
thread. The preview layer and SwiftUI state are updated on the main actor.

Accessibility uses semantic Dynamic Type styles, primary text colors, heading
traits, labeled controls, large buttons and scrollable status content. Back is
available on every camera state. The preview has an accessible label but does
not pretend to interpret camera content. VoiceOver/device operation still needs
manual verification with a consenting tester.

Apple references: [capture session setup](https://developer.apple.com/documentation/avfoundation/setting-up-a-capture-session)
and [camera authorization](https://developer.apple.com/documentation/avfoundation/requesting-authorization-to-capture-and-save-media).

## In-memory frame pipeline

The existing session adds one [video data output](https://developer.apple.com/documentation/avfoundation/avcapturevideodataoutput).
Its delegate runs on `org.worldoutloud.camera.frames`, a dedicated serial background
queue, separate from both the session queue and main actor. BGRA sample buffers
are processed synchronously inside an autorelease pool. `alwaysDiscardsLateVideoFrames`
is enabled; there is no additional sample-buffer queue, asynchronous encoding task
per frame, or retained pixel buffer. The preview continues at its normal rate.

Before conversion, a lock-protected throttle uses monotonic system uptime to
select the first eligible sample and then at most one attempt per second. Frames
between those points never enter the encoder. Slow capture or encoding may produce
less than 1 fps; this is a sampling limit, not a real-time delivery guarantee.
A reusable [CIContext](https://developer.apple.com/documentation/coreimage/cicontext)
converts selected pixels to sRGB JPEG at quality 0.8.
Encoding errors/empty output clear the latest slot and can retry after the next
interval without failing the preview. No error logs include image bytes.

`CameraManager.latestFrame` exposes an optional immutable `CameraFrame` snapshot:

| Field | Meaning |
| --- | --- |
| `jpegData: Data` | Encoded JPEG bytes, held in memory only |
| `receivedAt: Date` | Wall-clock receipt time at the delegate, not exposure time |
| `presentationTimeSeconds: Double` | Original sample presentation time in the media clock, **not Unix time** |
| `width`, `height: Int` | Actual encoded pixel dimensions |

Invalid/non-numeric media timestamps, non-finite throttle clocks and missing
image buffers are skipped. Each successful JPEG replaces the previous one.
There is no frame history or frame publication to the main queue. Callers must
not retain snapshots indefinitely; there are no consumers or transport adapters
yet. These are local mobile types, not a new backend/API contract.

Stop/background/exit immediately invalidate the slot and any in-flight conversion.
The session queue detaches the delegate and drains its background callback queue
before a restart, so callbacks from a previous visit cannot become new snapshots.
Interruptions suspend processing and clear the slot; resume only processes fresh
callbacks while active. Runtime failures clear it and require retry. Generation
guards prevent an old conversion from publishing after stop, restart or interruption.

The data connection requests a fixed 90-degree rotation where supported, producing
portrait-oriented pixels independently of the rotating preview. Dimensions describe
the delivered pixels; no EXIF orientation or device-orientation metadata is added.
Device-specific orientation and camera performance remain unverified. Future
transport must agree orientation, payload limits, retention and authorization
before sending any frames. This milestone adds no disk or network paths.

## Build and test

A fresh checkout needs no signing setup for the Simulator, tests or an unsigned
Release build. For a physical iPhone, create the ignored
`mobile/Configuration/Signing.local.xcconfig` once with the single line
`DEVELOPMENT_TEAM = <your Apple team ID>`; the tracked `Signing.xcconfig`
includes it. Never add a team ID to `project.pbxproj`. Backend pairing and the
native Live Assistant are described in `docs/IOS_PHONE_PAIRING.md`.

From the repository root:

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj \
  -scheme WorldOutLoud -configuration Debug \
  -destination 'platform=iOS Simulator,name=iPhone 17' \
  -derivedDataPath /tmp/worldoutloud-ios-build \
  -disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build

xcodebuild -project mobile/WorldOutLoud.xcodeproj \
  -scheme WorldOutLoud -configuration Debug \
  -destination 'platform=iOS Simulator,name=iPhone 17' \
  -derivedDataPath /tmp/worldoutloud-ios-build \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test

# Compile the physical-device code path without signing/installing:
xcodebuild -project mobile/WorldOutLoud.xcodeproj \
  -scheme WorldOutLoud -configuration Debug -destination 'generic/platform=iOS' \
  -derivedDataPath /tmp/worldoutloud-ios-device-build \
  -disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build

git diff --check
```

The unit tests use fake authorization/session services and do not prove live
camera operation. UI tests run the real app on Simulator, including default and
largest accessibility text, Back/re-entry/background/foreground, and Apple's
accessibility audit. Denied/restricted/unavailable/failed/interrupted screens use
`--camera-test-state <state>`, accepted **only in Debug Simulator builds**. This
presentation seam never enables a fake running preview or changes real permission.

Build logs, screenshots, DerivedData and result bundles stay in `/tmp`, outside
the repository. `mobile/.gitignore` excludes local Xcode user state and common
build/test outputs. The original `.gitkeep` is preserved.

## Physical iPhone verification still required

No physical iPhone was connected during this change. An unsigned device SDK
build checks compilation, not permission-sheet behavior, live frames, rotation,
hardware interruption/recovery or physical VoiceOver operation. To verify:

1. Connect your iPhone, select your signing team locally in Xcode, select the
   device and Run. No signing or device security settings were changed here.
2. Confirm the opening screen remains usable, then tap Start Camera. Allow the
   system camera prompt and verify moving rear-camera imagery, portrait/landscape
   rotation, Back, re-entry, background/foreground and the camera-use indicator.
3. Deny permission on a fresh install or change this app's permission in Settings;
   confirm the denied screen and Open Settings, then enable access and return.
   Check restricted/unavailable/interruption behavior where reproducible.
4. Check VoiceOver focus/labels, large text and reachability. Use only consenting
   test subjects; do not capture or retain private media for this check.
5. With synthetic/non-private content, inspect `CameraManager.latestFrame` metadata
   in the debugger: roughly one update per second, nonempty JPEG and matching
   dimensions. Do not export the image. Confirm nil after stop/background, a fresh
   timestamp after re-entry, continued smooth preview, and acceptable device heat
   and memory use. Simulator cannot verify real camera delivery or performance.

## Frame pipeline verification on November 11, 2026

- Debug and Release builds passed for both iPhone 17 Simulator (iOS 27.2) and
  generic physical iPhone. Device builds were unsigned; no device deployment or
  signing settings were changed. Debug Simulator compilation was part of `test`.
- **19 unit tests + 4 UI tests passed, 0 failures**. This includes 10 new frame
  tests, 9 existing camera-manager tests and all existing accessibility audits.
  Final unit tests took 0.70 seconds; UI tests took 87.66 seconds.
- Frame tests generate synthetic BGRA sample buffers in memory, encode and decode
  an actual JPEG, verify exact dimensions/timestamps, and count skipped conversion
  attempts at the one-second boundary. They cover invalid timestamps, clock
  independence, nil/empty encoding failures, latest-frame replacement, inactive
  state, stop/restart, interruption and blocked background-encoding races.
- No camera frames or synthetic JPEGs were written to disk or sent over a network.
  Existing UI-test attachments show only Simulator UI, not camera imagery.
- These tests validate the frame processor and Simulator UI, not real camera
  delivery, 1 fps timing, portrait rotation, preview smoothness, heat or memory
  behavior on hardware. Complete the physical iPhone checklist above for those.
- Project plist validation, `git diff --check` and whitespace checks covering all
  14 mobile files (including untracked sources) passed. No tracked files outside
  `mobile/` changed, and nothing was staged, committed or pushed.
- Logs/results are under `/tmp/worldoutloud-frames.kkg7Cy/`: `test-final.log`,
  `FrameTests-final.xcresult`, `device-build-final.log`, `device-release.log` and
  `simulator-release.log`. Build/test commands use the flags above, with a fixed
  Simulator UDID and separate derived-data paths; Release uses `-configuration Release`.
  Informational AppIntents metadata warnings and debugger-version diagnostics
  remain; final builds/tests have no compiler errors or test failures.

This step changed `CameraManager.swift`, added `CameraFramePipeline.swift` and
`CameraFramePipelineTests.swift`, extended the existing manager-test fake,
registered both new files in `project.pbxproj`, and updated this README. All other
mobile source and UI-test files were preserved from the prior milestone.

## Previous preview verification on November 11, 2026

- iPhone 17 Simulator, iOS 27.2, UDID
  `B165AC91-BE3B-4F81-87AB-426825EEE186`: build succeeded; **9 unit tests and
  4 UI tests passed, 0 failures**, including all accessibility audits. The final
  unit suite took 0.47 seconds; UI tests took 87.11 seconds.
- The unsigned generic iOS Debug build also succeeded, verifying compilation of
  the physical-device path. The built Info.plist contains the camera usage text.
- Screenshots were inspected for the opening screen, Simulator limitation,
  denied/restricted screens and largest accessibility text. The camera screen's
  long explanation scrolls at large text sizes; Back remains reachable.
- Build/test output includes the informational AppIntents metadata-extraction
  warning (no AppIntents dependency) and debugger-version diagnostics. No compiler
  errors or test failures occurred in the final run.
- `git diff --check`, additional checks covering all untracked mobile files, and
  project plist validation passed. Build/cache/result ignore rules were checked.
- Final logs/results are under `/tmp/worldoutloud-camera.RyPUYM/`:
  `test-final.log`, `CameraTests-final.xcresult`, `device-build-final.log`,
  and exported `attachments-final/` screenshots. The app was launched normally
  on Simulator after tests. No commit or push was performed.

These checks supersede the earlier opening-screen-only milestone. Real permission
prompts, live images, rotation and hardware interruptions remain unverified until
the physical-device checklist above is completed.

## Snapshot questions (Step 16)

`AskAPIClient.swift` implements POST `/ask` with raw JPEG file part `image` and
UTF-8 text part `question`. `AskReply` decodes `answer` and `model`, ignoring unknown
fields. The injectable `HTTPTransport` has an ephemeral URLSession implementation;
its default configuration disables cookies/cache and redirects. Only HTTPS URLs
without embedded credentials are accepted. The shared configuration now resolves
the saved server origin at Ask time; a fresh install requires Server Settings.

The Camera toolbar opens `SnapshotQuestionView`. Only tapping Ask selects the
latest frame and submits a request; opening the screen or editing never uploads.
The camera remains behind the sheet. Loading disables duplicate requests; Cancel,
dismissal, inactivity and editing invalidate pending answers. Errors clear old
answers; retries require another tap. Responses are labeled as answers about the
submitted snapshot, not current surroundings. Client cancellation cannot guarantee
that a future real backend has stopped its model work.

Validation runs in the asynchronous client: nonblank question, at most 2,000
Unicode scalars before trimming, at most 10 MiB JPEG and 20 million pixels,
positive dimensions matching JPEG properties, and receipt age between 0 and 5
seconds. Five seconds is a local policy, not a backend guarantee of capture time.
Freshness is rechecked immediately before transport. No timestamp/ID fields are
invented for the backend. String/list `detail` error responses, malformed responses,
timeouts, offline failures and cancellation are handled without logging media.

`SnapshotQuestionTests.swift` tests serialization, validation, errors, explicit
submission and cancellation. URLSession tests intercept every request with
URLProtocol; other tests inject transports directly. Debug Simulator-only
`--snapshot-test success|error|timeout|loading` uses a labeled synthetic frame and
mock transport, never real camera evidence or network access. This seam is absent
from device and Release builds. Physical camera and live integration remain
unverified; no live backend was contacted. Step 16 verification results follow.

### Resumed Step 16 verification

Final source builds passed in Debug and Release for iPhone 17 Simulator and
unsigned generic iOS (`sim-debug-final.log`, `sim-release-final.log`,
`device-debug-final.log`, `device-release-final.log`). All **35 unit tests passed**
in `Final2.xcresult`. The combined run's UI runner was killed before connecting;
the isolated retry `FinalUI.xcresult` completed **8 UI tests: 5 passed, 3 failed**.
Snapshot success/error screens still fail contrast audits and the largest-text
snapshot screen fails the Dynamic Type audit. Missing-camera error presentation
now passes. The error/cancel test stops at its contrast failure, so its later
cancel-button assertions have not completed. Step 16 is not fully verified.
No accessibility checks were disabled or filtered. These remaining UI issues
must be resolved before calling the milestone complete.

Artifacts are under `/tmp/worldoutloud-snapshot.rthgxs/`; `final2.log` records unit
results and the runner failure, `final-ui.log` records the completed UI retry.
An intermediate layout-edit syntax error was corrected before final builds.
Project plist validation and whitespace checks including untracked sources passed.
Only mobile files were edited; uncommitted work was preserved. No live backend
requests, commits, staging or pushes occurred. Hardware/live-server behavior is
unverified. Build logs retain the informational AppIntents metadata warning.

### Snapshot accessibility follow-up

Inspection of `FinalUI.xcresult`'s Complete Issue Description and cropped element
screenshots identified the **Done** toolbar control as the element flagged in
both contrast audits and the largest Dynamic Type audit. The answer/error body
text was not the flagged element. Done now occupies a fixed top safe-area row
with a plain button, explicit semantic body font, primary text on a solid system
background, and a minimum 44-point target. Its label, `question.close` identifier
and dismissal/cancellation behavior are preserved. The existing scrollable content
and accessibility tests were retained. No API client changes were made.

Final follow-up verification: **35 unit tests and all 8 UI/accessibility tests
passed, zero failures** in one full run (`Tests.xcresult`, `test.log`). The tests
were unchanged: no audits, issue types or assertions were skipped or filtered.
The snapshot error/loading/cancel test completed both scenarios, including Ask
being disabled during loading, Cancel being reachable, Ask becoming enabled after
Cancel, and no answer appearing afterward. Snapshot success contrast and largest
Dynamic Type audits also passed. Unit tests took 1.11 seconds and UI tests 158.96
seconds. This supersedes the three remaining audit failures recorded above.

Debug and Release builds passed for both iPhone 17 Simulator and unsigned generic
iOS. All follow-up artifacts are in `/tmp/worldoutloud-ax.tTN3U5/`, with
`sim-debug.log`, `sim-release.log`, `device-debug.log`, and `device-release.log`.
Project plist validation and whitespace checks, including untracked mobile files,
passed. Only `CameraView.swift` and this README changed in the follow-up. The API
client SHA-256 remained
`729571882aa24fc8ba3bd3f00812b35aa5bb6b92919fbbcf358b447c8b6d9eb5`.
No live backend requests occurred. No tests or teammate code were changed, and
nothing was staged, committed or pushed. Physical iPhone behavior and live-server
integration remain unverified. Informational AppIntents/debugger/Simulator runtime
warnings remain in logs; they did not prevent the passing run or builds.

## Backend Connection Configuration (previous milestone)

This section supersedes earlier milestone statements that the app cannot be
configured. A fresh install is unconfigured. Saving a URL persists only that
validated URL in UserDefaults (`backendBaseURL`); no credentials or tokens are
stored. Restarting reloads it without making any network request. Connection
results are intentionally in-memory and reset to untested after restart or any
save/clear. Older milestone results above are historical.

### Architecture and operation

- `BackendConfiguration.swift`: shared main-actor observable configuration, URL
  validation, injectable persistence store, health state/cancellation, `HealthClient`,
  and `ConfiguredAskService` adapter around the existing `AskAPIClient`.
- `ServerSettingsView.swift`: scrollable settings with URL input, Save, Test,
  Clear, Cancel, status/error text and a fixed accessible Back control.
- `WorldOutLoudApp.swift`: one shared configuration object injected into opening,
  camera and question screens. Debug Simulator tests can inject memory storage
  and a mock transport with `--server-test success|error|loading`.
- `OpeningScreen.swift`: Server Settings navigation. Snapshot questions also offer
  a settings link when no backend is configured.
- Existing `AskAPIClient.swift`, serialization and error contracts are reused.
  The adapter resolves the current validated URL at Ask time and cancels its
  child request if configuration changes. Revision guards suppress late results
  for old servers, including change-away-and-back. The question screen clears
  old answers on configuration changes. There is no retry or polling loop.

Open **Server Settings**, enter the team's HTTPS origin, then **Save Configuration**.
Saving and editing never make requests. **Test Connection** explicitly sends
`GET /health`, with Accept `application/json`, no body, no media or authentication,
and a 10-second request timeout. HTTP 200 JSON `{"status":"ok"}` displays
**Server Reachable**, which checks HTTP liveness only, not Whisper, Ollama, GPU,
retrieval or inference readiness. Missing/non-string status, malformed JSON,
unexpected status, HTTP errors, timeout, DNS/offline/TLS failures and cancellation
produce fixed, actionable messages. Only one health check can run at a time.
Changing/clearing configuration, leaving settings or making the app inactive
cancels the check and prevents stale results from replacing current state.

Test Connection is disabled until a valid configuration is saved, while checking,
and when the editor differs from the saved URL. Save replaces the origin and
invalidates old results. Clear removes it from storage. Keyboard dismissal,
VoiceOver labels, semantic fonts, primary text colors, scrolling, and minimum
44-point controls support accessible operation without bypassing audits.

### URL formats and HTTPS

Enter an HTTPS **origin only**: hostname and optional port, with at most a single
trailing slash. Scheme/host case and default port 443 are normalized. Supported
hosts are ASCII DNS names (international names may use punycode), localhost,
IPv4 addresses and bracketed IPv6 literals. Subpaths such as `/api`, queries,
fragments, embedded credentials, percent-encoded components, empty/invalid ports,
unsupported schemes and malformed hosts are rejected. No actual server address,
private IP, token or production endpoint is hardcoded.

ATS remains enabled; no arbitrary HTTP exception is added. See [Apple’s ATS guidance](https://developer.apple.com/documentation/BundleResources/Information-Property-List/NSAppTransportSecurity). For Ahmad's FastAPI,
arrange a reachable **HTTPS origin with a trusted certificate** that forwards the
existing root `/health` and `/ask` routes unchanged. The backend code still uses
HTTP locally; configuring a trusted HTTPS reverse proxy/tunnel is separate team
work, not performed by this app. Confirm authorization and consent before real
media testing. Saving configuration alone does not test credentials or identity;
the current backend has no agreed application-authentication contract.

`localhost` and `127.0.0.1` refer to the environment running the client: Simulator
can generally reach services on the Mac loopback, while a physical iPhone's
loopback is the phone itself. A physical device needs a reachable server hostname,
network route and trusted TLS certificate. iOS may request Local Network access
on an explicit connection attempt; the app declares its purpose without Bonjour
services, discovery or scanning. If denied, review this app’s Local Network
permission in iPhone Settings before retrying. A Mac-only listener is not automatically
reachable from a phone. No firewall/listener/security settings were changed here.

If a future team-approved HTTP-only development test is unavoidable, use a
separate Debug-only configuration with a narrowly scoped domain ATS exception
and matching explicit URL-policy allowance; exclude both from Release. Do not
add `NSAllowsArbitraryLoads`, bypass certificate validation or silently downgrade
HTTPS. No HTTP development exception is implemented in this milestone.

### Privacy and troubleshooting

No network request happens at startup, on navigation, while typing, or on Save.
Health checks contain no question, JPEG, audio or personal media. Camera frames
remain in memory; only **Ask** selects one frame for upload to the saved origin.
Image/question limits, Unicode handling, freshness validation, multipart bytes,
response decoding and error handling remain in the existing client. There is no
microphone, TTS, live video transport, background polling, automatic upload,
media persistence or image/audio logging. The default ephemeral URLSession
transport rejects redirects, disables cookies/cache and preserves TLS validation.

For invalid input, enter only the HTTPS origin and save it. For connection errors,
check hostname, network reachability, certificate trust and the backend listener.
For timeout/HTTP errors, check server readiness and retry deliberately. For a
malformed/unexpected response, verify that `/health` reaches FastAPI rather than
a proxy login page. A healthy result cannot guarantee `/ask` will succeed. Client
cancellation does not prove remote AI work has stopped.

Automated verification uses injected transports and URLProtocol interception only;
no live backend or real media is contacted. Physical-device network, camera,
VoiceOver and TLS/deployment behavior cannot be established by Simulator tests.
Final verification counts and build results are recorded below after completion.

### Verification commands

Final full test run (all networking mocked):

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-server.GR3QeH/DerivedData \
  -resultBundlePath /tmp/worldoutloud-server.GR3QeH/FinalTests.xcresult \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test
```

The complete suite retains all 35 original unit tests and 8 original UI tests.
The new configuration test class adds 13 unit tests; settings adds 3 UI tests.
URL validation includes normalization, credentials/paths/queries/fragments,
invalid host/port cases and a documentation-only IPv6 literal. Persistence uses
isolated UserDefaults suites. Health covers HTTP/JSON/status errors, timeout,
offline/DNS/TLS failures, cancellation, duplicate checks and no startup requests.
Configuration-to-Ask tests use a real synthetic in-memory JPEG and verify the
request URL, UTF-8/raw JPEG multipart compatibility, no unconfigured upload and
cancellation on server replacement. Existing URLProtocol tests and a new health
URLProtocol case intercept all URLSession traffic. UI test stores are in-memory.

The first UI passes exposed environment propagation at the navigation boundary,
a single-line URL editor that could clip at large text sizes, and near-threshold
loading visuals. Configuration is now injected at the NavigationStack root; the
editor wraps/scrolls within a three-line viewport without capping font size; action
buttons have opaque high-contrast styling; and a custom indeterminate ProgressView
style uses an opaque icon/label instead of fading spinner spokes. Audit types,
thresholds and existing assertions were not disabled or filtered. The new URL
editor tests query its identifier independently of its native editable-view type.
Earlier failed/interrupted result bundles remain in `/tmp` for traceability.

### Final configuration milestone results

- **48 unit tests and 11 UI/accessibility tests passed, zero failures**, together
  in `FinalTests.xcresult` / `final-tests.log`. Units took 1.42 seconds; UI took
  218.92 seconds. The final run included every original test and all new settings
  cases, including full loading/cancel assertions and largest Dynamic Type.
- Debug/Release builds passed for iPhone 17 Simulator (iOS 27.2) and unsigned
  generic iPhone. All logs/artifacts are under `/tmp/worldoutloud-server.GR3QeH/`.
  Simulator logs: `sim-debug.log`, `sim-release.log`; device logs:
  `device-debug.log`, `device-release.log`. Builds used this exact command shape,
  with the four combinations shown below:

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration CONFIGURATION -destination DESTINATION \
  -derivedDataPath /tmp/worldoutloud-server.GR3QeH/BUILD_NAME \
  -disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build
```

| BUILD_NAME | CONFIGURATION | DESTINATION |
| --- | --- | --- |
| sim-debug | Debug | platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186 |
| sim-release | Release | platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186 |
| device-debug | Debug | generic/platform=iOS |
| device-release | Release | generic/platform=iOS |

- Built Info.plists contain updated camera/local-network purpose messages and no
  ATS exceptions. Device and Release executables exclude the Simulator-only test
  launch flags. The existing `AskAPIClient.swift` is unchanged from the committed
  milestone. No dependencies, backend/shared contracts or OCR files changed.
- Project plist and shared-scheme XML validation passed, with both test targets
  enabled. `git diff --check` and additional whitespace checks covering all 22
  mobile files, including new untracked sources, passed.
- Errors contain fixed health diagnostics rather than internal TLS/DNS exception
  text. Health requests have no body/media/authentication; tests assert this.
  No live backend was contacted or real media uploaded. Test stores/transports
  are isolated, while the production configuration store persists only a validated
  HTTPS origin. No startup requests, silent retries, streaming or polling were added.
- Informational AppIntents metadata warnings and Simulator/debugger diagnostics
  remain in logs; final compilation and tests passed. Earlier failed UI bundles
  document fixes and an automation event timeout; the final full run is passing.
- No implementation blockers remain for this mock-verified milestone. Physical
  iPhone permission prompts, VoiceOver operation, local-network routing/TLS and
  live backend integration remain unverified. Inactivity cancels requests, so
  after any system permission prompt, retry explicitly on returning to the app.
  Agree the actual trusted HTTPS deployment and authentication policy with Ahmad
  before testing real user media; these server-side arrangements were not changed.

Changed files: new `WorldOutLoud/BackendConfiguration.swift`,
`WorldOutLoud/ServerSettingsView.swift`, `WorldOutLoudTests/BackendConfigurationTests.swift`;
updated `WorldOutLoudApp.swift`, `OpeningScreen.swift`, `CameraView.swift`,
`SnapshotQuestionModel.swift`, `SnapshotQuestionView.swift`,
`WorldOutLoudUITests/OpeningScreenUITests.swift`, `project.pbxproj`, and this README.
Work remains unstaged/uncommitted on `feature/karim-ios-ocr-dashboard`; no push or
merge was performed for this milestone.

## Real FastAPI backend integration — November 12, 2026

The mobile workflow is implemented and locally verified against mocked transport.
**Live HTTPS `/health` and `/ask` remain unverified:** no approved reachable HTTPS
origin was supplied or identified. No real camera image was uploaded. This is
client readiness, not evidence of successful deployed integration or AI accuracy.
Backend and OCR code remain unchanged.

### Setup Ahmad must provide

1. Prepare the existing FastAPI environment using the root README. For `/ask`,
   Ollama must be running with the separately provisioned `qwen3-vl:4b-instruct`.
   Whisper is not used by this typed-question route. Do not download models for
   mobile unit tests or health checks.
2. Start the existing app, for example from the backend repository on Windows:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
   ```

3. Provide a team-approved HTTPS reverse proxy or tunnel reachable from the test
   phone. If the proxy runs on that laptop, forward to its loopback port 8000.
   The public origin must expose root `/health` and `/ask` unchanged, support POST
   multipart uploads over 10 MiB including form overhead, and allow sufficient
   inference time (backend Ollama timeout defaults to 180 seconds; app timeout is
   300 seconds). An `/api` prefix or redirect to login is incompatible.
4. Supply the exact HTTPS origin and port, trusted certificate chain matching its
   hostname, network/VPN/firewall requirements and confirmation that phone testing
   is authorized. Certificates must be trusted on the iPhone, not only the laptop.
   Agree access controls, permitted testers, proxy upload/log retention and privacy
   before any media test. The app has no authentication-header contract; if one is
   required, coordinate it before testing. Never put credentials in the URL.
5. Confirm Ollama/model readiness separately. A 200 health response does not test
   inference, GPU readiness, model quality, or a phone's camera.

The app does not install certificates, change firewalls, create a tunnel or
change the backend listener. It does not bypass TLS validation or add ATS
exceptions. Do not expose the unauthenticated backend without team-approved
access arrangements.

### Connect and verify without sending an image

Open **Server Settings**, enter the provided HTTPS origin (no path or credentials),
then **Save Configuration** and **Test Connection**. Saving alone makes no request.
The explicit check sends `GET /health`, `Accept: application/json`, no body, and
expects HTTP 200 with `{"status":"ok"}`. Its request timeout is 10 seconds.
**Server Reachable** records that explicit liveness result only; there is no polling
or ongoing connectivity monitor. Save/clear/restart resets the result. Editing an
unsaved origin disables Test until it matches a saved valid origin.

For a separate media-free check from a machine on the intended network:

```bash
# Replace this placeholder with the approved origin; never use -k.
curl --fail --show-error --max-time 10 --header 'Accept: application/json' \
  'https://your-server.example/health'
```

This command was documented, not run against a real deployment. A laptop result
does not establish phone reachability. Simulator can generally use the Mac's
loopback; on a physical iPhone `localhost`, `127.0.0.1` and `::1` mean that iPhone.
Use a reachable HTTPS hostname on hardware. Check Local Network permission for
LAN connections, VPN routing, and Wi-Fi isolation. Neither Simulator nor iPhone
can use the backend's plain HTTP URL with this app's HTTPS policy.

### Explicit snapshot → question → answer

On a consenting physical-device test, open Camera, then Ask a question. Type a
question and press **Ask** only when you explicitly approve sending that current
view to the saved server. Navigation, typing, Save and health tests never upload
media. Ask selects the latest in-memory JPEG from the existing pipeline and checks
receipt age 0–5 seconds, positive matching JPEG dimensions, at most 20 million
pixels and 10 MiB. Questions must be nonblank and at most 2,000 Unicode scalars
before trimming. The local receipt time is not a verified exposure timestamp.

The request is `POST /ask`, `Accept: application/json`, and
`Content-Type: multipart/form-data; boundary=WorldOutLoud-<UUID>`. It contains exactly:

- `image`: `filename="snapshot.jpg"`, `Content-Type: image/jpeg`, raw JPEG bytes.
- `question`: `Content-Type: text/plain; charset=utf-8`, trimmed UTF-8 text.

Parts use CRLF delimiters and a final closing boundary. No JSON/base64, audio,
location, timestamps or session fields are sent. HTTP 200 must contain nonblank
`answer` and `model` strings; unknown fields are ignored. The existing question
screen displays both and identifies the result as describing the submitted snapshot.

Only one Ask can run at a time. Cancel, editing, dismissal and app inactivity
invalidate its result. Save/clear cancels the configured child request; revision
and cancellation checks reject late results even if a transport ignores cancellation
or the URL changes away and back. No automatic retries occur. On failure, check the
message and press Ask again to submit a fresh frame. Client cancellation cannot
undo an upload or prove that remote inference stopped. Request bodies remain in
memory; the app logs no image, question, raw transport error or backend error body.
The existing ephemeral transport disables cache/cookies and rejects redirects.

### Troubleshooting

| Symptom | Action |
| --- | --- |
| Server not configured | Save the approved HTTPS origin in Server Settings. |
| Name could not be found | Check the hostname, DNS and any required VPN. |
| HTTPS verification failed | Ahmad must check chain trust, hostname and certificate dates; keep ATS enabled. |
| Could not connect / disconnect | Check phone network, Local Network permission, proxy/listener and firewall routing. |
| Health timeout | Check the reachable origin/proxy; retry the explicit test. |
| Health HTTP error or malformed response | Confirm `/health` reaches FastAPI rather than a login page, prefix or redirect. |
| HTTP 400 / 415 | Return to Camera and take a fresh JPEG snapshot. |
| HTTP 404 | Verify root `/ask` is exposed at the configured origin. |
| HTTP 413 | The JPEG exceeds server limits or the proxy rejects the multipart body; check both. |
| HTTP 422 | Check the typed question and recapture a valid frame. |
| HTTP 500 / 502 / 503 | Ask Ahmad to check backend/Ollama/model readiness; retry deliberately. |
| HTTP 504 / request timeout | Check server load and proxy/inference timeouts, then retry explicitly. |
| Frame unavailable or stale | Return to the active camera; Simulator cannot supply live frames. |

HTTP errors use fixed actionable status-specific text for string/list `detail`
responses and non-JSON proxy errors alike. Raw server text may contain private
paths or echoed input and is never displayed. DNS and TLS failures have separate
fixed diagnostics. Health checks also check cancellation before transport.

### Verification and remaining acceptance work

Final results and artifact paths are recorded below. Automated tests intercept or
inject all networking, generate synthetic JPEGs in memory and use no real media.
They do not establish physical camera operation, certificate trust/routing on a
phone, answer accuracy, latency or a successful live backend integration.

Remaining manual acceptance requires Ahmad's approved origin and deployment/access
information, a physical iPhone, then a successful health check and a user-approved
Ask with non-private camera content. Verify VoiceOver, large text, camera lifecycle,
network interruption, cancel/retry and changing the origin during inference on that
device. No microphone, TTS, streaming, dashboard or backend changes are included.

### Final integration-readiness verification

- **51 unit tests + 11 UI/accessibility tests passed, zero failures**, together in
  `/tmp/worldoutloud-integration/Final.xcresult` and `final.log`. Units took 1.461
  seconds; UI tests took 222.786 seconds. All 48 prior unit tests and 11 prior UI
  tests remain enabled. Three new unit methods extend network/status and stale
  response coverage; existing methods also gained additional cases.
- All requested HTTP statuses (400, 404, 413, 415, 422, 500, 502, 503, 504) are
  exercised for health and Ask. Ask checks string/list `detail` and non-JSON
  bodies without exposing private text. Tests also cover exact independent
  multipart bytes, raw JPEG, UTF-8 text, success decoding, disconnect/DNS/TLS/
  timeout/cancellation, pre-cancelled health with zero requests, explicit Ask,
  duplicate suppression, retry and late old-server replies after change-away/back.
- Debug and Release **Simulator builds passed**, as did Debug and Release
  **unsigned generic iPhone builds**. Final logs are `sim-debug-final.log`,
  `sim-release-final.log`, `device-debug-final.log`, `device-release-final.log`
  under `/tmp/worldoutloud-integration/`. No signing/install settings changed.
- Built Info.plists enforce default ATS, declare camera/local-network purposes
  and have no microphone permission. Release/device binaries exclude the Debug
  Simulator launch seams. Shared-scheme XML, both enabled test targets, project
  plist and `git diff --check` passed. Only seven mobile files changed.
- The initial full run passed 51 units and 10/11 UI tests; the newly added network
  explanation was partly clipped at the bottom of the largest-text screen and
  flagged by the contrast audit. Moving it into the existing networking/privacy
  guidance passed the focused audit and the final full run. No audit types,
  thresholds or assertions were disabled. Initial results remain in `Full.xcresult`;
  the focused fix is in `AXFix.xcresult`. AppIntents/debugger informational
  diagnostics remain in logs; final builds and tests succeeded.
- **Live GET /health: not tested. Live POST /ask: not tested.** No approved
  reachable HTTPS origin was available and no real image was uploaded. Physical
  iPhone networking/TLS/camera/VoiceOver and model accuracy remain manual checks.
- Changes remain unstaged on `feature/karim-ios-ocr-dashboard`; no commit, push
  or merge was performed. Backend, OCR and teammates' files were read-only.

Reproduce the full run from the repository root (choose a new result bundle path
if one already exists):

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-integration/DerivedData \
  -resultBundlePath /tmp/worldoutloud-integration/Final.xcresult \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test
```

Build with the same project/scheme, `-configuration Debug|Release`, destination
`generic/platform=iOS Simulator` or `generic/platform=iOS`, a separate derived-data
path per variant, `-disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build`.

## Native microphone recording — November 12, 2026

**Voice Question** on the opening screen opens a reusable local recorder. It does
not contact a backend, upload audio, transcribe, play audio, run TTS or stream.
Camera/snapshot Ask and backend configuration are preserved. Previous milestone
statements about microphone permission being absent describe those older builds.

### Architecture and permissions

- `AudioRecordingService.swift`: `AudioRecording` async protocol, native actor
  implementation, typed `VoiceRecording`, limits, temporary storage, AAC validation,
  a process-wide recording lease, audio-session restoration and delegate/events.
- `VoiceRecordingModel.swift`: main-actor observable state, injectable
  `MicrophoneAccess` and recorder, generation guards, permission and recording
  operations, progress monitoring and lifecycle cleanup.
- `VoiceRecordingView.swift`: accessible, scrollable recording controls and status,
  duration/countdown, recording indicator, fixed Back control and privacy guidance.
- `VoiceRecordingTestScenario.swift`: Debug Simulator-only mock permission and
  recording controls. No hardware, audio sessions, files or network are used.
- `VoiceRecordingTests.swift` and existing UI-test target: permission/action,
  lifecycle, limits, failures, cleanup, synthetic-file validation and accessibility.

The target declares `NSMicrophoneUsageDescription` in both build configurations.
Permission uses [AVAudioApplication](https://developer.apple.com/documentation/avfaudio/avaudioapplication)
and its [async requestRecordPermission](https://developer.apple.com/documentation/avfaudio/avaudioapplication/requestrecordpermission(completionhandler:))
API supported by the iOS 18 deployment target. The capture authorization status
additionally identifies OS-managed restrictions. Opening the screen reads status
without requesting permission or recording. **Enable Microphone** is the only
permission-request action. A grant transitions to Ready; it never records. Press
**Record** separately to start. Denied access offers Open Settings; restricted
access explains device policy. Returning from Settings refreshes authorization.
Repeated permission requests are ignored while a request is outstanding, including
permission-sheet inactivity. Leaving during that request cannot start recording.

### Controls and lifecycle

States include permission needed/requesting, denied/restricted, ready, preparing,
recording, checking/stopped, interrupted, error and cleanup. **Record** starts one
capture. **Stop** closes and validates the file, retaining one local result while
this screen stays active. **Record Again** replaces that result with a new explicit
capture. **Cancel and Delete** stops/discards it. There is no automatic resume or
retry after an error, interruption, Settings change or return to foreground.
Controls are disabled when invalid, and duplicate starts/stops are ignored.

The main actor owns UI state. Native capture, session changes and bounded file
validation run on the service actor. An immutable delegate forwards completion or
encoding failures; interruption, input-route changes (apart from the app's own
category change), media-service loss/reset and scene inactivity discard capture.
A roughly 200 ms progress monitor uses native time plus system uptime, so the
limit does not rely on wall-clock changes or delegate delivery. A process-wide
lease prevents simultaneous native recordings across service instances.

The audio session uses `.record` / `.measurement` while capturing. Stop, failure
and cancel attempt to deactivate with notification to other audio clients and
restore the previous category, mode and category options. The app does not add
background-audio capability or assume it can determine/reinstate another client's
previous activation state. Audio session/cleanup failures use fixed actionable
messages, with no vendor error text or paths displayed/logged.

### Format, limits and typed result

Capture uses AVAudioRecorder with an M4A container, MPEG-4 AAC, mono 16 kHz and
32 kbit/s. M4A is an accepted input in the existing backend contract; its decoder
resamples audio to mono 16 kHz. This verifies format alignment by inspection and
local synthetic AAC decoding, not an end-to-end backend or speech-accuracy test.
No audio endpoint or multipart upload was added.

The maximum accepted duration is **60 decoded seconds**, and file size is at most
**10 MiB**. [Native timed recording](https://developer.apple.com/documentation/avfaudio/avaudiorecorder/record(forduration:))
uses **59.5 seconds**, leaving room for AAC packet padding. The monotonic monitor
also stops at that deadline. The low fixed bitrate bounds normal capture far below
10 MiB; monitored size at the cap discards capture, and final validation rejects
oversize output. The displayed remaining time uses the 60-second ceiling.

Stop checks existence, regular-file type, extension, nonempty bytes, size, AAC
encoding, mono channels, positive finite duration and the duration ceiling. It
reads the entire bounded audio stream in small PCM buffers to reject unreadable
output rather than trusting its header alone. Corrupt, empty, overlong or oversize
results are discarded. Silence can be a valid recording; speech detection and
transcription are outside this milestone.

`VoiceRecording` contains `fileURL`, `duration`, `sizeBytes` and `mimeType`
(`audio/mp4`). **The service owns the file; the result URL is borrowed.** It is
valid only until replacement, cancel, cleanup, backgrounding or leaving the view.
A future consumer must finish using it within that lifetime or explicitly agree
an ownership change. No consumer currently reads or uploads this result.

### Temporary storage and privacy

Native files live only in a unique subdirectory of the app's temporary directory,
with complete file protection and backup exclusion. They never go to Documents,
Photos, shared containers or cloud storage. Recording contents and sensitive file
paths are never logged, displayed or persisted in preferences. No new networking,
ATS exceptions, dependencies, entitlements or unrelated permissions were added.
Existing camera Ask gating and HTTPS configuration are unchanged.

Stop keeps just the current file for future consumption; Cancel, Record Again,
Back/navigation, scene inactivity and model disposal remove it. Cleanup is awaited
before enabling the next recording. Deletion failure is reported and can be
retried with Cancel and Delete. Deinitialization provides best-effort cleanup.
An OS kill/crash can bypass lifecycle callbacks; the next entry to the voice
feature removes files left by an older process before allowing capture. If that
cleanup fails, recording is refused. iOS may also purge temporary storage; a
borrowed URL is not durable storage. No claim is made that process termination
can execute cleanup immediately.

### Physical iPhone acceptance checklist

No physical iPhone microphone has been tested in this milestone. Automated UI
uses `--voice-test ready|permission|denied|restricted|interrupted|failure`, compiled
only for Debug Simulator, and explicitly labels the mock. Real permission prompts,
microphone input quality, routing and session interactions require hardware.

1. Run the signed app on a consenting tester's iPhone. Open Voice Question;
   confirm no microphone indicator or system permission prompt before action.
2. Press Enable Microphone and allow access. Confirm Ready without recording;
   press Record and verify the system microphone indicator and increasing time.
3. Speak non-private test words, Stop, and inspect only result metadata if needed.
   Check M4A/AAC, mono, positive duration and size. No playback/transcription exists
   yet; do not upload, export or retain the recording to validate this milestone.
4. Record Again, Cancel, Back/re-entry, lock/background/foreground and verify the
   indicator stops, the prior result disappears and new entry is idle. At the
   automatic limit check the final decoded duration stays within 60 seconds.
5. Test a call/audio interruption and headset/Bluetooth route changes. Confirm
   discard with no automatic resume, deliberate retry and audio-session recovery.
6. Deny microphone access, review the Settings guidance and enable it there;
   confirm return does not record. Check restrictions on a managed test device
   where available. No device policy or permission is bypassed by the app.
7. Check VoiceOver labels/focus, high contrast, large text and 44-point controls.
   Confirm existing camera/snapshot questions still work independently. Inspect
   the app's temporary folder locally for deletion without copying private audio.

Future work is the separately authorized `/transcribe` or `/assistant/ask` client
integration, including explicit upload consent, request cancellation and file
ownership while uploading. Live backend integration remains unverified. No live
backend was contacted and no microphone audio was captured/uploaded by automation.

### Recording milestone verification

- **71 unit tests + 17 UI/accessibility tests passed, zero failures**, together
  in `/tmp/worldoutloud-voice/Full.xcresult` and `full.log`. Units took 2.146 s;
  UI took 332.088 s. This retains all 51 existing units and 11 existing UI tests,
  adding 20 recording units and six voice UI tests. No audits or assertions were
  disabled. Focused recording units and all six new UI tests also passed before
  the full run (`Focused2.xcresult`, `VoiceUI.xcresult`).
- Unit coverage includes permission states, explicit/deduplicated requests, late
  permission completion, start/stop/cancel, duplicates, duration/byte limits,
  native completion events, interruptions, background/navigation cleanup, retrying
  a deletion failure, sanitized session errors, invalid results and Record Again.
  Synthetic AAC files are encoded/decoded locally and deleted; missing/empty/
  corrupt/oversize/overlong files and wrong encoding are rejected. No physical
  microphone or native audio session was opened by tests.
- UI coverage includes Voice Question navigation, no recording at launch or after
  permission grant, denied/managed-restriction guidance, Record/Stop/Cancel, the
  recording indicator/duration, Record Again, navigation re-entry, backgrounding,
  interruption/session errors and the largest Dynamic Type. Existing camera,
  snapshot and server-settings accessibility audits still pass.
- **Debug and Release builds passed for iPhone Simulator and unsigned generic
  iPhone** (`sim-debug.log`, `sim-release.log`, `device-debug.log`,
  `device-release.log`). Built Info.plists declare microphone, camera and local
  network purposes only, with default ATS and no background-audio mode. Device
  and Release binaries exclude `--voice-test`. Signing/entitlements were unchanged.
- Project plist, shared-scheme XML with both test targets enabled, tracked/untracked
  whitespace and mobile-only scope checks passed. New voice sources have no
  networking clients/endpoints or logging. Existing camera, Ask, transport and
  backend configuration source files were unchanged. Informational AppIntents and
  Simulator/debugger diagnostics remain in logs; no final compiler/test failures.
- Hardware input quality, real permission sheets, Bluetooth/headset/call routes,
  physical VoiceOver and audio-session restoration with other apps remain device
  acceptance checks. No live backend was contacted and no audio was uploaded.
  No implementation blocker remains for the locally verified recording feature.
- Nine files changed (five new and four updated), all under `mobile/`. Nothing
  was staged, committed, pushed or merged on `feature/karim-ios-ocr-dashboard`.

Reproduce the full run from the repository root with a new result bundle path:

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-voice/DerivedData \
  -resultBundlePath /tmp/worldoutloud-voice/Full.xcresult \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test
```

The four build commands use the same project/scheme, `-configuration Debug` or
`Release`, `-destination 'generic/platform=iOS Simulator'` or
`'generic/platform=iOS'`, a distinct derived-data directory for each variant,
and `-disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build`.

## MVVM refactor verification — November 12, 2026

The microphone checkpoint was first committed/pushed as
`c963a341ce0b55cbb542fb27165af25d226c0fec` with message
`feat(ios): add private microphone recording and voice UI`; origin's branch SHA
was verified to match and the working tree was clean before refactoring.
The architecture/documentation changes described here remain unstaged/uncommitted.

- **74 unit tests and 17 UI/accessibility tests passed, zero failures**, together
  in `/tmp/worldoutloud-mvvm/Full.xcresult` / `full.log`. Units took 2.243 s;
  UI took 324.254 s. All original 71 unit tests and 17 UI tests are byte-for-byte
  preserved, including assertions, launch seams and accessibility audits. Three
  new `ServerSettingsViewModelTests` cover saved/unsaved origin gating, invalid-save
  preservation/error clearing, and editor/store synchronization on reload/clear.
  The focused 27-test view-model/configuration run also passed (`Focused.xcresult`).
- **Debug/Release Simulator and unsigned generic iPhone builds all passed**.
  Logs: `sim-debug.log`, `sim-release.log`, `device-debug.log`, `device-release.log`
  under `/tmp/worldoutloud-mvvm/`. Commands follow [the testing guide](XCODE_TESTING_GUIDE.md).
- The 16 original app source files were reorganized/split into 38 app files.
  Five original unit-test files moved into feature folders without content changes;
  one new settings-editor test file was added. The cross-screen UI test file stayed
  unchanged. No existing app type or test identifier was renamed; duplicated
  private button styles became one shared UI component.
- All 45 Swift files (38 app, six unit, one UI) have exactly one valid project
  reference and one correct Sources membership. PBX groups mirror physical
  directories. Project plist and shared-scheme XML validate; both test targets
  remain enabled. Every Debug/Release build-configuration object is identical to
  the microphone checkpoint, as is the shared scheme.
- Built camera/microphone/local-network purpose strings match the checkpoint.
  Default ATS, no background-audio mode and no additional permission/entitlement
  remain intact. Release/device binaries exclude all Simulator test launch flags.
  Camera/session queues, audio cleanup, Ask cancellation/generation/revision guards
  and dependency injection are preserved. No networking/capture logic lives in
  SwiftUI screens. Existing informational AppIntents/debugger diagnostics remain;
  the final builds/tests have no compiler errors or failures.
- Project/membership/configuration, tracked/untracked whitespace, `git diff --check`
  and mobile-only scope checks passed. Backend, OCR, dashboard and teammates' files
  were untouched. No new dependencies/features or live requests/uploads were added.
- No refactor blocker remains. Physical iPhone permissions, capture/audio routes,
  VoiceOver and live HTTPS/backend operation still require their separate manual
  acceptance checks; mocked tests and unsigned device builds do not establish them.

The root `models/` ignore rule also matches the Swift `Models/` directory on this
case-insensitive checkout. A narrowly scoped `mobile/.gitignore` exception exposes
only its directories and `.swift` files; weights, media and secrets remain ignored.
All 45 current Swift files were checked for Git visibility as well as membership.

## Camera → voice question — previous local-only milestone

Start Camera still opens the existing live rear-camera preview. **Ask a question**
now presents the same `VoiceRecordingView` used by Home → Voice Question, in a
sheet above the camera. The typed snapshot interface is no longer connected to
that camera button. Its existing client and unit tests remain for future work;
this milestone does not call them or any backend. Home Voice Question continues
as an audio-only recorder. Home/camera privacy copy now reflects local-only use.
This section supersedes earlier typed-camera workflow descriptions above.

### Recording and snapshot ownership

Opening the sheet neither records nor selects a snapshot. If permission is needed,
press **Enable Microphone**, respond to iOS, then press **Record** separately.
Granted permission never starts recording. On Record, the existing voice view
model reads the camera's latest real JPEG, validates its receipt age (0–5 seconds),
dimensions/format and existing 10-MiB/20-MP limits, then starts the existing native
recorder. A missing, stale or invalid frame shows an actionable camera message and
does not start audio. Wait for an active camera frame and retry deliberately.

The JPEG is selected at Record time so a permission prompt does not bind the
question to an old view. One immutable selected JPEG stays in memory while the
camera pipeline continues to replace its latest preview frame. **Stop** retains
the selected snapshot and validated temporary audio together as the local
`CameraVoiceQuestion(snapshot:audio:)` draft exposed by
`VoiceRecordingModel.cameraQuestion`. This draft exists only in the stopped state.
The selected image describes that recording's starting view; it is not refreshed
while speaking or represented as current surroundings later.

**Record Again** replaces the prior recording and selects a new fresh snapshot.
**Cancel and Delete**, Back, swipe-to-dismiss, scene inactivity, recording failure
and interruption clear the selected image/draft and invoke existing audio cleanup.
The service owns the temporary M4A; the draft's file URL is borrowed and expires
on cleanup/replacement. No image is saved to disk. Future integration must respect
this lifetime and define freshness at submission; retaining a draft is not an
upload permission or a backend timestamp/session contract.

Microphone permission/denial/restriction guidance, 59.5-second capture budget,
60-second decoded limit, 10-MiB audio limit, session/route interruption handling,
accessibility, concurrency guards and temporary-file cleanup reuse the existing
implementation. No second recorder, new dependency, backend request, Whisper,
Qwen3-VL, TTS, OCR, streaming or dashboard work was added. The capture/session
services and personal Xcode signing configuration are preserved. The camera
permission purpose text now describes local snapshot/voice pairing without uploads;
the microphone and local-network permission text is unchanged.

### Test in Xcode and on iPhone 15 Pro

For Simulator UI only, edit the Debug Run scheme's launch arguments to include
`--voice-test ready --snapshot-test success --server-test success` (each flag/value
as a separate argument). Open Camera → Ask a question. The screen labels its mock;
Record pairs a synthetic in-memory JPEG with mock audio metadata, never hardware
or a network request. Omit `--snapshot-test success` to test missing-frame handling.
Use `--voice-test permission`, `failure` or `interrupted` for those mock states.
Remove manual arguments before running the normal full suite or on hardware.
Command+U runs tests; use [XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md) for details.

You reported that camera preview works on your physical iPhone 15 Pro. Camera plus
microphone operation in this new workflow still needs these manual checks:

1. Open the existing Xcode project, keep your local signing Team, select the
   connected iPhone 15 Pro and press Command+R. Do not add mock launch arguments.
2. Tap Start Camera, allow camera access if needed, and verify the live preview.
   Point at non-private content, then tap Ask a question. Confirm Voice Question
   opens, with no typed question input, microphone indicator or automatic upload.
3. If needed, tap Enable Microphone and grant it. Confirm Ready without recording.
   After any permission prompt, let the camera resume, then press Record. Verify
   the microphone/recording indicators, elapsed time and snapshot-held message.
4. Stop. Verify Record Again is offered and one snapshot/audio pair remains local.
   Change the camera view, press Record Again and Stop to select a new snapshot.
   Inspect only numeric metadata in the debugger if needed; do not export media.
5. Cancel and Delete, then Back (and separately swipe the sheet down). Verify the
   preview remains usable, reopening is idle, and no old draft or audio remains.
6. Repeat while recording with background/foreground, lock, a call/interruption
   and route changes where reproducible. Verify discard without automatic resume,
   camera recovery and a deliberate new Record. This checks simultaneous camera/
   microphone audio-session behavior that Simulator mocks cannot establish.
7. Check denied microphone Settings guidance, VoiceOver focus/labels, maximum
   Dynamic Type, contrast, scrolling and accessible Stop/Cancel/Back controls.
   Also confirm Home → Voice Question still records audio without needing a camera.

No submission or answer generation exists here. Pairing and transport to
`/assistant/ask`, transcription, AI answering and speech playback are future,
separately authorized work. No live backend or real media upload is part of these
checks. Automated results for this milestone follow after verification.

### Camera-to-voice verification — November 12, 2026

- **78 unit tests + 17 UI/accessibility tests passed, zero failures**, together in
  `/tmp/worldoutloud-camera-voice/Final.xcresult` and `final.log`. Units took 2.780 s;
  UI took 320.584 s. The four new units cover explicit snapshot selection after
  permission/Record, coherent stopped pairing, Record Again replacement, missing/
  stale/invalid evidence and cancellation/exit/background/interruption cleanup.
  Record Again also checks synchronous state observers cannot see a new image
  paired with the previous audio metadata. The prior 74 unit tests remain.
- Four typed-camera UI cases were updated for the intentionally changed voice
  navigation, local snapshot state, recording/error/cancel controls, missing
  frames and maximum Dynamic Type. Settings navigation was adjusted to return
  through Camera/Home. All six existing Home Voice Question tests still pass.
  No audit types or assertions were suppressed. The focused 24-unit and five-UI
  runs also passed (`Focused.xcresult`, `CameraUI.xcresult`).
- **Debug/Release Simulator and unsigned generic iPhone builds passed**. Final
  build logs are `sim-debug-verified.log`, `sim-release-verified.log`,
  `device-debug-verified.log`, `device-release-verified.log` in the same `/tmp`
  directory. Built camera purpose text describes local pairing; all other build
  settings, including personal signing and the other permission strings, match
  the task's starting project. ATS remains enforced with no background audio.
  Test seams are still excluded from device/Release builds.
- Project/scheme validation, all 46 Swift memberships (39 app, six unit, one UI),
  new-model Git visibility, tracked/untracked whitespace and `git diff --check`
  passed. The camera capture/session and native audio services, backend clients,
  backend/OCR/teammate files and unrelated local changes were preserved. No real
  microphone/image upload, inference or live server request was performed.
- This task changed 10 existing mobile files and added only
  `Models/Questions/CameraVoiceQuestion.swift`. The existing uncommitted MVVM
  refactor and local signing setup were preserved. Nothing was staged, committed,
  pushed, merged or switched to another branch. Physical combined camera/audio
  operation and native VoiceOver remain the manual acceptance work described above.

## Send camera voice questions to FastAPI — current milestone

**Camera → Ask a question → Record → Stop → Send to AI → recognized question +
AI answer** is now implemented in the client. Home → Voice Question remains a
local audio-only recorder and never gets a Send action or an invented image.
Earlier local-only milestone descriptions above are historical. No live HTTPS
backend request has been verified by this milestone's automation.

### Verified endpoint and response

Read-only inspection of `backend/main.py`, `backend/schemas.py` and
[the shared API contract](../docs/ASSISTANT_API.md) confirms:

- `POST /assistant/ask`, multipart form-data with **only** `audio` and `image` files.
- `audio`: original mono AAC/M4A bytes, `filename="question.m4a"`, MIME `audio/mp4`.
- `image`: the JPEG selected for that recording, `filename="snapshot.jpg"`,
  MIME `image/jpeg`. No recapture at Send and no substitution from a later frame.
- Multipart uses a generated boundary, CRLF separators and a closing boundary;
  no base64, typed-question form field, forced language or invented session fields.
- HTTP 200 JSON includes `question`, nullable `language`, `answer`, `speech_model`,
  `vision_model`, and nonnegative `transcription_seconds`, `retrieval_seconds`,
  `answering_seconds`, `total_seconds`. Model identifiers are decoded, not assumed.
  Current server services identify as `faster-whisper-base` and
  `qwen3-vl:4b-instruct`; examples are not hardcoded client acceptance values.

Empty/malformed question/answer/model fields and invalid timing values are rejected.
Unknown JSON fields are ignored. Error `detail` may be a string/list; HTTP failures
show fixed status-specific diagnostics without exposing that body or proxy HTML.

### Architecture and explicit submission

`AssistantAPIClient` reuses `HTTPTransport` / ephemeral `URLSessionTransport` and
resolves the validated HTTPS origin through `ConfiguredAssistantService`.
A private actor validates/reads bounded media and prepares the body off the main
actor. Files are decoded using existing `AudioRecordingLimits` validation; current
filesystem attributes are read so cached URL metadata cannot hide a changed size.
The request and resource timeout remain 300 seconds. Cookies/cache are disabled,
redirects rejected, TLS validation/ATS enforced, and no credentials are hardcoded.

`AssistantQuestionModel` owns loading, duplicate suppression, replies, fixed errors,
retry and cancellation generations. The configured adapter cancels its child request
and rejects old revision results. The model also subscribes to configuration
revision changes on the main actor, invalidating immediately before view redraws.
`VoiceRecordingView` invokes Send only from the explicit button, displays recognized
question/answer, scrolls to the result/error and requests VoiceOver focus for the
answer. Back stays outside scrolling content. Dismiss Answer keeps the stopped
local draft; Ask Another Question deletes it and returns to recording readiness.

Stop alone never submits. A stopped camera draft offers Record Again, Cancel and
Delete, and Send to AI. Sending disables duplicate Send and Record Again, shows a
loading label and offers **Cancel Request**. Cancel Request cancels/invalidate the
request but retains the stopped draft for deliberate retry. **Cancel and Delete**
also clears the selected snapshot and deletes temporary audio. Back, dismissal,
inactivity and recording failure discard media and pending results. Navigating to
Server Settings leaves the voice screen and therefore discards the draft; configure
before recording when possible. A server URL change also cancels/clears old results.

The camera's normal latest-preview buffer continues independently until the camera
stops; deleting the voice draft does not stop the live preview or retain a frame
history. The M4A remains service-owned temporary storage, never Documents/Photos/
cloud. No raw media, file paths, transcript, request body or arbitrary exception
text is logged. No background session, automatic upload, retry loop or polling was
added. Cancelling cannot withdraw uploaded bytes or prove server inference stopped.

### Freshness, validation and retry

The existing **0–5-second receipt-age check at Record** remains. Send permits a
local draft age of **0–120 seconds from the selected frame's receipt time**, checked
again just before transport. This leaves time for up to 60 seconds of speech and a
short review/retry window. It is an explicit mobile policy, not a server-verified
exposure time or a promise that the scene is still current. Answers are labeled as
about the submitted snapshot, never as continuously updated surroundings.

Each image/audio file is bounded to 10 MiB, JPEG to 20 MP, and decoded audio to
60 seconds. Stop validates audio; Send revalidates current file existence, encoding,
mono format, duration, size, MIME and stopped-result metadata before reading it.
Missing/corrupt/replaced files, an invalid image, future/nonfinite frame time, or an
expired draft fail before upload. The native recorder still uses its 59.5-second
capture budget for AAC padding. No audio transcoding or new snapshot is performed
on retry. Local media remains until explicit replacement/cleanup while onscreen;
expired/missing media requires Record Again.

Missing configuration, DNS, TLS, disconnect, timeout, cancellation, non-HTTP or
malformed JSON, empty answers and HTTP 400/413/415/422/5xx are actionable errors.
401/403 and 404 are handled too. Network/server failures retain the stopped draft;
retry with Send to AI only while it is still valid. A late response cannot populate
an answer after cancellation, dismissal, new recording or a server revision change.

### Backend setup Ahmad must supply

Use an approved reachable **HTTPS origin**, exposing root `/health` and
`/assistant/ask` unchanged. A trusted certificate must match the hostname and be
trusted by the iPhone. Do not use phone localhost as the laptop or weaken ATS/TLS.
The reverse proxy must accept a multipart body over **20 MiB including overhead**
(two files of at most 10 MiB each), and allow the inference/request duration. Avoid
login/redirect pages; the client will not forward private media through redirects.
Agree authorized testers, access/authentication and proxy/media retention/logging
before real uploads. The app has no agreed token/header authentication contract.

Ahmad must provision the existing local Whisper Base files, running Ollama and
`qwen3-vl:4b-instruct` on the backend using the root setup instructions. Nothing was
installed/downloaded on this development Mac or iPhone for this milestone. Health
checks prove HTTP liveness only; first inference/model readiness and real AAC/JPEG
compatibility on that deployment still need live testing. No alternative endpoint,
AI stack or backend implementation was created or modified.

### Mock testing and iPhone 15 Pro acceptance

Automated networking is injected/intercepted and uses synthetic AAC/JPEG fixtures.
For Debug Simulator manual UI, set these separate launch arguments:

```text
--voice-test ready
--snapshot-test success
--server-test success
--assistant-test success
```

Enter/save `https://backend.example` in the mock Server Settings (no Test Connection
is required). Record and Stop, then explicitly Send. `--assistant-test` modes also
include `retry` (first request fails 503, second succeeds), `error`, `timeout` and
`loading`. The UI stub reads no files and opens no sockets; actual file/multipart
validation is covered separately by unit tests. The recorder is labeled as a
Simulator mock and answers are explicitly mock text. All seams are excluded from
Release/device builds. Remove manual launch flags before the full suite/hardware.

For your iPhone 15 Pro:

1. Keep your personal signing Team, select the connected phone and WorldOutLoud
   scheme, and Command+R with no mock arguments. No signing settings were changed.
2. In Server Settings, save Ahmad's approved reachable HTTPS origin. Deliberately
   Test Connection if authorized; Server Reachable is not inference verification.
3. Start Camera → Ask a question. Enable Microphone if needed; granting permission
   must remain idle. Point at non-private test content, press Record, speak a short
   question, then Stop. Confirm no automatic request before Send.
4. **Only when you approve uploading that JPEG and M4A**, press Send to AI. Verify
   loading/disabled duplicate controls, then recognized question and AI answer.
   Evaluate the content independently; a 200 response does not establish accuracy.
5. Try Dismiss Answer, Send again while valid, Record Again with a changed scene,
   Ask Another Question, Cancel Request and Cancel and Delete. Verify correct pairing,
   retained media for retry, deletion and no automatic resume/upload.
6. Check a controlled server failure/disconnect, timeout, changing server settings,
   Back/swipe dismissal and backgrounding during submission. Verify no stale answer,
   no background request and deliberate retry only if media still exists/is valid.
   Check VoiceOver, largest text, contrast and reachable Back/Stop/Cancel/Send.

See [XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md) for exact Xcode/debugging steps.
Physical simultaneous capture/network/TLS behavior and a successful live
`/assistant/ask` remain unverified until these checks actually succeed. Native TTS
is implemented in the following milestone section. Streaming, OCR integration,
searchable visual memory and dashboard are not included.

### Send to AI verification

- **103 unit tests and 23 UI/accessibility tests passed, zero failures.** The
  previous 78 units remain, with 25 assistant tests added; six new UI cases extend
  the previous 17. Final units: `/tmp/worldoutloud-assistant/FinalUnits.xcresult`,
  `final-units.log` (4.139 s). Complete UI suite: `Final.xcresult`, `final.log`
  (471.703 s). That combined run passed 102 units and all 23 UI cases; the final
  client-only preparation-return cancellation guard added one unit afterward, and
  the entire 103-unit suite passed. Unchanged UI cases were not redundantly rerun.
- Coverage includes independent exact multipart bytes, original AAC/JPEG pairing,
  MIME/field names, real synthetic file decoding and limits, nullable language and
  response fields, JSON/empty-answer validation, all required HTTP/network errors,
  no submission before Send, duplicate suppression, retry without re-recording,
  expired media, cancelled preparation with zero transport calls, deletion and
  uncooperative late replies. Server revision changes invalidate both adapter and
  submission model, including change-away/back, clear and parent cancellation.
- UI tests exercise explicit Send, recognized question/answer, dismissal/new question,
  retry, loading/cancel/delete, missing configuration, server changes, maximum text,
  VoiceOver labels and accessibility audits. Home's audio-only Send absence is
  asserted. Initial Back/contrast failures were fixed with a fixed header outside
  the scroll view; no audit types, thresholds or assertions were suppressed.
- **Debug/Release Simulator and unsigned generic iPhone builds all passed**.
  Final logs: `sim-debug-verified.log`, `sim-release-verified.log`,
  `device-debug-verified.log`, `device-release-verified.log`, all under
  `/tmp/worldoutloud-assistant/`. Built purpose strings describe explicit submission;
  default ATS/no background-audio mode remain. Device/Release executables exclude
  all test launch flags, including `--assistant-test`.
- Project/scheme XML, all 52 Swift memberships (44 app/seven unit/one UI), new-source
  Git visibility, whitespace and `git diff --check` passed. All signing and other
  build settings are unchanged except the three intentional purpose descriptions.
  No new dependencies, entitlements, model installations or weight downloads.
- This milestone changes 10 existing mobile files and adds six Swift files:
  `AssistantReply`, `AssistantAPIClient`, `ConfiguredAssistantService`,
  `AssistantQuestionModel`, `AssistantTestScenario`, `AssistantQuestionTests`.
  Existing uncommitted MVVM/camera work and personal signing were preserved.
  Nothing was staged, committed, pushed, merged or switched to another branch.
- **Live /assistant/ask: unverified.** No approved reachable HTTPS backend was
  supplied, and no real image/audio was uploaded. Real phone TLS/routing, local
  network prompts, simultaneous capture, actual AAC/JPEG backend compatibility,
  inference latency/accuracy and physical VoiceOver need the manual checks above.
  No client implementation blocker remains; deployment/access/model readiness and
  approved physical-device acceptance are the outstanding integration requirements.

The final full-unit command used the shared project/scheme, Debug, Simulator UDID
`B165AC91-BE3B-4F81-87AB-426825EEE186`, `-only-testing:WorldOutLoudTests`,
`-parallel-testing-enabled NO -disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO test`.
The complete UI run used the same command without `-only-testing`. Build commands
follow [the Xcode guide](XCODE_TESTING_GUIDE.md), using distinct `/tmp` derived-data
paths for each Debug/Release Simulator/device combination.

## Native answer speech (November 13, 2026)

After a successful camera **Send to AI** (`/assistant/ask`), the answer stays silent
until **Speak Answer** is pressed. **Stop Speaking** stops immediately; **Replay
Answer** replaces playback and starts the same answer from the beginning. These
controls do not submit another request. Only the answer is spoken, not the
recognized question, model names or timings. Home's local recorder is unchanged.

The **Answer voice language** menu offers English, Français and العربية. The
server's `en`, `fr` or `ar` language (including regional tags) selects the initial
voice language. Missing/unsupported language defaults to English; the user can
change it before speaking. The native driver selects an available iOS voice in
that language. If none is available, an actionable message leaves the answer
readable and allows another selection. The app does not download voices or AI
models, use external TTS, store synthesized audio, or add a speech upload path.

`Services/Audio/AnswerSpeechService.swift` contains the observable playback state,
`AnswerSpeechDriving` injection boundary, language mapping and native
`AVSpeechSynthesizer` adapter. `AssistantQuestionModel` owns the service and
forwards its state to the existing SwiftUI answer view. The recorder and speech
adapter share `AudioSessionLease`, so only one can configure the application audio
session. Playback uses `.playback` / `.spokenAudio` and mixes with assistive audio.
It releases the lease and attempts to restore prior session settings on stop,
completion, interruption or failure. Stale completion/notification callbacks cannot
stop a replay. Interruptions, audio-route changes and media-service resets/loss
stop playback; it never resumes automatically.

Dismiss Answer, Record/Record Again, Ask Another Question, deletion, navigation,
server revision changes and app inactivity all stop speech through the existing
assistant reset lifecycle. Language changes also stop playback. Dynamic Type,
scrolling, accessible button names/hints, status text and 44-point minimum targets
use the existing accessible layout. Speech controls use a compact row on wider
phones at standard text sizes and stack vertically on narrow screens or at larger
text sizes. The returned answer comes first, with recording controls below it. VoiceOver may read focused content independently
of these TTS controls; no synthesized answer is started automatically.

Tests inject a silent driver for lifecycle/overlap/error coverage. Debug Simulator
UI scenarios add `--speech-test` to keep playback deterministic and silent; this
flag is absent from Release and physical-device builds. Run without it to inspect
native Simulator voices, which do not establish iPhone audio behavior. No real
phone, interruption, installed-voice quality or live backend success is claimed
by mocked tests. See the testing guide for physical acceptance and results.

Implementation reference: Apple's [AVSpeechSynthesizer documentation](https://developer.apple.com/documentation/avfaudio/avspeechsynthesizer).

### TTS verification results

On November 13, 2026, the final complete run passed **110 unit tests and 25
UI/accessibility tests, zero failures** (seven new units and two new UI cases).
The original accessibility audits remain unfiltered; placing the answer before
recording controls resolved the extended answer layout's audit failure.
Full results: `/tmp/worldoutloud-tts/FinalVerified.xcresult` and
`final-verified.log`, on the iPhone 17 / iOS 27.2 Simulator. Earlier experimental
reports in that temporary directory are diagnostics, not the final results.

**Debug/Release Simulator and unsigned Debug/Release generic iPhone builds passed.**
The Debug Simulator build is included in the full test build; the remaining final
logs are `sim-release-verified.log`, `device-debug-verified.log` and
`device-release-verified.log` in the same directory. Signing settings were preserved.
Project plist validation and `git diff --check` passed.

The existing **45 OCR unit tests passed** without real inference. Repository-wide
Python test discovery was also attempted in the available `.venv-ocr` environment;
`test_assistant`, `test_backend` and `test_transcription` could not import missing
FastAPI. Those backend tests were not executed; the separate OCR environment was
not modified. See `ocr-tests.log` and `backend-tests.log` in the results directory.
No models were downloaded. Actual installed voices, iPhone audio routing,
interruptions, microphone handoff, VoiceOver and live backend integration still
require the physical acceptance steps in the testing guide.

## Live camera streaming foundation (November 13, 2026)

**Production streaming is disabled.** This milestone implements a local sampled-
frame pump and an injectable, in-memory development mock. It does not implement
continuous encoded video, WebRTC, WebSocket, RTSP/HLS, server ingestion, storage,
retrieval, OCR integration or the dashboard. No guessed endpoint receives frames.

### Verified repository capabilities

Inspected `backend/main.py`, the frame-provider/orchestrator code, root README and
`docs/ASSISTANT_API.md`. The implemented business routes are `GET /health` and
multipart `POST /ask`, `/transcribe`, `/assistant/ask`, plus the existing `/test`
page and static assets. They handle individual completed requests. `/health` is
HTTP liveness, not streaming readiness. `/assistant/ask` takes one image and one
audio file; repeatedly calling it is not a streaming contract. Ollama's internal
`stream=False` does not describe phone-camera transport. No streaming route,
WebSocket handler, WebRTC signaling/media path, frame-ingestion/session API or
usable streaming contract was found. This is source inspection of this checkout,
not a probe or assurance about another deployed backend.

The assignment lists WebRTC, RTSP or HLS as possibilities; transport selection is
still pending. Backend `FrameProvider.retrieve` selects one supplied/stored frame
per question and is not an ingestion interface. Existing multipart contracts and
backend/teammate implementations were left unchanged. Future agreed HTTP/wire
contracts belong in `docs/ASSISTANT_API.md` with Ahmad; the interface below is only
an internal Swift boundary.

### Architecture and bounded work

```text
one CameraManager / AVCaptureSession
  ├─ local preview
  └─ existing serial frame queue / CameraFramePipeline (about 1 JPEG per second)
       └─ one replaceable StreamingFrame slot
            ├─ latestFrame → existing snapshot / voice-question workflow
            └─ CameraStreamingModel → serial FrameStreamingTransport → development mock
```

- `StreamingFrame` wraps the existing immutable `CameraFrame` with a local sequence
  and monotonic receipt uptime. Camera media PTS, wall-clock receipt date and uptime
  are different clocks; none is a verified exposure/server timestamp or agreed wire
  field. Sequence increases across pipeline restarts. Stop/interruption clears the
  latest slot and still rejects encoding completed from an older capture generation.
- Camera capture stays separate from transport. `CameraFrameSource` is read-only;
  both snapshots and streaming read the same encoded sample without consuming it.
  No second session, encoder, capture delegate, higher sampling rate, image-quality
  algorithm or microphone/audio-session configuration was added. SwiftUI lazily
  owns the existing camera manager; the streaming model receives its controller.
- The main-actor pump only reads immutable metadata/data references and awaits
  asynchronous transport work. Encoding remains on the existing frame queue. It
  polls at most ten times per second, sends a sequence only once and awaits each
  send before selecting the next frame. There is no per-frame task or FIFO backlog.
- At most one frame is in flight plus the capture pipeline's newest slot. New
  samples overwrite that slot while a connect/send is slow. Already-sent or older
  sequences are ignored; skipped sequence gaps are counted when observed. The
  first sample without a prior sequence establishes a baseline, so counters are
  diagnostics, not a complete count of every hardware/dropped camera frame.
- Samples selected before explicit Start, from the future, or older than two seconds
  at send selection are skipped using uptime. Empty data, >10 MiB, invalid dimensions
  or >20 MP are also skipped. These are local foundation guards using existing image
  limits, not negotiated streaming limits or evidence of server freshness. An in-
  flight send may take longer; no end-to-end latency/freshness guarantee is implied.
  Existing snapshot drafts and AVFoundation/encoder buffers have their own lifetimes;
  the two-frame bound describes the added streaming path, not total process memory.

The transport boundary is:

```swift
protocol FrameStreamingTransport: Sendable {
    func connect() async throws
    func send(_ frame: StreamingFrame) async throws
    func disconnect() async
}
```

A fresh transport is created per explicit Start. Implementations must cooperate
with cancellation, configure bounded I/O timeouts and finish disconnect even when
the worker is cancelled. Connect/send/disconnect are called serially. The future
adapter must define what send completion acknowledges; mock completion means only
in-memory mock receipt. No URL, authentication scheme, network encoding, signaling,
server ownership or acknowledgment protocol is fabricated here.

### State, controls, privacy and lifecycle

Camera → **Streaming** opens an accessible status/control panel. Normal Debug and
all Release builds show **Network streaming unavailable**, a contract explanation,
and disabled **Start Streaming / Stop Streaming** controls. There is no usable mock
control in normal operation, even if Server Settings reports Server Reachable.

Only an explicit Debug diagnostic flag enables **Development mock — no network
streaming**. Its statuses are **Mock idle**, **Mock connecting**, **Mock streaming —
no network**, **Mock stopping**, and **Mock failed**; none claims server connection
or live delivery. UI buttons, fixed diagnostics, counts, retry and Back use Dynamic
Type and accessible names/hints with existing large touch-target styling.

`CameraStreamingModel` exposes `idle`, `connecting`, `streaming`, `stopping`, `failed`.
Duplicate starts are ignored, including throughout disconnect. Stop cancels the
worker and awaits cleanup before returning to idle; failure also disconnects before
retry is allowed. There is no automatic reconnect/retry or auto-start on appearance,
permission grant, returning to the foreground or a server change. Permission is
checked at Start and each pump iteration. Camera loss/interruption/denial/restriction,
leaving the camera, closing the panel, inactivity and backend revision changes stop
the worker. A backend revision subscription invalidates synchronously on the main
actor. A non-cooperative future adapter would leave stopping pending rather than
permit overlapping sessions; real adapters must satisfy the cancellation/timeout
contract before enabling production.

No frame files/history, frame-content logs, transcripts, image hashes or user IDs
are added. The mock retains only the latest 64 receipts (sequence, byte count and
dimensions) plus scalar counters; it does not retain image payloads. Capture retains
its existing latest in-memory JPEG for snapshots. Streaming Stop does not consume or
stop snapshot sampling. Leaving/backgrounding still stops the camera and clears that
slot through its existing lifecycle. Closing the streaming panel stops its diagnostic,
so opening the voice-question sheet does not silently leave a hidden mock running.
Microphone recording, multipart uploads, TTS and their consent/cleanup remain intact.

### Development diagnostics and mock testing

In Xcode **Edit Scheme → Run → Arguments**, explicitly add one flag/value pair:

```text
--streaming-diagnostics success
```

Other modes: `retry` (first connection fails, explicit retry succeeds),
`connect-failure`, `send-failure` (fails after one delivered frame), and `slow`
(three-second sends, useful for observed gap/backpressure counters). The mock uses
asynchronous connect/send delays, cancellable waits and a bounded 150 ms simulated
close. It opens no socket, reads no server URL and writes no files. Unit tests also
inject controlled gates to hold connection/send/close and verify ordering/cleanup.

On Simulator, the explicit diagnostic generates 16×16 samples on a worker queue
through the same `CameraFramePipeline`; it creates no camera session and is labeled
as generated, not camera evidence. It never replaces the voice-question snapshot
provider or makes the camera preview look real. On a physical **Debug** iPhone,
the explicit diagnostic reads the authorized real camera pipeline, still sending
only to memory. Without the flag, or in **Release**, production streaming stays
disabled. Remove manual flags for full automated tests and normal device testing.

### Agreement required before real streaming

Ask Ahmad, and coordinate evidence/storage policy with Mira:

1. Which protocol is implemented and versioned: WSS frames, WebRTC, or another
   agreed transport? What exact route/method, signaling/handshake and secure origin
   are reachable from the iPhone? Supply a minimal request/response/session example.
2. What TLS trust and authentication/authorization apply? How are user/device/session
   ownership, permissions, expiry and unauthorized retrieval scope enforced?
3. How are sessions created, acknowledged, stopped and expired after disconnect?
   What are idle timeouts, cancellation rules and permitted reconnection/retry behavior?
4. What payload/codec/MIME, framing, orientation, dimensions, byte limits and target
   frame rate are accepted? Which frame ID, sequence and timestamp fields are required,
   with what units, clock synchronization and freshness checks?
5. Does an acknowledgment mean received, decoded, stored, selected or processed?
   What ordering, duplicate handling, outstanding-credit/backpressure and drop policies
   are enforced? What are connect/send/ack deadlines and error/close-code semantics?
6. How does `/assistant/ask` refer to streamed evidence, if at all? Existing requests
   still require their own image/audio. Agree authorized session/frame association,
   freshness and historical-vs-current labeling before changing that contract.
7. Are frames stored? Agree explicit consent, retention/deletion, access controls,
   logging and deletion on session expiry before real ingestion/storage is enabled.
8. Supply a backend contract test/mock plus an approved development deployment to
   test successful ingestion, rejected payloads, timeouts, revocation and disconnects.
   Server liveness alone is insufficient to enable the production transport.

Physical-device acceptance and exact test commands are in
[XCODE_TESTING_GUIDE.md](XCODE_TESTING_GUIDE.md). Real network streaming, server
receipt/storage, encoder bandwidth, sustained live-video performance, device memory,
battery/thermal behavior and network resilience remain unverified and unimplemented
where they depend on the missing backend contract.

### Streaming foundation verification results

On November 13, 2026, the final complete run passed **127 iOS unit tests and all
30 UI/accessibility tests, zero failures**: the existing 110/25 plus 17 streaming
unit cases and five streaming UI cases. Every existing accessibility audit remains
unchanged and unfiltered. The camera's original toolbar was preserved and both
panels use one sheet presentation; the Streaming entry is in the camera footer.
The focused presentation check also passed all eight selected existing/new UI cases.

**All four builds passed:** Debug and Release Simulator, plus unsigned Debug and
Release generic iPhone. Personal signing settings match the pre-milestone project.
The existing **45 OCR unit tests passed** with mocked inference. No models were
installed, no backend/teammate source was changed, and no real frames were uploaded.
Project plist validation, new-file whitespace checks and `git diff --check` passed.

Final artifacts are `/tmp/worldoutloud-streaming/Final.xcresult`, `final.log`,
`sim-debug-final.log`, `sim-release-final.log`, `device-debug-final.log`,
`device-release-final.log` and `ocr-tests.log`. Earlier `Full.xcresult` and other
reports are diagnostic/interrupted runs, not final results. None of these mock,
compile or Simulator results establishes physical iPhone/network performance.

Added files: `Models/Camera/StreamingFrame.swift`,
`Services/Networking/FrameStreamingTransport.swift`,
`ViewModels/CameraStreamingModel.swift`, `Views/Camera/CameraStreamingView.swift`,
`App/TestSupport/StreamingTestScenario.swift`,
`WorldOutLoudTests/Camera/CameraStreamingTests.swift`, and
`WorldOutLoudUITests/StreamingUITests.swift` (app paths are under `WorldOutLoud/`).
Updated files: camera pipeline/session controller/manager/view, `AppDependencies`,
project source membership, this README and `XCODE_TESTING_GUIDE.md`. Existing
uncommitted work, voice/TTS code, original tests and current feature branch were
preserved. No commit, push, merge or branch switch was performed.
