# WorldOutLoud: Xcode testing guide

This guide covers the current native app and its MVVM organization. Verification
uses Xcode 27.2 (27B52), an iPhone 17 Simulator on iOS 27.2, and unsigned generic
iPhone compilation. Deployment target: iOS 18.0. Karim reports successful local testing on his iPhone 15 Pro (see current QA
checklist below). Karim reports native speech and the six current Streaming
preview/counter checks passed on hardware; other layout checks and live backend
integration remain unverified. See [README.md](README.md) for architecture,
API setup, privacy policies and final results.


## Pre-commit hygiene verification

The dashboard ignore exception now exposes only `src/models/types.ts` under its
models directory. Downloaded models, weights and build artifacts remain ignored.
The shared Xcode project contains no personal development-team identifier:
Debug and Release use `Configuration/Signing.xcconfig` and its optional ignored
`Signing.local.xcconfig`. The existing local team is retained in this checkout.

Verification after this configuration-only change: dashboard TypeScript checking
and production build passed; the iOS Debug Simulator build and project plist
validation passed. Xcode's resolved Debug and Release iPhone build settings both
retain the original local team, automatic signing, signing allowed and the existing
bundle identifier. No new signed installation was performed. No application
source or accessibility audit was changed; the latest UI result remains **33
passed, 1 failed**, as detailed below. Git hygiene is corrected, but full QA
sign-off remains blocked by that audit. No staging or publishing was performed.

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

## Missing-server accessibility audit investigation — 13 November 2026

The original `testAssistantMissingConfigurationOffersSettings` **still fails**
on Xcode 27.2 (27B52), iPhone 17 Simulator / iOS 27.2. An unchanged targeted
baseline reproduced `Contrast failed`. The controlled investigation supports an
**XCTest audit visibility/pixel-sampling limitation on this runtime**, rather
than a demonstrated visible-text contrast defect or stale app element geometry.
This does not establish behavior on other OS versions or physical devices.

The foreground voice sheet has a fixed Back header and a separate scroll view.
Its eager stack retains offscreen text in the accessibility hierarchy. The
installed `XCUIElementAttributes.h` documents element frames in screen coordinates;
a frame is not its clipped visible intersection. Captured geometry (points):

| Capture | Mock-description frame (x, y, width, height) | Scroll viewport | Hittable / wholly visible |
| --- | --- | --- | --- |
| Original test, immediately before audit | 24, −100, 334.33, 46.33 | 0, 106, 402, 768 | No / no; intersection empty |
| Control, before ordinary scrolling | 24, −100, 334.33, 46.33 | 0, 106, 402, 768 | No / no; intersection empty |
| Control, after ordinary scrolling | 24, 238, 334.33, 46.33 | 0, 106, 402, 768 | Yes / yes |
| Maximum Dynamic Type, both voice paths | 24, 493, 354, 339.67 | 0, 131, 402, 743 | Yes / yes |

The control asserts that the caption and snapshot description translate equally
(+338 points in the captured run), the caption label is unchanged, and Back stays
fixed (its AX label frame starts at y=72.83; y=62 at maximum text size). Thus the
scroll geometry tracks the content. The flagged audit element screenshot contains
the gray sheet backdrop and fixed **Back** header, not the mock-description text.
The same caption, fully visible as black text on white, passes the **full,
unfiltered** accessibility audit. Both existing maximum Dynamic Type audits also
pass; the caption expands to 339.67 points high and stays within the viewport.
The earlier stabilization audit captured the caption at y=43.7…90, also above
the viewport. Do not confuse that audit-time location with the new pre-audit
snapshot at y=−100: the audit can scroll while evaluating elements.

Only test evidence and a separate control test were added. The original test's
workflow, assertions and full audit remain; no issue handler, exclusion, reduced
audit scope, hidden content, accessibility removal, color change or app layout
change was introduced. `testAssistantMissingConfigurationMockTextWhenFullyVisible`
is a diagnostic control, **not a replacement** for the failing original test.
Evidence capture is restricted to Simulator mock scenarios; no real camera,
microphone or backend media is collected.

Validation:

- Unchanged original targeted baseline: **0 passed, 1 failed** (contrast audit).
- Focused original + control + two maximum Dynamic Type cases: **3 passed,
  1 failed**; only the original case failed.
- Complete UI suite: **33 passed, 1 failed (34 total)**. All 33 original
  cases were retained; the additional fully-visible control passed. The sole
  failure remains `testAssistantMissingConfigurationOffersSettings` (contrast).
  `xcodebuild test` exited 65; this is **not a green suite**. The Debug test
  build succeeded. No Release build or unrelated test suite was rerun for this
  narrowly scoped investigation.

Artifacts are outside Git at `/tmp/worldoutloud-accessibility/`:
`Baseline.xcresult` / `baseline.log`, `GeometryControl.xcresult` /
`geometry-control.log`, and `FullUI.xcresult` / `full-ui.log`.
`evidence/manifest.json` maps exported attachments to tests and readable names.
In `evidence/`, the key saved files are:

- `7C197303-31B5-455B-9124-0A429EE521BA.txt`: original pre-audit geometry JSON.
- `A7D1A9FB-044C-4676-A344-C99460A4A1D3.txt`: original full AX hierarchy.
- `6821E6C6-8F79-4B12-81D6-274D96D60061.png`: auditor's element image (Back).
- `FB5E8729-01D4-42E9-AF88-8637734017D7.txt`: fully visible control geometry.
- `945A3A3B-0FBC-41DB-8A23-16B85ACE0965.png`: unchanged caption fully visible.
- `prior-audit-element.txt`: earlier audit-time element label, frame and AX path
  showing the caption above its scroll viewport.

Preserve these temporary artifacts before clearing `/tmp`. Geometry, hierarchy
and screenshots are also retained inside the result bundles. Reproduce using:

```sh
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-accessibility/DerivedData \
  -resultBundlePath /tmp/worldoutloud-accessibility/Reproduction.xcresult \
  -only-testing:WorldOutLoudUITests \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test
```

For a focused run replace `-only-testing:WorldOutLoudUITests` with the four
`WorldOutLoudUITests/OpeningScreenUITests/<test method name>` selectors above
(`testVoiceLargestTextAccessibility` and
`testCameraVoiceLargestTextAccessibility` are the maximum-text cases).

Remaining blocker: the original automated audit gate is red. No product fix is
justified by this evidence, and this investigation does not grant full QA sign-off.
For physical follow-up, use a clean test configuration with no saved server,
enter Camera → Voice Question, record/stop and explicitly Send to AI. Verify the
missing-server explanation and Server Settings navigation with VoiceOver, at
default and largest accessibility text sizes; scroll both directions and confirm
Back remains reachable and body text does not overlap it. Do not send private
media to a backend. Physical device validation and an independent supported-runtime
comparison have not been performed in this investigation.

## Latest stabilization acceptance: Streaming camera preview

### Stabilization verification and remaining audit issue

**This milestone is not fully green.** The complete iPhone 17 / iOS 27.2
Simulator run executed 165 tests: **164 passed, 1 failed, 0 skipped**.
Breakdown: **132/132 unit tests passed; 32/33 UI/accessibility tests passed**.
All six Streaming UI cases passed, including large text, landscape, preview
retention, failure/retry, navigation and background cleanup. Final-source unit
verification was repeated separately: **132 passed**.

| Check | Actual result |
| --- | --- |
| All iOS unit tests | 132 passed |
| Complete iOS UI/accessibility suite | 32 passed; 1 contrast audit failed |
| Focused Streaming/TTS presentation checks | 7 passed |
| Debug/Release Simulator builds | Both passed |
| Unsigned Debug/Release iPhone builds | Both passed |
| OCR unit tests | 78 passed |
| Provisioned offline OCR API/array/CLI smoke | English/French/Arabic simple synthetic fixtures matched |
| Dashboard tests / TypeScript / production build | 38 passed / passed / passed |
| Project plist / whitespace / signing preservation | Passed / passed / preserved |

The remaining failure is
`OpeningScreenUITests.testAssistantMissingConfigurationOffersSettings`.
The contrast auditor identifies the offscreen Simulator mock-description text at
`y=43.7…90`, outside the voice scroll viewport beginning at `y=106`; its element
image samples the fixed Back header instead. The visible configuration message
remains readable. This is an unresolved viewport/accessibility-metadata audit
issue in that earlier run, not an accepted pass. The later controlled investigation
above supplies evidence for a runtime audit limitation. Simple clipping, a lazy
stack, a different header layout and explicit color experiments did not provide
a safe resolution and were reverted. **No audit type, issue or assertion was
suppressed.** Temporary diagnostics returned false for every issue and were
removed; final tests retain the normal unfiltered audits.

Before QA sign-off/Git preparation, resolve or independently validate this audit
on the target supported runtime/device. Repeat VoiceOver/large-text missing-server
navigation and the compact speech/landscape/maximum-text layouts on the physical
phone. The six current Streaming preview/counter checks are now user-reported PASS
as recorded above; they do not establish these additional accessibility checks.
Contract/adapter collaboration can proceed; do not call the component fully
QA-approved, production-streaming-ready or ready to merge based on these results.

Artifacts are outside Git under `/tmp/worldoutloud-stabilization/`:
`AllVerified.xcresult` + `ios-all-verified.log` (complete run with the one failure),
`FinalUnits.xcresult` + `final-units.log` (final 132-unit pass),
`Presentation.xcresult` (seven focused passes), `AnswerLayout.xcresult` (compact
answer audit pass), and `*-final-source.log` (four final build passes).
`contrast/` and `contrast-element/` contain the saved issue evidence. Other
bundles are diagnostic/interrupted attempts and are not a final green result.
OCR artifacts are `ocr.log`, `ocr-cli-help.log`, `ocr-smoke/results.json`;
dashboard artifacts are `dashboard-tests.log` and `dashboard-build.log`.



This section supersedes earlier pending physical-test statements: Karim reports
English/French/Arabic native TTS and Stop/Replay passed, all five mock streaming
modes/recovery/background/navigation cleanup passed, and camera reuse after
streaming passed. Native accessibility checks were completed. Arabic voice output
remains acceptable but somewhat unnatural; no improvement is claimed. These are
earlier user-reported results. The six latest Streaming checks above additionally
verify moving preview and mock delivery in the current presentation.

The revised sheet keeps the local preview **pinned above the scrollable controls**.
Verbose source/privacy explanations now live in the expandable **Preview and
privacy details** section, keeping controls ahead of long prose at large text.
The mock/no-network disclosure and state remain visible. It reuses the existing
capture session and moves only the preview-layer binding
from the underlying Camera screen. Transport states never replace that preview.
Simulator displays a labelled unavailable-camera surface; no synthetic image is
presented as current camera evidence. Camera denial/failure guidance and explicit
retry remain available in the control region. No extra capture restart occurs
when opening/closing the sheet or starting/stopping/retrying transport.

Physical checklist on iPhone 15 Pro (see six latest user-reported passes above;
remaining scenarios were not performed by this agent):

1. Keep signing settings. Run Debug without flags, Start Camera and confirm moving
   rear-camera preview. Open Streaming: verify a large moving preview, header,
   Network streaming unavailable and disabled production controls. Dismiss:
   confirm the Camera preview returns without a blank/stale view or extra prompt.
2. Run `--streaming-diagnostics success` (separate flag/value entries). Open Camera
   then Streaming; preview must already move while status is Mock idle. Confirm
   opening alone sends nothing. Start, check Mock streaming — no network, then
   Stop; preview must keep moving and controls/counters remain readable.
3. Repeat `slow`, `connect-failure`, `send-failure`, `retry`. Keep the preview visible
   while scrolling to controls and error/retry. Failures must not freeze/remove it;
   Stop affects the transport only. Slow mode still drops older samples; Retry
   starts a fresh mock session and never restarts the capture session.
4. Rotate portrait/landscape, enable maximum Larger Accessibility Sizes and use
   VoiceOver. Preview remains above the scrolling region; header/Back stay
   reachable, and Start/Stop/Retry retain at least 44-point targets. Check readable
   status, mock disclosure, counters and denied-camera guidance. Do not interpret
   the Simulator fallback or a frozen image as verified moving phone pixels.
5. Background/lock during streaming, return: transport stays idle without automatic
   restart; local preview follows its existing foreground camera lifecycle. Close
   Streaming, leave/re-enter Camera, revoke permission and return, and save/clear
   server settings locally without pressing Test Connection. Check cleanup and no
   unexpected transmission. Source/session tests cover these lifecycle boundaries;
   physical behavior still requires this recheck after the UI change.
6. Return Camera → Ask a question → local Record/Stop/Record Again, then run each
   `--tts-diagnostics en|fr|ar` as separate runs. Verify snapshots, microphone
   handoff, explicit Speak/Stop/Replay, Back and inactivity still work. Stop
   Recording stays disabled after Stop; Record Again is the next action.

UI scrolling helpers now target `streaming.controls` after opening the sheet,
use its own viewport coordinates and short slow drags, and fall back to the Home
scroll view before opening Camera. They retain all reachability assertions and
unfiltered audits. The TTS foreground test waits for Back's actual hittability
instead of assuming foreground cleanup/layout finishes in the same UI turn.
Failure screenshots/hierarchy attachments contain only Simulator fixtures and
are kept outside Git for diagnosis. No audit type or issue was suppressed.

The answer screen's compact horizontal speech controls reproduced an
inaccessible-text audit failure. They now stack at phone widths (under 600 points),
while wide layouts may retain rows. The same unfiltered audit passed after this
layout change; the complete regression now audits with the language control
explicitly visible as well as at Dismiss Answer. Native synthesis behavior is
unchanged. The temporary diagnostic callback recorded every issue and was removed;
there is no issue handler or audit filter in the final tests. Recheck this compact
layout with VoiceOver on the phone alongside the preview recheck.

Use the existing commands below for full tests and four build variants. The
latest final native result will be recorded in `/tmp/worldoutloud-stabilization/AllVerified.xcresult`.
`Full.xcresult` is interrupted; `Final.xcresult`, `Focused.xcresult` and
`Scrolling.xcresult` and `Verified.xcresult` are diagnostic failure/interrupted runs and are **not** final passes.
Do not interact with Simulator during the full UI run. Diagnostic flags and real
streaming availability are unchanged. Accepted future API changes must go through
shared API documentation; see INTEGRATION_HANDOFF.md (archived: `git show 8c48730:mobile/INTEGRATION_HANDOFF.md`).

## Current independent QA and iPhone 15 Pro acceptance (13 November 2026)

This section takes precedence over historical milestone instructions below.
**Do not configure or contact a live backend for this QA milestone.** Ahmad has
not supplied a reachable approved HTTPS server. Keep your existing signing/team
settings; no signing edits are needed for this diagnostic.

Evidence categories:

- **Implemented:** local camera/recording/snapshot flow, native AVSpeechSynthesizer,
  latest-frame streaming foundation and disabled production transport.
- **User-reported physical verification:** iPhone 15 Pro launch, preview,
  microphone, Record/Stop/Record Again, local snapshot/audio pairing,
  missing-server handling and unavailable production streaming. These results
  were supplied by Karim, not independently repeated by this agent.
- **New physical checks pending:** English/French/Arabic native voice playback,
  interruptions/audio routes, sustained diagnostic behavior, VoiceOver and maximum
  text. No physical screenshots were supplied in this QA request; existing
  largest-text Simulator audits supplement, but do not replace, their review.
- **Mock-only:** all diagnostic answers, streaming receipts and dashboard records.
  A mock success is not server receipt, inference quality or physical acceptance.
- **Waiting for integration:** approved HTTPS deployment, media/session/auth
  contracts and Mira's authorized processing/retrieval/storage services.

### Offline native TTS — exact launch arguments

In **Product → Scheme → Edit Scheme → Run → Arguments → Arguments Passed On
Launch**, enable one flag/value pair (each flag and value is a separate entry):

| Run | Argument | Value |
| --- | --- | --- |
| English answer | `--tts-diagnostics` | `en` |
| French answer | `--tts-diagnostics` | `fr` |
| Arabic answer | `--tts-diagnostics` | `ar` |

Use the **Debug** configuration with WorldOutLoud and your iPhone 15 Pro selected.
Remove all other manual test flags. In particular **do not add `--speech-test` on
physical acceptance runs**: that flag selects a silent driver in Debug Simulator
UI tests; on physical devices it is ignored. The new diagnostic exists only in
Debug; unknown/missing language values do not expose the entry. Release ignores
these arguments and has no diagnostic entry.

Run with Command+R. On Home, scroll if needed to **Native Speech Test — Mock
Answer**. This reuses the existing answer view, speech service and recorder;
it does not require permission, a snapshot, recording, server configuration or a
request. It immediately displays a visibly labelled fictional answer. No speech
starts until Speak Answer (or Replay Answer) is activated. The real native
AVSpeechSynthesizer is used on the physical device, using installed iOS voices.
Unavailable languages produce the existing readable error; the app does not
fetch a voice/model or substitute a different language.

The diagnostic retains the existing local recording controls for deliberate
microphone-handoff testing. No Send to AI action exists there. Record clears the
answer and stops speech before attempting microphone capture. Permission changes
can also clear the answer; return Home and reopen the diagnostic afterward. Back,
answer dismissal, inactivity and server-revision changes clear/stop speech, with
no automatic speech resume. Reopen from Home to reload the fixture.

### Streaming — exact launch arguments

Disable TTS flags, then enable only one pair below in a **Debug** run:

| Argument | Value | Expected diagnostic |
| --- | --- | --- |
| `--streaming-diagnostics` | `success` | Connect, count mock receipts, Stop returns to Mock idle |
| `--streaming-diagnostics` | `slow` | Three-second send delay; newer samples replace pending ones, observed skip count increases |
| `--streaming-diagnostics` | `connect-failure` | Mock failed, fixed error; retry deliberately fails again |
| `--streaming-diagnostics` | `send-failure` | One receipt, then delivery fails; retry starts a fresh mock session |
| `--streaming-diagnostics` | `retry` | First connection fails; explicit Retry Mock succeeds |

Camera → **Streaming** opens diagnostics. First start/authorize the camera on the
physical phone. Press Start Streaming explicitly. Status must say **Development
mock — no network streaming / Mock streaming — no network**. Physical Debug
uses the existing camera pipeline and authorized frames, delivering only to
memory. Simulator generates labelled 16×16 samples via that same JPEG pipeline.
The bounded mock stores at most 64 metadata receipts, never image payloads.
No socket, URL, media file or backend request is used by this transport.

Test Stop, Back from diagnostic, camera exit, Home/lock, camera-permission loss
and local server save/clear. Each must stop; returning must stay idle until an
explicit Start. Server changes invalidate the session; automated model tests
verify this synchronously. If a placeholder is needed to exercise local save,
use `https://example.invalid`, do **not** press Test Connection, then clear it
(or restore your previous approved configuration). Close the diagnostic before
opening Ask a question: snapshots/recording must still work independently.
Remove all flags and run again: production Start/Stop remain disabled even if a
server URL is saved. No protocol has been invented or enabled.

### Physical acceptance record

Record actual result/date/device iOS/available voices for each unchecked item.
Use fictional words and non-private surroundings; do not attach media. The
checks below are pending unless explicitly identified as user-reported above.

| Check | Procedure and expected result |
| --- | --- |
| 1. Camera preview | Normal run, Start Camera, consent to permission; preview moves/rotates. Back and re-entry work. Previously reported passed by Karim. |
| 2. Voice recording | Open Voice Question; no automatic capture. Enable Microphone, Record, Stop, Record Again, Cancel and Delete. Previously reported passed. |
| 3. Snapshot pairing | Normal camera → Ask a question → Record/Stop. Exactly one current snapshot pairs with that draft; Record Again replaces it. Previously reported local pass. |
| 4. Missing backend | Keep server unconfigured. Camera voice Send to AI gives configuration guidance without upload; Home voice has no Send. Previously reported passed. Do not test a real server. |
| 5. Mock answer | Launch `--tts-diagnostics en`, open labelled Home entry. Answer appears without camera/audio, no Send action and no autoplay. |
| 6. English TTS | Speak Answer, Stop Speaking mid-sentence, Replay, natural finish. Repeat Replay rapidly: one voice only. |
| 7. French TTS | Relaunch with `--tts-diagnostics fr`; check native voice, accents, stop/replay and readable unavailable-voice handling if needed. |
| 8. Arabic TTS | Relaunch with `--tts-diagnostics ar`; check Arabic readability, pronunciation, stop/replay, language menu and unavailable-voice behavior. |
| 9. Streaming | Run each mode above. All statuses say mock, no server connection; counters/skip behavior and deliberate retries match the table. Normal run remains unavailable (previously reported). |
| 10. Lifecycle/audio | Speak then Dismiss, Back, Record, Home/lock, headset route change and controlled interruption. Speech stops, microphone takes over without overlap, nothing resumes automatically. Repeat stream background/navigation/permission cleanup. |
| 11. VoiceOver | Navigate Home, Back, recorder, language menu, speech and stream controls. Verify labels/hints, selected language, disabled states, errors and status changes are understandable. Ordinary VoiceOver announcements are distinct from app TTS. |
| 12. Large text | Maximum Larger Accessibility Sizes, portrait/landscape, Increase Contrast. Scroll to every action. Back remains reachable; labels wrap and buttons retain at least 44-point targets. Recheck Stop/Record Again and speech controls. |

**Why Stop stays visible:** `voice.stop` intentionally stays in the layout and is
disabled whenever recording is not active, including Recording stopped. **Record
Again** is the enabled next recording action. This is not a stale recording state.
Its accessibility hint now explains availability; the UI regression explicitly
asserts disabled Stop after stopping. Stop Speaking is a separate speech control.
At maximum text, controls can require scrolling; they are not all expected above
the fold. A visibly enabled Stop after stopping would be a defect to record.

### Repeatable QA commands and artifacts

The complete native test run includes all unit and UI targets with existing
unfiltered accessibility audits, plus new diagnostic coverage. Use the command
shape in section C, replacing DerivedData/result paths with a fresh folder such
as `/tmp/worldoutloud-qa/`; current logs and results live there. Do not interact
with Simulator during the UI run. Four independent builds use section C's
Debug/Release Simulator and unsigned iPhone destinations. Unsigned iPhone builds
prove compilation, not installation or native voice/audio behavior.

OCR: `.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr*.py' -v`.
Dashboard commands and browser checks are in `../web/dashboard/README.md`.
No models or backend services are required for these tests.

### Final independent verification results

The fresh complete run on 13 November 2026 passed **130 iOS unit tests and 32
UI/accessibility tests**, **162 total, zero failures and zero skipped tests**.
This includes three new diagnostic unit cases and two new diagnostic UI cases.
All existing accessibility audit types and assertions remain enabled. The
recording regression now also asserts disabled Stop after recording has stopped.

| Check | Fresh result |
| --- | --- |
| All iOS unit tests | 130 passed |
| All iOS UI/accessibility tests | 32 passed |
| Debug Simulator build | Passed |
| Release Simulator build | Passed |
| Unsigned Debug iPhone build | Passed |
| Unsigned Release iPhone build | Passed |
| OCR unit tests | 78 passed, mocked inference |
| Dashboard unit/component/a11y tests | 33 passed |
| Dashboard strict TypeScript | Passed |
| Dashboard production build | Passed |
| Xcode project plist / git whitespace | Passed |

Xcode 27.2 (27B52), iPhone 17 / iOS 27.2 Simulator. The complete native result is
`/tmp/worldoutloud-qa/Full.xcresult`; machine summary is `test-summary.json` with
162 passed / 0 failed / 0 skipped. `ios-full.log` contains the full run. Build logs
are `sim-debug.log`, `sim-release.log`, `device-debug.log`, `device-release.log` in
the same folder; OCR and dashboard logs are `ocr.log`, `dashboard-tests.log` and
`dashboard-build.log`. These are local temporary artifacts, not Git inputs.
Unsigned iPhone compilation does not establish installation or hardware behavior.
Binary inspection found both diagnostic flags in the Debug app/dylib and neither
in the Release executable. No personal Xcode project/signing setting changed.

Backend, OCR, shared tests, local backend browser tool and root README hashes
match their pre-QA versions. Existing uncommitted work was preserved, with no
commit/push/merge/branch switch. The branch remains
`feature/karim-ios-ocr-dashboard`. No models or inference runtimes were installed.

Dashboard browser review also found/fixed narrow paused-feed clipping and lost
keyboard focus after simulated failure; production retry focus and selected
mobile/tablet/desktop layouts were verified in Chrome. See its README for scope.
Actual native speech output, physical interruptions, VoiceOver and full zoom/
contrast/device acceptance still require the tester's recorded results above.

## A. Open the project

From the repository root, run in Terminal:

```bash
open mobile/WorldOutLoud.xcodeproj
```

Use this existing project, not a new Xcode project. Select **WorldOutLoud** in the
scheme selector beside the Run/Stop buttons. Command+1 opens the Project Navigator.
Expand WorldOutLoud to see App, Models, Views, ViewModels and Services. These groups
match the physical folders. The app target and both test targets are already
configured; no packages or model downloads are required for build/mock tests.

## B. Run in Simulator

1. Select an installed **iPhone Simulator** in the run destination selector. Do not
   select a generic build-only device if you want to launch the app.
2. Press **Command+R** (Product > Run). Wait for build/install and the opening screen.
3. Home should show WorldOutLoud, AI Visual Assistant, Start Camera, Server Settings
   and Voice Question. At large text sizes, scroll to controls below the fold.
4. Start Camera should show **Camera unavailable in Simulator**. This is deliberate:
   the app requests no camera permission and supplies no fake running camera.
   Ask a question opens the local Voice Question interface. A missing frame prevents
   recording when Record is pressed. Back must return to the camera. Nothing is uploaded until Send to AI.
5. Server Settings should permit editing/saving/clearing a validated HTTPS origin.
   A fresh install is unconfigured; returning installs may retain the saved URL.
   Saving makes no request. Do not press Test Connection against an unapproved
   address. An explicit health check requires a reachable approved HTTPS server.
6. Voice Question should open idle. Opening never requests permission or records.
   Without mock launch arguments, Simulator microphone support may depend on the
   host audio setup and Mac permissions; it cannot establish iPhone audio quality,
   routing or interruption behavior. Use the mock below for microphone-free UI work.

Apple describes choosing a run destination and running on simulated/physical
devices in [Running your app](https://developer.apple.com/documentation/xcode/running-your-app-on-simulated-or-physical-devices).

### Optional microphone-free manual mock screens

In **Product > Scheme > Edit Scheme > Run > Arguments**, add these separate
arguments under Arguments Passed On Launch, enabled only while inspecting mocks:

```text
--voice-test
ready
--server-test
success
```

On Debug Simulator only, Voice Question now labels itself as a mock. Record,
Stop, Cancel and Record Again update simulated states without microphone, audio
session, files or network. Voice modes also include `permission`, `denied`,
`restricted`, `interrupted` and `failure`. `permission` simulates Enable Microphone;
its grant leaves the screen Ready and does not start recording.

For a synthetic camera snapshot, add `--snapshot-test` and `success` alongside
`--voice-test ready`. Camera → Ask a question then pairs the generated in-memory
image with mock audio on Record. This does not open the old typed interface. Record/Stop alone produces no AI
answer; add `--assistant-test success` for the explicit mocked Send to AI flow. Omit the snapshot flag to test missing-camera-frame errors.
`--server-test` supports `success`, `error`, `loading`; its configuration is in memory
and Test Connection is mocked. These are UI fixtures, not successful live tests.
All these seams are absent from Release/device builds. **Remove manual launch
arguments before the automated full suite or physical-device acceptance.**

## C. Run automated tests

1. Select WorldOutLoud and an iPhone Simulator. Use the shared scheme's **Test**
   action with both WorldOutLoudTests and WorldOutLoudUITests enabled.
2. Press **Command+U** (Product > Test). Let the UI runner finish; it launches and
   terminates the app repeatedly. Do not interact with Simulator while it runs.
3. Press **Command+6** to open the Test Navigator. Expand each test class to see
   passed/failed methods. The complete suite now includes 127 unit tests and 30 UI/accessibility tests
   (including native answer speech and streaming foundation coverage). Camera voice and Home audio-only behavior are both covered.
4. For one test, click its diamond/play icon in the editor gutter or its run icon
   in the Test Navigator. To rerun failures, select the failed methods there and
   run them again; do not remove assertions, skip tests or suppress audit types.
5. Open the Report Navigator with **Command+9**, select the Test report, and inspect
   its Tests, failures, attachments and logs. Double-click a saved `.xcresult` to
   open it in Xcode. Apple's [test-results guide](https://developer.apple.com/documentation/xcode/running-tests-and-interpreting-results)
   explains individual test execution and report sections.

Unit tests inject permissions, sessions and HTTP transports. Recording files in
validation tests contain synthetic AAC generated in temporary storage and are
deleted. UI tests use Debug Simulator launch seams. They do not open a physical
microphone, contact a live server, or establish camera/audio/AI accuracy. No private
media or model weights are required. UI audits cover contrast, Dynamic Type and
other accessibility checks, but physical VoiceOver still needs manual testing.

### Terminal equivalents

From the repository root, list available Simulator identifiers if needed:

```bash
xcrun simctl list devices available
```

Replace the destination with an available Simulator on your Mac if this one is
absent. Use a new result-bundle path for every run; Xcode will not overwrite one.

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-mvvm/DerivedData \
  -resultBundlePath /tmp/worldoutloud-mvvm/Full.xcresult \
  -parallel-testing-enabled NO -disableAutomaticPackageResolution \
  CODE_SIGNING_ALLOWED=NO test
```

For a focused run, add for example
`-only-testing:WorldOutLoudTests/ServerSettingsViewModelTests` or
`-only-testing:WorldOutLoudUITests/OpeningScreenUITests/testVoiceLargestTextAccessibility`.
For unit-only or UI-only execution, use `-only-testing:WorldOutLoudTests` or
`-only-testing:WorldOutLoudUITests`. Run the unfiltered suite before shared changes.

Build all four variants using this command shape:

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Debug -destination 'generic/platform=iOS Simulator' \
  -derivedDataPath /tmp/worldoutloud-mvvm/sim-debug \
  -disableAutomaticPackageResolution CODE_SIGNING_ALLOWED=NO build
```

| Variant | Configuration | Destination | DerivedData suffix |
| --- | --- | --- | --- |
| Simulator Debug | Debug | `generic/platform=iOS Simulator` | `sim-debug` |
| Simulator Release | Release | `generic/platform=iOS Simulator` | `sim-release` |
| iPhone Debug | Debug | `generic/platform=iOS` | `device-debug` |
| iPhone Release | Release | `generic/platform=iOS` | `device-release` |

Unsigned device builds verify compilation only; use normal development signing
for installation with Command+R. Keep logs/DerivedData/results outside the repo.

## D. Test on a physical iPhone

### Connect and sign locally

1. Connect the unlocked iPhone to the Mac by cable and accept the device's pairing/
   trust prompts for your Mac. Select the device from Xcode's run destination or
   Device Hub and allow any preparation to finish.
2. If requested, enable **Settings > Privacy & Security > Developer Mode**, restart,
   and confirm enabling it after restart. It may appear only after pairing starts.
   Follow Apple's [Developer Mode instructions](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device/)
   on your consenting development device; do not bypass managed restrictions.
3. In Xcode > Settings > Accounts, add your development Apple Account if needed.
   The app target's Debug and Release configurations use
   `mobile/Configuration/Signing.xcconfig`, which optionally includes the ignored
   sibling `Signing.local.xcconfig`. This checkout retains your existing team in
   that local file. On a fresh checkout, create it with `DEVELOPMENT_TEAM =` followed
   by your own team identifier. Do not commit the local file or put the identifier
   into the shared project. Automatic signing and the existing bundle identifier
   remain enabled; Xcode uses the local value for normal Command+R device runs.
   The local file is optional for unsigned compilation. If a separate test target
   needs a team, configure its local signing separately rather than publishing a
   personal team in the shared project. See
   Apple's [signing setup](https://developer.apple.com/documentation/xcode/adding-capabilities-to-your-app).
4. Select the physical iPhone and press **Command+R**. The unsigned Terminal build
   above cannot install an app. No extra recording/background capability is needed.

### Camera and snapshot capture

- Start Camera. Allow the camera prompt and check rear-camera movement, rotation,
  Back/re-entry, background/foreground and the system camera indicator. Deny access
  once to check Open Settings; re-enable permission and return. Use consenting
  subjects and non-private surroundings.
- Open Ask a question: the shared Voice Question recorder opens, without recording.
  Enable Microphone if required, then press Record to pair one fresh snapshot with
  local audio. Stop keeps the pair; Record Again replaces it; Cancel/Back discards it.
  Uploads/answers occur only after explicit Send to AI to the configured HTTPS server. Inspect only
  `CameraManager.latestFrame` numeric metadata if needed; never export private JPEGs.
- Live backend requests in future integration still need an approved reachable
  HTTPS server and explicit media consent. Phone localhost refers to the phone.
  Test Connection remains a separate liveness check; keep ATS/TLS verification.

### Microphone and cleanup

- Open Voice Question with no test arguments. Confirm no prompt/indicator until
  **Enable Microphone**. Granting permission must leave Ready; only **Record** starts
  capture. Check the iPhone's microphone indicator, visible recording state, elapsed
  duration and remaining time.
- Speak non-private words, **Stop**, and check Recording stopped and **Record Again**.
  The result is local M4A/AAC mono audio. Home Voice Question stays local; camera
  voice questions submit only on Send to AI. Native TTS is implemented for displayed answers; use the offline Debug diagnostic below without a backend.
  Record Again replaces it; **Cancel and Delete** removes it and returns Ready.
- Stop a recording, then Back/re-enter. The prior result must disappear. Repeat
  while actively recording, background/lock the app, return, and check discard
  without automatic resume. Test an interruption and headset/Bluetooth route change
  with a consenting tester. Check other audio resumes appropriately after stop.
- Check the automatic capture stop (59.5 s budget for AAC padding) and decoded
  duration <=60 s. The final file must be <=10 MiB. Do not export audio to verify it.
- For cleanup inspection, set a breakpoint in `NativeAudioRecording.cancel()` or
  `NativeRecordingResources.discard()` and inspect the app's temporary container
  locally, where supported by Xcode's device tools. No file should remain after
  normal cleanup. Do not attach or copy private audio. Deletion errors must show
  the fixed cleanup message and allow retry; abrupt process death is covered by
  cleanup on the next voice-feature entry, not immediate execution after a crash.
- Deny microphone access and verify Settings guidance. Enable it in Settings and
  return: recording must remain idle. Review restrictions only on a managed test
  device where available; the app cannot override policy.

### Accessibility

Turn on VoiceOver on the test phone and navigate by swiping and activating labeled
controls. Check focus, status/error text, recording indicator, Back/Done, Stop and
Cancel. Increase text size through Settings > Accessibility > Display & Text Size
> Larger Text, including Larger Accessibility Sizes. Check scroll reachability and
readability; try Increase Contrast too. UI automation audits complement this check
but do not establish physical VoiceOver usability.

## E. Debug and troubleshoot

Click the editor gutter beside a relevant executable line to add a breakpoint.
Good locations are the ViewModels' Record/Stop/submit/save actions and service
start/stop/cancel methods. Run, trigger that action, inspect state and numeric
metadata in the Variables view, then use Continue/Step Over. Command+8 opens the
Breakpoint Navigator. Avoid leaving breakpoints enabled during unattended tests.

Show the debug area with **Shift+Command+Y** and select its console. No media logs
are expected: do not add `print`/logging of audio, JPEGs, transcripts, questions,
credentials or sensitive file paths. Inspect flags, states, duration and sizes.
Use **Command+5** (Issue Navigator) for compiler errors; select the first relevant
error to reach its source. Command+9 opens build/test reports and their logs.

| Issue | Checks |
| --- | --- |
| No iPhone Simulator destination | Xcode > Settings > Components: install/enable iOS support and a compatible Simulator runtime, then select a device. Device Hub can add a Simulator. Do not delete existing devices as a first step. See Apple's [component instructions](https://developer.apple.com/documentation/xcode/downloading-and-installing-additional-xcode-components). |
| Terminal uses the wrong Xcode | Check `xcodebuild -version` and Xcode > Settings > Locations > Command Line Tools; choose the intended installed Xcode locally. |
| Device unavailable or preparing | Unlock/pair the phone, check its cable/trust and Developer Mode, and wait for preparation. Ensure Xcode supports that iOS version. |
| Signing/provisioning failure | Check your Apple Account, selected Team and automatic signing on the target named in the error. Do not commit personal identifiers or disable device security. |
| Camera missing on Simulator | Expected. Use a physical iPhone for live frames; UI fixtures do not validate capture. |
| Permission denied | Review WorldOutLoud in iPhone Settings and Privacy & Security > Camera/Microphone. Return and retry explicitly. A managed restriction needs administrator review. |
| No microphone data in Simulator | Use the labeled Debug Simulator mock to inspect UI. Only a consenting physical-device test verifies the iPhone input. |
| Red file references after moving files | Confirm the branch and `mobile/WorldOutLoud` folders. Reopen this existing project; avoid duplicate file additions. File references and target membership are supplied by the project. |
| UI runner hangs or fails to connect | Stop the run, wait for Simulator to settle, inspect the report, and rerun the affected test. Keep the failure report; rerun the full suite after any code fix. |
| Server/DNS/TLS error | Confirm the approved origin, route, trusted certificate and backend readiness with Ahmad. Do not bypass HTTPS, hardcode credentials or use physical-phone localhost for the laptop. |

## F. Acceptance checklist

- [ ] Home, Camera, Server Settings, Snapshot Question and Voice Question open;
      navigation, Back and Done remain reachable.
- [ ] No recording on screen entry or permission grant; no unexpected uploads.
- [ ] Camera permission, preview and fresh snapshot metadata work on hardware.
- [ ] Microphone permission, denial/restriction guidance and deliberate retry work.
- [ ] Record, Stop, Cancel and Record Again give correct status and control states.
- [ ] Limits, interruption/background/navigation cleanup and temporary-file deletion
      work; no automatic resume and no media logs.
- [ ] VoiceOver, maximum text, contrast and touch targets remain usable.
- [ ] Answers stay silent until Speak/Replay; English/French/Arabic voices,
      Stop, replay replacement, interruptions and microphone handoff work on hardware.
- [ ] Dismissal, Record Again, leaving, inactivity and server changes stop speech.
- [ ] All 127 unit tests and 30 UI tests pass, including Send to AI and cleanup assertions/audits.
- [ ] All four build variants pass; purpose strings and ATS remain intact.
- [ ] No feature regression, new upload path or changes outside mobile/.
- [ ] Record physical-device results separately. Mark live backend and hardware
      checks unverified until actually completed; Simulator mocks do not satisfy them.

## Recorded refactor results

On November 12, 2026, the full run passed **74 unit tests and 17 UI/accessibility
tests**, zero failures, in `/tmp/worldoutloud-mvvm/Full.xcresult`. Debug/Release
Simulator and unsigned generic iPhone builds passed. Project references, membership,
build settings, scheme, purpose strings, ATS and whitespace checks passed.
These are Simulator/mock and compile results; the physical-device/live-backend
acceptance boxes above remain unverified. See the README for timings and log paths.

For the current camera-to-voice workflow, snapshot lifetime, combined mock launch
arguments and exact iPhone 15 Pro steps, see the latest section in [README.md](README.md).
Earlier recorded refactor counts describe that historical run.

## Camera voice Send to AI: current testing workflow

The current camera screen uses Record → Stop → **Send to AI**. Stop never submits.
Home Voice Question stays audio-only with no Send action. Older local-only counts
and screenshots above describe their dated milestones.

For fully mocked Debug Simulator UI, use `--voice-test ready`,
`--snapshot-test success`, `--server-test success`, `--assistant-test success`
(each flag/value separate). Save `https://backend.example` in the mock settings,
then Camera → Ask a question → Record → Stop → Send to AI. Try assistant modes
`retry`, `error`, `timeout`, `loading`; no real microphone, file upload or network
is used by the UI stub. Unit tests generate actual synthetic AAC/JPEG for request
validation and exact multipart bytes. Remove manual flags before Command+U.

For a real iPhone 15 Pro test, retain your existing signing configuration and
select the phone/WorldOutLoud scheme, then Command+R without test flags. Save only
Ahmad's approved HTTPS origin, trusted by that phone, and optionally perform the
explicit health test. The origin must expose `/assistant/ask`, accept both files
(up to 20 MiB plus multipart overhead) and permit inference time. Models run on
Ahmad's prepared backend, not the phone; health does not check their readiness.

Use consenting, non-private content. Start Camera, Ask a question, Enable Microphone
if needed, Record a short spoken question and Stop. Confirm the microphone stops
and no upload occurs. **Approve the image/audio by pressing Send to AI yourself.**
Expect loading, a recognized question and an answer about the submitted snapshot.
Check VoiceOver focus, largest text and Back/Cancel/Dismiss Answer/Ask Another
Question. Check Record Again pairs a new image/audio rather than an older draft.

Cancel Request retains media for retry; Cancel and Delete, leaving/dismissal or
inactivity deletes it. Opening Server Settings leaves the voice screen, so record
again afterward. Changing a server cancels/invalidates old results. Retries require
the original media to remain valid: receipt age <=120 seconds at submission,
each file <=10 MiB, image <=20 MP and decoded audio <=60 seconds. Capture still
requires a fresh <=5-second frame at Record. These are mobile receipt-time policies,
not verified exposure timestamps or current-scene guarantees.

Deliberately test a controlled 503, disconnect/timeout, cancellation, backgrounding
and configuration changes. Confirm no stale answer and no background/automatic
retry. Keep ATS/certificate validation enabled. Do not copy private media or log
transcripts/file paths when debugging. No live success is claimed by automated
or unsigned-build results; record actual phone/server acceptance separately.

For the terminal command examples use `/tmp/worldoutloud-assistant/DerivedData`
and a new result bundle path. New targeted suites are
`WorldOutLoudTests/AssistantQuestionTests` and UI test methods beginning with
`OpeningScreenUITests/testAssistant`. Full results are recorded in the README.

Current milestone results: **103 unit tests and all 23 UI/accessibility tests passed**;
Debug/Release Simulator and unsigned generic iPhone builds passed. Results/logs are
under `/tmp/worldoutloud-assistant/` (`FinalUnits.xcresult`, `Final.xcresult`, and
`*-verified.log`). The final client-only cancellation guard was followed by a full
unit rerun; the unchanged complete UI suite had already passed. Signing settings
were preserved; no real media/live backend request was tested. See the README for
coverage, artifact details and outstanding physical-device acceptance.

## Native TTS acceptance and regression tests (November 13, 2026)

The answer's **Speak Answer**, **Stop Speaking**, **Replay Answer** and **Answer
voice language** menu are implemented. Response arrival never starts TTS.
`AnswerSpeechTests` covers language tags, replacement without overlap, stale
completion rejection, completion/interruption, empty answers, unavailable voice,
recording conflict and session errors. `AssistantQuestionTests` additionally
checks explicit start, answer dismissal, language/server changes and reset cleanup.
Two new UI tests cover deliberate Speak/Stop/Replay/Dismiss and Record Again at
maximum Dynamic Type. Answers appear before the recording controls; speech buttons
stack on narrow screens and at larger text sizes. All existing accessibility audit
types remain enabled, with no issue filters. UI fixtures are silent (`--speech-test`, Debug Simulator
only); unit driver callbacks do not establish real interruption handling on hardware.

Use the same shared scheme and Command+U procedure above. TTS milestone totals were
**110 unit tests and 25 UI/accessibility tests**. For a targeted run use
`-only-testing:WorldOutLoudTests/AnswerSpeechTests` or
`-only-testing:WorldOutLoudUITests/OpeningScreenUITests/testAnswerSpeechExplicitSpeakStopReplayAndDismiss`.
Full-run artifacts for this milestone are under `/tmp/worldoutloud-tts/`, with
`FinalVerified.xcresult` (the full run), `Units.xcresult` (the initial unit run),
and build/test logs. These temporary paths are local
to the development machine, not committed artifacts.

Physical iPhone steps (pending; use consenting, non-private test content):

1. Keep existing signing, select WorldOutLoud and your iPhone, remove all mock
   launch flags, and run. Configure the approved HTTPS backend. Camera → Ask a
   question → Record → Stop → Send to AI. Verify the answer is displayed and no
   TTS starts. VoiceOver's ordinary focus announcements are separate from TTS.
2. Ask short English, French and Arabic questions, checking returned language and
   answer. Select each corresponding menu option. Press Speak Answer; check
   pronunciation, routing and intelligibility. Check airplane-mode replay of an
   already received answer to confirm playback needs no backend. Restore network
   before another request. If an iOS voice is unavailable, verify the message and
   readable answer; the app must not start a download or substitute another language.
3. Press Replay while speaking repeatedly; confirm the answer restarts with one
   voice. Stop mid-sentence, then Replay after stop and after natural completion.
   Check that neither Stop nor Replay resubmits audio/image.
4. During speech test Dismiss Answer, Record Again, Ask Another Question, Back,
   Server Settings/server replacement/clear, and Home/background/lock. Verify
   immediate stop, no stale answer and no automatic resume. Record Again must
   capture the microphone without simultaneous TTS; returning to an answer must
   require another explicit Speak/Replay action.
5. With headphones/Bluetooth, test a controlled route change/disconnection and
   incoming call/Siri interruption. Speech must stop and stay stopped after the
   interruption ends. Verify subsequent explicit replay and microphone recording
   still work. Check that other apps' audio recovers after stop. Do not test while
   navigating hazards or performing an activity that needs attention.
6. Enable VoiceOver and the largest Accessibility text size. Navigate the language
   menu and all speech buttons; check names, hints, disabled states, readable status,
   scrolling and touch targets in portrait/landscape. Confirm assistive navigation
   audio is usable during playback and the answer remains readable after failures.

Record device/iOS, available voice languages, routing, actual results and failures
separately, without private media/transcripts. Simulator and unsigned device builds
cannot verify these hardware checks.

Final TTS verification: **110 unit tests and all 25 UI/accessibility tests passed,
zero failures** in `/tmp/worldoutloud-tts/FinalVerified.xcresult` (iPhone 17,
iOS 27.2 Simulator). All original accessibility audit types remain enabled and
no issue filters were added. Debug/Release Simulator and unsigned Debug/Release
generic iPhone builds passed; project plist validation and whitespace checks passed.
The existing 45 OCR unit tests passed. Full Python discovery could not import the
three backend test modules because FastAPI is absent from the available OCR-only
environment; backend results remain unverified. Physical-device checks above are
still pending. See the README's TTS verification section for exact artifact/log
paths and the distinction between final and earlier diagnostic reports.

## Live camera streaming foundation: testing and iPhone acceptance

The current milestone adds a latest-frame pump and development mock, **not a real
backend stream**. See the README's streaming-foundation section for source-verified
routes, the Swift transport interface, buffer limits, cancellation behavior and the
exact questions for Ahmad. No backend source or existing API contract was changed.

New `CameraStreamingTests` cover explicit start/stop, duplicate prevention, delivery,
10,000 producer updates under a held send (only first/newest delivered), serial sends,
frames during connection, stale/pre-start/future/invalid frames, cancellation,
disconnect-before-restart, connect/send failure, retry without stale replay, background/
navigation/camera loss, permission checks, configuration save/clear, deinit, bounded
metadata receipts and shared camera-session/snapshot behavior. Existing camera,
snapshot, voice and TTS tests remain enabled. `StreamingUITests` adds normal disabled
production controls, explicit mock labels/delivery/navigation, failure/retry,
background cleanup/no resume and largest-text accessibility. All accessibility audit
types remain enabled; no issue filters or skipped checks were added.

The suite now contains **127 iOS unit tests and 30 UI/accessibility tests**. With the
WorldOutLoud scheme and an installed iPhone Simulator selected, remove manual Run
arguments and press Command+U. Do not interact with Simulator during UI automation.
For targeted runs use `WorldOutLoudTests/CameraStreamingTests` or
`WorldOutLoudUITests/StreamingUITests`. Terminal equivalents from the repository root:

```bash
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -destination 'platform=iOS Simulator,id=B165AC91-BE3B-4F81-87AB-426825EEE186' \
  -derivedDataPath /tmp/worldoutloud-streaming/DerivedData \
  -parallel-testing-enabled NO -resultBundlePath /tmp/worldoutloud-streaming/Final.xcresult \
  CODE_SIGNING_ALLOWED=NO test
```

Use an available destination on your Mac and a new result-bundle name for each run.
For builds, use `build`, `-configuration Debug` or `Release`, and
`-destination 'generic/platform=iOS Simulator'` or `'generic/platform=iOS'`, with
separate derived-data directories and `CODE_SIGNING_ALLOWED=NO` for unsigned checks.
Do not alter personal Team/signing settings. Current artifacts/logs are under
`/tmp/worldoutloud-streaming/`; `Final.xcresult` is the final complete run; `Focused.xcresult` and
`Presentation.xcresult` are focused checks. Earlier reports are diagnostics. These are temporary local artifacts.

For manual **Debug Simulator** diagnostics add `--streaming-diagnostics success`
(or `retry`, `connect-failure`, `send-failure`, `slow`) in Edit Scheme → Run → Arguments.
Open Camera → Streaming. Simulator still says no physical camera is available;
generated samples use the same JPEG pipeline, are explicitly labeled and never
substitute for snapshot/voice-question evidence. Start begins only an in-memory mock.
Mock status/delivery is not evidence of backend streaming or network throughput.

Physical iPhone checklist (pending; obtain consent and use non-private test content):

1. Run normally without diagnostic flags. Keep existing signing, select the phone,
   and Command+R. Confirm local preview/sampling work. Open Streaming: production
   Start/Stop are disabled and explain the missing contract, even with a configured
   reachable server. No automatic upload/connection occurs at launch or camera entry.
2. In a **Debug** scheme only, explicitly add `--streaming-diagnostics success`.
   Open Camera → Streaming, confirm the development/no-network label and press Start.
   Wait for real camera samples to increment mock metadata counts. Stop, start again,
   and press Start repeatedly where enabled; ensure no duplicate session/automatic
   restart. Never treat the counter as server receipt or a storage result.
3. Try `slow` to observe skipped intermediate samples while preview stays responsive.
   Try `retry`, `connect-failure` and `send-failure`. Check connecting/stopping/failed
   state, fixed error text and explicit retry. Stop must finish cleanup before another
   session starts. Record actual behavior; mocks cannot test real network cancellation.
4. While active, close the diagnostic, leave Camera, press Home or lock, and return.
   Confirm it stops and stays idle. Revoke camera permission in Settings, return, and
   verify Start stays disabled/capture denied; restore permission and deliberately
   restart the preview/diagnostic. No auto streaming follows permission restoration.
5. Change/save/clear the backend through Server Settings. Closing the diagnostic
   already stops it; verify it stays stopped on return. Unit tests separately change
   configuration during a held send to test synchronous invalidation without UI exit.
6. Stop/close the diagnostic and exercise Camera → Ask a question → Record → Stop →
   explicit Send to AI, then Speak/Stop/Replay in English/French/Arabic. Check a fresh
   snapshot, temporary-media cleanup and no audio-session interference. Models run
   only on the already prepared backend; do not install/download any for this test.
7. With VoiceOver, largest Accessibility text and portrait/landscape, navigate Start,
   Stop, retry, status, counters and Back. Confirm readable wrapping, reachable 44-point
   targets and truthful mock labels. Check preview responsiveness, memory and device
   temperature during a short consenting diagnostic; no measured limits are claimed.
8. Remove manual arguments afterward. Check a Release build remains disabled even
   if the same diagnostic arguments are supplied. Do not enable a real transport or
   send frames until Ahmad's API/auth/session/retention contract is agreed and tested.

Record device/iOS, build type, scenario and results without image/transcript content.
Real server streaming, network throughput/latency, packet loss/reconnects, server-side
freshness/ownership/storage, long-running performance and physical accessibility are
not established by these mocked tests or unsigned builds.

Final streaming-foundation results (November 13, 2026): **127 unit tests and all
30 UI/accessibility tests passed, zero failures** in
`/tmp/worldoutloud-streaming/Final.xcresult`. All original audits remain unchanged
and unfiltered. Debug/Release Simulator and unsigned Debug/Release generic iPhone
builds passed, as did the 45 existing OCR unit tests, project validation and
whitespace checks. Signing settings were preserved. The final camera keeps its
original toolbar; Streaming is a footer button, and questions/streaming share one
sheet presenter. See the README for exact logs and changed files. Physical-device
acceptance and real streaming remain pending the hardware checks and backend
contract; mocks and builds do not establish either.
