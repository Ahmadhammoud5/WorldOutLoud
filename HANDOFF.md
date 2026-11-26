# HANDOFF — feature/karim-ios-full-system-pairing

Worktree `WorldOutLoud-iOS-FullSystem` (a git worktree of this repository), base `9ff39c0`. Everything is
uncommitted by request; nothing pushed. Full detail: `IOS_FULL_SYSTEM_INTEGRATION_REPORT.md`;
operator steps: `docs/IOS_PHONE_PAIRING.md`; API: `docs/IOS_API_INVENTORY.md`.

## Done

1. Native pairing/Live (Codex): `/native/*` adapter, in-RAM bearer grants, consent,
   bounded JPEG pump, fail-closed server preview, stream-backed questions, TTS, settings,
   diagnostics, lifecycle cleanup. Reviewed: no TLS override, no credential persistence,
   browser Origin/CSRF untouched, native tokens unusable as browser cookies.
2. Fix: a 401 on session start (backend restart/expired grant) now leads to re-pairing
   with the camera stopped (`NativeLiveModel.start`), plus regression test.
3. UI test harness: audits wait for scroll/transition to settle (same unfiltered audit);
   consent switch tapped on its switch; Home scroll helper keeps targets above the dock.
4. Automatic conversation is the native default (no Record/Stop/Send): `driveHandsFree()`
   + pure `NativeVoiceActivity` ported from the web VAD. Manual path = Live Settings fallback.
5. Microphone ON/OFF on native and web; camera-only Live; microphone permission only
   for voice; denial no longer blocks Live. No backend change was needed.
6. Device signing: ignored `mobile/Configuration/Signing.local.xcconfig` copied from the
   main worktree (personal team; never commit).

## Verification (this session)

- Web: 127/127 vitest (5 new microphone-switch tests), typecheck and production build OK.
- iOS unit: 171/171 (14 new: conversation, microphone switch, camera-only, denial, VAD).
- iOS native UI: 7/7, including microphone switch before/during Live with an audit.
- Full iOS UI regression and Release device build: see the report's Verification section.
- Backend: unchanged this session; not rerun (Codex: native 8/8; full 426 pass, 7
  pre-existing privacy-fixture failures).
- Physical iPhone: NOT tested. Xcode lists the iPhone 15 Pro as "unavailable".

## Remaining

- Physical acceptance (checklist in `docs/IOS_PHONE_PAIRING.md`), including VAD tuning
  in quiet and noisy rooms and the web microphone switch on Safari.
- Legacy-screen contrast audits on iOS 27.2 simulator: 'Hello!' (fully visible, ~15:1
  visually) and buttons occluded by the bottom dock/pinned bars ('Send to AI',
  'Test Connection') are flagged; one is flaky. Not filtered or disabled.
- Web-only features not on native: proactive spoken obstacle warnings, earcons, smooth
  on-device preview, streamed sentence speech, Piper voices, translated UI.
- Do not run two backends on the same PostgreSQL database. At the final audit the backend on
  port 8443 was running from this worktree (native-compatible launcher) and was left running.

## Session 26 Nov 2026 — full web-to-iOS parity

Matrix, verification and remaining limits: `docs/IOS_WEB_PARITY.md`. Still uncommitted by request.

- App root is now `LiveAppShell` (Home, Voice, Memory, Help, Settings; header pill + Stop Live). The legacy
  snapshot/voice/server tools moved to Settings › Developer tools (`OpeningScreen(onClose:)`).
- Removed the standalone Live Streaming screen (`CameraStreamingView`, `StreamingTestScenario`,
  `StreamingUITests`; backups of the removed files are in the session scratchpad only). `CameraStreamingModel`,
  `FrameStreamingTransport` and their unit tests remain (transport boundary).
- New `mobile/WorldOutLoud/Live/`: strings (en/fr/ar + help), SpeechArbiter/LimitedNotice/rules ports,
  preferences, audio cues, CoreMotion tilt, Vision smooth preview, Memory/Help/Settings/Diagnostics screens.
- `NativeAPI`: lenient full acknowledgment/answer models, NDJSON streaming, prepare/prefetch, language,
  frames/events/questions/image, Piper fallback. `NativeLiveModel` rewritten around the arbiter.
- Behaviour changes vs. the previous handoff (all web parity): an expired session is replaced once
  automatically; listening continues while offline (failed questions are explained, never retried) instead of
  hands-free being switched off; the recorder uses a play-and-record session so the warning cue sounds while
  the user speaks; the smooth preview follows camera motion and shows a mosaic on a scene cut.
- Settings is now built from Ocean cards (the system Form failed the accessibility audit).
- Backend and web code unchanged in this session.

## Final pre-push audit (26 Nov 2026)

- Signing: `DEVELOPMENT_TEAM` removed from `project.pbxproj`; device signing comes only from the ignored
  `mobile/Configuration/Signing.local.xcconfig` (included by the tracked `Signing.xcconfig`; documented in
  `mobile/README.md`). Personal absolute paths removed from the docs; `tools/start_native_mac.py` now defaults to
  sibling folders and accepts `--installation`/`WOL_INSTALLATION` and `--ocr-python`/`WOL_OCR_PYTHON`.
- Accessibility fixes: radio choices replace segmented controls (truncated translated labels); Live tabs and
  developer tools start their scroll view below the top bar; Help cards have ids distinct from the contents rows;
  the Settings audit runs at the settled top of Settings.
- Results: iOS unit 203/203; iOS UI 37/40 (3 audit failures, all detailed in `docs/IOS_WEB_PARITY.md`, Final
  verification); backend 435 OK; web 127/127 + typecheck + build; unsigned Release build OK. A clean export of
  the commit candidates (no ignored files) builds and tests the same way.
- Physical iPhone + real backend acceptance is still not done (`docs/IOS_PHONE_PAIRING.md` checklist).
