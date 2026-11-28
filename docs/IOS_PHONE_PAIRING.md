# Native iPhone pairing and Live Assistant

This is a native SwiftUI client, not a WebView. Run the backend from the new
feature worktree because older servers do not have `/native/pair`. Existing
Safari pairing remains supported. Physical native acceptance is still pending.

## Start the backend on this Mac

Keep the existing PostgreSQL 17 and Ollama services running. Do not launch a
second backend against the same observation database. The currently working web
server is intentionally left untouched by this implementation.

From Terminal, in this checkout. `WOL_INSTALLATION` is an already provisioned
checkout (its ignored `.env`, `.venv`, `models/`, `yolo26n.pt`, `data/tls/` and
`data/runtime/detection/`; see the root README). It defaults to a sibling folder
named `WorldOutLoud-Integration-New`. The separate PaddleOCR interpreter defaults
to `$WOL_INSTALLATION/.venv-ocr`, then `../WorldOutLoud/.venv-ocr`; override it with
`--ocr-python` or `WOL_OCR_PYTHON`.

```sh
cd path/to/this/checkout
export WOL_INSTALLATION=../WorldOutLoud-Integration-New   # adjust to your provisioned checkout
"$WOL_INSTALLATION/.venv/bin/python" tools/start_native_mac.py --check
```

The check reuses `$WOL_INSTALLATION/.env`, existing detector packages,
`models`, YOLO weights, the separate `.venv-ocr`, and TLS/browser assets. It does
not install packages or download models. It prepares ignored resource links and
copies; no original resources are changed. It uses CPU Whisper Base, with Base
also selected for Arabic, and the existing Ollama Qwen tag.

Before switching the running server, stop it with **Ctrl+C in its existing
Terminal**. Finish/stop any consenting Safari demo first. Only one backend may
use the shared PostgreSQL database at a time; both default to port 8443 and the
new launcher refuses to start while that port is occupied. Confirm the old server
has exited (this must print nothing):

```sh
lsof -nP -iTCP:8443 -sTCP:LISTEN
```

If it still lists a Python `tools.local_app` process, check its directory with
`lsof -a -p <PID> -d cwd`; if that is `WorldOutLoud-Integration-New`, return to its
Terminal and press Ctrl+C again. Do not kill unrelated processes. Then start the
native-compatible backend (pass the same Wi-Fi address the old server used):

```sh
cd path/to/this/checkout
"$WOL_INSTALLATION/.venv/bin/python" tools/start_native_mac.py \
  --lan-ip "$(ipconfig getifaddr en0)"
```

To return to the previous web-only server, press Ctrl+C here, confirm port 8443
is free with the same `lsof` command, and relaunch it the way you normally do from
`$WOL_INSTALLATION`. Pairing grants never survive a restart.

The script refuses an occupied backend port. It creates a fresh in-memory operator
key, loads private PostgreSQL settings without printing them, and calls the
cross-platform launcher with LAN mode, one worker, direct TLS and access logs off.
It opens the Mac dashboard. The terminal displays the enabled LAN address and
single-use pairing code. Do not capture that terminal in logs or shared screenshots.
The server uses the existing 15-minute demo retention policy.

If automatic interface selection is wrong, specify the private IPv4 of the active
Wi-Fi interface (not the phone's address):

```sh
"$WOL_INSTALLATION/.venv/bin/python" tools/start_native_mac.py \
  --lan-ip "$(ipconfig getifaddr en0)"
```

Use the default command when Wi-Fi is not `en0`. `--installation /path/to/existing`
selects a different compatible provisioned checkout. Never expose PostgreSQL or
Ollama to the LAN. Use a consenting private network and allow only the required
backend connection through the Mac firewall.

`mkcert` reuses the trusted Mac CA and issues a matching LAN leaf certificate when
needed. The iPhone already trusts this Mac's CA; if the CA changes, install only
its public root certificate and enable full trust in iOS Settings. Never copy the
CA private key. A certificate must match the exact address in the app. The current
backend accepts its configured private IPv4 origin. For a stable native-only
Bonjour alias, launch with `--lan-hostname "$(scutil --get LocalHostName).local"`.
The launcher includes this exact name in the TLS certificate; browser pairing
continues to use the printed IPv4 origin. A hostname must resolve on your Wi-Fi;
entering an arbitrary alias in the app does not enable it on the server.

## Open and install the native app

```sh
open mobile/WorldOutLoud.xcodeproj   # from this checkout
```

1. Choose the shared **WorldOutLoud** scheme.
2. Connect/unlock the iPhone 15 Pro and trust the Mac. Enable Developer Mode if
   Xcode requests it.
3. Select the iPhone as the run destination. Under target **Signing & Capabilities**,
   automatic signing uses the team from the ignored
   `mobile/Configuration/Signing.local.xcconfig` (create it once with the single line
   `DEVELOPMENT_TEAM = <your team ID>`; it is included by the tracked
   `Signing.xcconfig`). Never put the team ID in `project.pbxproj`. Without the file
   the project still builds for the Simulator and unsigned Release.
4. Ensure scheme launch diagnostics (`--tts-diagnostics`, `--native-live-test`,
   streaming/snapshot test flags) are disabled for device use.
5. Run with Command-R. Trust your developer profile in iOS Settings if requested.

The unsigned Release hardware build confirms compilation, not installation or
physical-device behavior. No device deployment/acceptance success is implied.

## Pair and start

1. Put the Mac and iPhone on the same private Wi-Fi.
2. The app opens on **Home** (tabs: Home, Voice, Memory, Help, Settings). Everything below happens on Home.
3. Enter only the printed HTTPS origin, including port. Do not append `/dashboard/`.
4. Tap **Test Connection**. Reachability is HTTP liveness, not model readiness.
5. Enter the six-digit code shown on the Mac, then **Pair**.
6. Review and enable consent. Choose the language on Home or in Settings (one language drives the interface,
   OCR/session, warnings and notices; Settings › Detect my spoken language lets Whisper detect speech).
   Leave **Microphone on** for voice, or switch it off to start camera-only (microphone permission is then
   not requested). Tap **Start Camera**.
7. Allow Local Network and camera access, and microphone access if asked. A denied
   microphone does not block Live: the camera streams and the status explains how
   to enable it. No camera frames are sent before explicit Start and consent.
8. Wait for acknowledgments and recent evidence. The visible preview contains only
   server privacy-processed JPEGs; failed/missing/stale previews are hidden.
9. The app says "I'm listening. Ask me anything." Then just speak — no buttons.
   After about one second of silence the question is sent against selected stream
   evidence (never a substituted snapshot), the answer is shown and spoken, and
   listening resumes. The microphone is paused while answers play and while the
   question is processed. Current, automatic memory and explicitly selected historical
   modes are supported; historical frame choices appear after **Refresh Memory**.
10. **Microphone on/off** (top of the Live screen and in Live Settings) releases the
    microphone immediately and discards an unfinished question; the camera, preview
    and session continue. Turning it back on resumes listening on the same session.
    It does not mute answers — use **Stop Speaking** or Live Settings for speech.
11. Native Apple speech plays answers automatically. Replay/Stop, language, installed
    system voice and speech rate are in Live Settings. For noisy rooms, Live Settings
    → **Automatic conversation** off gives the manual Record/Stop/Send fallback.
12. **Stop Live** stops capture/requests/speech and requests server deletion. It
    clears consent and local evidence. Start again explicitly for a fresh session.
    **Disconnect Device** also revokes the native pairing grant.

Backgrounding/locking or leaving Live stops capture and requests deletion. If
network loss prevents deletion, the UI states that cleanup is unconfirmed and
provides **Retry Session Cleanup**. Server expiry remains the bound; immediate
remote deletion cannot be promised while offline. No background capture is used.

## Troubleshooting

| Symptom | Action |
|---|---|
| Health works but native pairing is 404 | Run this feature worktree's backend; the working older web server does not have the native adapter. |
| Pairing 403 | Use the exact printed private IPv4 HTTPS origin; do not spoof Origin or Sec-Fetch headers. |
| Wrong/used/expired code | Obtain a fresh code in Mac dashboard Settings → Use your phone. Codes last 15 minutes and work once across browser/native clients. |
| Pairing 429 | Wait 30 seconds after five wrong attempts and get the replacement code. Four grants maximum; explicitly disconnect unused native devices or restart the backend when appropriate. |
| TLS failure | Check matching SAN/IP and trusted root CA. Never disable TLS/ATS or accept arbitrary certificates. |
| Cannot reach Mac | Check Wi-Fi client isolation, current IP, Local Network permission and Mac firewall. |
| Permission denied | iPhone Settings → WorldOutLoud → Camera/Microphone/Local Network. Camera denial blocks Live; microphone denial only disables voice — after enabling it, turn the microphone off and on. |
| Never hears me / triggers on noise | Speak after "I'm listening"; stay quiet for the first second while it measures room noise. In loud rooms use the manual fallback. Short sounds under 0.4 s are ignored and never uploaded. |
| "Automatic listening paused" | Three failed questions or microphone interruptions in a row. Check the backend, then turn the microphone off and on. |
| Preview hidden | Wait for a fresh server-redacted acknowledgment; inspect privacy status. No raw fallback is available. |
| No fresh evidence / 404 | Hold a controlled scene steady and wait for processing. For historical mode, choose an actual stored frame. |
| 422 on a question | Record again with the correct speech language; silence/invalid audio is not retried. |
| 503 / 504 | Check Ollama/Qwen, Whisper and backend diagnostics. Liveness alone does not establish readiness. |
| No speech | Check volume/output and installed en/fr/ar system voices. Read the visible answer if the selected voice is unavailable. |
| Restart/session expired | Consent again for a fresh session; if the pairing grant expired or backend restarted, obtain a new code and re-pair. |

## Controlled physical-device acceptance checklist

Use consented indoor scenes and non-sensitive objects. Do not test real-world
navigation or safety-critical decisions.

- [ ] Launch the new backend in LAN mode; obtain a fresh six-digit code.
- [ ] Install/launch the native app on iPhone 15 Pro.
- [ ] Enter the printed address, verify TLS and Test Connection.
- [ ] Pair once; verify reused, wrong and expired codes fail and lockout is clear.
- [ ] Grant explicit consent and camera/microphone/Local Network permissions.
- [ ] Start Live; verify protected preview and increasing acknowledgments.
- [ ] Rotate the phone; verify upright server preview, timestamps and no upload backlog.
- [ ] Ask a visual question; verify Whisper text, grounded Qwen answer and provenance.
- [ ] Verify native TTS, Replay, Stop, rate and installed language voices.
- [ ] Speak naturally without touching Record/Send; verify automatic transcription, answer and speech.
- [ ] Verify listening resumes after each spoken answer and the app never answers its own speech.
- [ ] Turn the microphone off: status says off, iOS's orange microphone dot disappears, acknowledgments keep rising.
- [ ] Turn it on: hands-free resumes without re-pairing or a new session; talk-over during an answer is not sent.
- [ ] Start Live with the microphone off (camera-only); then deny microphone access and verify Live still starts.
- [ ] Check the manual fallback (Settings → Hands-free listening off).
- [ ] Repeat microphone on/off, automatic questions and Stop on the web Live Assistant (Safari/Chrome).
- [ ] Test printed English OCR, French and Arabic separately; record actual results.
- [ ] Verify real face masking with consenting participants; hide preview on failure.
- [ ] Refresh memory and ask an explicit historical question; distinguish it from current evidence.
- [ ] Test low-power mode, JPEG settings, preview visibility, VoiceOver and largest Dynamic Type.
- [ ] Interrupt Wi-Fi; check bounded reconnect, stale-preview hiding and no question retry.
- [ ] Restart backend; verify authorization expiry and re-pairing.
- [ ] Stop, leave Live, background and lock; verify capture stops and deletion/retry state.
- [ ] Verify session expiration, disconnection, temporary-audio cleanup and Safari regression.

Successful simulator fixtures are not physical sensor, model accuracy or native
phone-to-Mac acceptance evidence.

## Full web parity build (26 November 2026)

The native app now mirrors the web Live Assistant: proactive spoken obstacle warnings with tones and vibration,
one-voice-at-a-time priorities, sentence-by-sentence answers, limited-view notices, device tilt, camera
direction, smooth on-device privacy preview, visual memory screen, Help, full Settings, Diagnostics and an
English/French/Arabic interface. See `docs/IOS_WEB_PARITY.md` (archived: `git show f981559:docs/IOS_WEB_PARITY.md`) for the matrix, verification and remaining limits.
Additional physical checks:

- [ ] Point the back camera at a chair in your path: tone, vibration and spoken warning; a warning waits while you ask.
- [ ] Ask a long question: the first sentence is spoken before the whole answer arrives.
- [ ] Cover the lens: "It's too dark…" after about 3 s, "I can see again" after uncovering.
- [ ] Turn off Wi-Fi: the phone says the connection is lost; turning it on says it is connected again.
- [ ] Switch to Français/العربية during Live: the interface changes and "I'm listening" is said in the new language.
- [ ] Check the smooth preview masks faces of consenting participants; with Low Power Mode only server images show.
- [ ] Memory tab: remembered text, saved views with boxes, "Ask about this view", then "Use current view".
