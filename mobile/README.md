# WorldOutLoud iPhone app

Karim's native SwiftUI iPhone app, targeting iOS 18.0 or later with Apple system
frameworks only. Open `WorldOutLoud.xcodeproj` and use the shared **WorldOutLoud**
scheme. Development uses Xcode 27.2 / Swift 6.4.2 on Apple Silicon.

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
one frame per second, with only the latest JPEG retained. There is no recording,
image saving, microphone access or OCR processing. A fresh install is unconfigured. Saving a server enables explicit health tests
and snapshot uploads only after Ask; there are no automatic uploads. The preview does not describe the scene
or provide navigation or safety advice. Planned live video transport and visual memory
are not implemented.

Simulator deliberately shows **Camera unavailable in Simulator**, with instructions
to use a physical iPhone; it requests no permission and starts no capture session.
It never presents a simulated image as a working camera.

## Implementation

- `WorldOutLoud/WorldOutLoudApp.swift`: app entry point and navigation stack.
- `WorldOutLoud/OpeningScreen.swift`: preserved accessible opening screen/navigation.
- `WorldOutLoud/CameraView.swift`: preview, permission/error presentation, Settings,
  retry, Back, and scene lifecycle.
- `WorldOutLoud/CameraManager.swift`: main-actor observable state and injectable
  authorization/session boundaries. A serial background queue owns session
  configuration, start/stop and notification handling. Permission requests are
  reused across permission-sheet inactivity. Generation guards reject stale
  session callbacks after exit/retry. No vendor exception details are logged.
- `WorldOutLoud/CameraPreview.swift`: UIKit preview-layer bridge and interface
  orientation updates; disconnects its layer on removal.
- `WorldOutLoud/CameraFramePipeline.swift`: background sample-buffer delegate,
  monotonic throttle, reusable Core Image JPEG encoder and synchronized latest frame.
- `WorldOutLoudTests/CameraManagerTests.swift`: permission and lifecycle unit tests.
- `WorldOutLoudTests/CameraFramePipelineTests.swift`: synthetic in-memory sample
  buffers, actual JPEG decoding, throttle, metadata, errors and lifecycle races.
- `WorldOutLoudUITests/OpeningScreenUITests.swift`: app navigation, error-state and
  accessibility UI checks.
- `WorldOutLoud.xcodeproj/project.pbxproj` and its shared scheme: app/unit/UI targets,
  permission description, and build/test configuration.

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
without embedded credentials are accepted. No server URL is configured in this
build, so normal use cannot send live backend requests. Existing opening-screen
privacy text describes this offline build; revise it before enabling deployment.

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
invented for the backend. String/list `detail` errors, malformed responses,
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

## Backend Connection Configuration (current milestone)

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
