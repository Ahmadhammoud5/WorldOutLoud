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
one frame per second, with only the latest JPEG retained. The camera pipeline
does not save images or process OCR. The separate Voice Question screen now offers
temporary local microphone recording, described below. A fresh install is unconfigured. Saving a server enables explicit health tests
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
