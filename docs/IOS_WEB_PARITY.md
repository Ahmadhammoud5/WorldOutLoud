# Native iOS ↔ web Live Assistant parity

Source of truth: `web/dashboard/src` at integration commit `9ff39c0` (LocalWorkspace, LiveAssistant,
desktopTesting, speechArbiter, voiceActivity, limitedNotice, deviceMotion, smoothPreview, preferences, i18n,
appStrings, Memory/Help/Settings views). Native: `mobile/WorldOutLoud` (SwiftUI, AVFoundation, Vision,
CoreMotion, AVSpeechSynthesizer). The shared FastAPI backend does all AI work; no WebView, no new backend, no
model added to the phone (Apple Vision's built-in face detector stands in for the web's MediaPipe BlazeFace).

Verification key: **U** unit test (fixtures), **UI** simulator UI test (fixtures), **B** compiles and is wired;
reviewed against the web code but not exercised by an automated test, **P** needs a physical iPhone plus a real
backend (not done). Fixture tests prove app logic, not camera, speech or model accuracy.

| Web feature | Web implementation | Native before | Implemented natively | Verification |
|---|---|---|---|---|
| App shell: Home, Voice, Memory, Help, Settings; header status pill and Stop Live | LocalWorkspace nav + header | Legacy home with links; separate Live screen | `LiveAppShell` TabView, `LiveHeader` pill and Stop Live on every tab; Live keeps running across tabs | UI (tabs, Stop from header) |
| Quick actions | quick cards → views | Legacy quick actions | `LiveQuickActions` switch tabs | B |
| Six-digit pairing | `/local/bootstrap` X-WOL-Pair | `/native/pair` adapter (earlier work) | Kept; pairing card on Home, code sanitised to 6 ASCII digits, lockout/expired messages | U, UI |
| Consent before Start | consent checkbox | Toggle | Kept on Home; Start disabled without consent | UI |
| Unified Live Assistant | LiveAssistant portals | Single Live screen | Hero (phase, actions), alert card, camera card, status list, conversation on Home/Voice | UI |
| Continuous camera streaming, one upload in flight, newest pixels | `DesktopTestingController.sample/schedule` | Pump 2.5/s, 1/s low power | 0.4 s with alerts on, 1 s off (web); Low Power keeps the rate (web); paced from sample start; wire sequence continues from `last_sequence` across camera restarts | U |
| Detail samples when text is unread | `detail_wanted` → 3 frames at 1280 | – | 960 px samples, 1280 for 3 samples after `detail_wanted` | U |
| Camera direction | `facingAuto` / explicit; `camera_facing` | Always `unknown` | Automatic (back camera = forward, front = unknown) or explicit; sent with every frame | U |
| Device motion (tilt, moving) | `deviceMotion.ts` → `camera_pitch`, `device_moving` | – | CoreMotion `LiveMotionSensor`, same elevation formula and 0.6 m/s² spread | U (formula), P |
| Proactive obstacle warnings | `onAwareness`, banner 8 s, earcon, vibrate | – | Alerts decoded from each acknowledgment, banner, two-tone cue (also at once while you are speaking, through the recorder's play-and-record session), haptic, spoken via arbiter, warning log | U, P (cue while recording) |
| Warning prioritisation / one voice | `SpeechArbiter` urgent>answer>warning>notice, resume, stale drop, 8 s repeat | – | Exact Swift port `SpeechArbiter` | U |
| Never talk over the user's question; urgent after 1 s | held warnings | – | Held during speech; urgent releases after 1 s, discards the partial question with a notice | U |
| Limited awareness notices (dark, blur, plain, bright, stalled, offline) | `limitedNotice.ts` | – | Exact port `LimitedNotice.step`; phone-voice connection lost/restored | U |
| Automatic microphone, ON by default, ON/OFF | HandsFreeListener, micOn pref | Done earlier | Kept; Option-M shortcut | U, UI |
| Voice activity detection | `voiceActivity.ts` | Port without pause event | Added first-pause event → `/prefetch`; speech start → `/prepare` (throttled as web) | U |
| Automatic question submission, never retried | `answer()` | Done earlier | Kept; 3 failures pause listening and say so | U |
| Tap to ask / Send question while hands-free | `tapToAsk` | Separate Record/Stop/Send fallback | Single Ask/Send button, manual capture inside hands-free, too-short check | B |
| Speech recognition and language hint | `language_hint` unless auto-detect | Separate pickers | One language; auto-detect toggle omits the hint | U |
| Sentence-by-sentence answers | NDJSON `stream=true`, `onPhrase` | Final JSON only | `askStreaming` (URLSession line streaming), sentences spoken as they arrive, final not repeated when complete | U |
| Automatic TTS, Stop speaking, Speak again | arbiter + local voice | AVSpeech | AVSpeechSynthesizer through the arbiter; rate and voice choice kept | U |
| Server voice fallback (Piper) | `speech=piper`, `/speech` | – | Only when no iOS voice exists for the language and the server reports one | B |
| Listening resumes after speech (0.5 s echo guard) | `resumeListening` | Done earlier | Kept, now driven by the arbiter's idle state | U |
| Audio cues (warning, ready, sent, stop) | Web Audio tones | – | Same frequencies/envelopes synthesized in memory, played under the audio lease | U (waveforms), P (audibility) |
| Spoken notices (ready, not heard, view dark…, mic unavailable, camera stopped, on battery, listening paused) | `NOTICES` | Ready only | All keys in en/fr/ar | U |
| Question failure explained out loud | `noticeFor` | Text only | Port; uses backend `detail` (404 dark/blurry/no memory) | U |
| Smooth privacy-protected preview | SmoothPreview (BlazeFace + server boxes, mosaic, fail closed) | Server-redacted samples only | `SmoothPreviewRenderer`: Apple Vision faces + server boxes that follow camera motion (port of the web's 80×45 thumbnail shift estimate; less widening when followed), mosaic on a scene cut or when server regions are 1.5–6 s old, nothing after 6 s or on failure; falls back to the server-redacted sample | U (shift estimate, mask geometry), P (visual) |
| Face privacy status | status row, diagnostics | Text | Status row, diagnostics counts, preview hidden on failure | U |
| Camera visibility (Hide/Show) | `showCamera` | Toggle | Hide/Show stops preview work | B |
| Low Power Mode | 960×540@24, no local preview | 960 px, 1 sample/s | 960×540@24, no local preview, same sampling as web; applied live by restarting only the camera | U (rate), B |
| Camera choice | camera select | – | Back/front camera, applied by restarting the camera only | B |
| OCR / text recognition | backend PaddleOCR; memory | Not shown | OCR text, polygons and remembered text shown in Memory; answers cite memory | U (decoding) |
| Visual memory screen | MemoryView: signs, saved views, image with boxes/polygons, questions, search | Minimal list | `LiveMemoryView` with search, boxes/OCR polygons overlay, evidence details, Q&A history | U (decoding), B |
| Historical questions | `historicalFrame` | Picker | "Ask about this view" → historical mode; "Use current view" | U (API) |
| Current vs historical evidence | auto / historical | current/auto/historical picker | auto (web) or historical; provenance, evidence age and evidence thumbnail shown | U |
| Conversation history | last 6 turns | Last answer | Last 6 turns transcript | U |
| Memory citation, speech-model note | answer meta | – | Shown under the answer | B |
| Multilingual interface (en/fr/ar), RTL | i18n + appStrings | English UI | Full translation of interface, phases, notices, help; RTL for Arabic | U, UI |
| Language change during Live | POST `/language`, cancel old speech, "ready" in new language | Next session only | Same: confirmed by backend before commit | U |
| Screen-reader mode | `screenReader` pref | – | App voice silent; VoiceOver announcements | U |
| Accessibility | headings, live regions, focus | Labels, audits | Headings, combined status rows, announcements, Dynamic Type, minimum text size setting | UI (audits; see limitations) |
| Display: theme, text size, reduce motion | prefs | – | preferredColorScheme, minimum Dynamic Type, static orb | B |
| Keyboard shortcuts | Alt+A/S/R/M | – | Option-A/S/R/M (hardware keyboard) | B |
| Help | HelpView | Short sheet | Full help in en/fr/ar, adapted to iOS (permissions, pairing) | UI |
| Settings | SettingsView | Live Settings sheet | Language, speech, warnings, screen reader, display, camera, connection, privacy, developer tools (Ocean cards; radio choices like the web for language, direction, theme, text size and camera, so translated labels wrap at any text size instead of truncating in a segmented control) | UI |
| Diagnostics | diagnostics panel | Basic counts | Obstacle candidates and decisions, warning log, frame counts by quality, privacy, timings, phone workload, tilt, voice timing, models/power | UI (opens) |
| AI model readiness | `/runtime` every 15 s, battery notice | Polled | Every 15 s and after each answer; laptop-on-battery notice once | B |
| Connection recovery | 8 network retries every 2 s; 503 ×3; 429 drop; fatal 409/422 | Turned hands-free off | Web policy; listening continues as on the web (failed questions explained, never retried); phone-voice notices | U |
| Session expiry / replacement | renew while intent | Stop + consent | Replaced once automatically; repeated failure needs consent; grant 401 → re-pair | U, UI |
| Background / lock stops and deletes | visibilitychange | Done | Kept, with the web message | B |
| Stop Live deletes session; retry cleanup | DELETE + retry | Done | Kept; stop tone | U |
| Remove standalone Live Streaming screen | – | `CameraStreamingView` | Removed with its UI tests and launch scenario | B |

## Final verification (26 Nov 2026, simulator iPhone, iOS 27.2)

- iOS unit tests: 203/203 pass (fixtures; no real camera, network, speech or AI).
- iOS UI tests: 37/40 pass. The 3 failures are accessibility-audit findings (audits stay unfiltered):
  - `NativeUITests.testSettingsControlsAndArabicRightToLeftInterface` and
    `testMicrophoneSwitchBeforeAndDuringLive`: contrast on text that is scrolled under the system's floating
    tab bar at audit time ('Voice', 'Speaking rate', 'Latest warning'). The audit's element screenshots show
    the tab bar's own labels over blurred content, not app text. Also a "may be clipped at larger Dynamic
    Type sizes" finding on Arabic Help contents row 2, which a largest-size Arabic run shows wrapping fully
    (same structure as the eight rows not flagged).
  - `OpeningScreenUITests.testServerSettingsFailureAndCancellation` (legacy developer tools, unchanged):
    contrast on 'Cancel Connection Test'; it passed in the previous full run (flaky).
- Real audit findings fixed in this pass: segmented controls truncated translated labels ("Match my de…"),
  now radio choices; content faded under the status bar in developer tools (largest text), now clipped below it.
- Release build for generic iOS (unsigned) and the simulator test build succeed from a clean export of the
  commit candidates without `Signing.local.xcconfig`, models, data or virtual environments.
- Web from the same clean export: `npm ci`, typecheck, 127/127 tests, production build. Backend: 435 tests OK
  (19 skipped).

## Not at full parity (exact limitation)

- **VAD granularity.** 200 ms recorder metering instead of 20 ms Web Audio frames; no pre-roll is needed (the
  recording is already running). Thresholds still need tuning on a physical iPhone in quiet and noisy rooms.
- **Hardware-dependent behaviour is unverified.** No real iPhone ↔ real backend run: audibility of cues (including
  the cue played during recording), speech, Vision masking quality and motion following, tilt, OCR accuracy and
  Arabic speech remain to be checked with `docs/IOS_PHONE_PAIRING.md`.
- **Accessibility audit under system bars.** XCUITest audits SwiftUI scroll content that lies under the
  floating tab bar (or clipped behind the navigation bar) at its geometric position; the remaining audit
  findings above are of that kind and need a VoiceOver check on a physical iPhone, not a filter.
- **Platform differences without functional loss.** Keyboard shortcuts use Option instead of Alt; the screen is kept
  awake with the idle timer (no Wake Lock API); speech uses installed iOS voices, with the server's Piper voice only
  when no iOS voice exists for the language.
