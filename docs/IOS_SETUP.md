# Native iOS app: build, install, connect and test

**Overview:**
- The native app is in `mobile/` (SwiftUI, iOS 18, Swift 6).
- It runs **no AI model**: everything runs on the backend computer ([SETUP.md](SETUP.md)). Nothing needs to be downloaded onto the iPhone.
- Build it from branch **`main`** (final release) or **`develop`**.
- **Rebuild:** the last device build (26 Nov) predates the final native code (`e218d71`, 27 Nov: laptop natural voice, Apple voice ranking, blurred preview, faster sending), so a rebuild is required. Later changes were backend and web only; the app receives them automatically.

## 1. Build and install with Xcode

1. Open the project. It's a project, not a workspace, and has no Swift packages to restore:

   ```bash
   open mobile/WorldOutLoud.xcodeproj
   ```

2. Choose the shared scheme **WorldOutLoud** (targets: WorldOutLoud, WorldOutLoudTests, WorldOutLoudUITests).
3. **Signing, once:** create the ignored file `mobile/Configuration/Signing.local.xcconfig` containing one line:

   ```
   DEVELOPMENT_TEAM = <your Apple team ID>
   ```

   The tracked `Signing.xcconfig` includes it, and signing is Automatic. Never put the team ID in `project.pbxproj`.
4. Connect and unlock the iPhone and trust the Mac. Enable **Developer Mode** if Xcode asks.
5. Select the iPhone as the run destination. In the scheme's Run arguments, make sure the test flags (`--tts-diagnostics`, `--native-live-test`, streaming/snapshot test flags) are **off**.
6. **Optional:** run the tests on a Simulator with **⌘U**.
7. Build and install with **⌘R**. If iOS asks, trust the developer profile in Settings › General › VPN & Device Management.

## 2. Trust the backend's HTTPS certificate (first time, or after the CA changes)

1. Start the backend in LAN mode ([SETUP.md](SETUP.md) §5). It prints `https://<ip>:8443/dashboard/`, `https://<ip>:8443/local/ca.crt` and a pairing code.
2. On the iPhone, in Safari, open `https://<ip>:8443/local/ca.crt` and allow the profile download.
3. Settings › General › VPN & Device Management › *mkcert…* › **Install**.
4. Settings › General › About › **Certificate Trust Settings** › turn on full trust for the mkcert certificate.

Never disable TLS or App Transport Security, and never accept an untrusted certificate in code.

## 3. Pair and start

1. iPhone and backend computer on the **same private Wi-Fi**.
2. On **Home**, enter the origin printed by the backend, with its port, for example `https://192.168.1.20:8443`. Do not add `/dashboard/`.
3. Tap **Test Connection**. This checks that the server is reachable.
4. Enter the 6-digit pairing code, then **Pair**. The code is single use and valid 15 minutes; a new one is on the dashboard under Settings › *Use your phone on the laptop*. Pairing ends when the backend restarts.
5. **Settings › "Detect my spoken language automatically": turn it on.** It is off by default, and language switching needs it.
6. Optional: Settings › Voice › **Natural voice from the laptop**. Kokoro speaks English and French; Arabic uses Apple's voice.
7. Accept consent, keep **Microphone on**, tap **Start Camera**, and allow **Camera**, **Microphone** and **Local Network** when iOS asks. To change them later: Settings › WorldOutLoud.
8. Wait for "I'm listening", then speak. No buttons are needed.

## 4. Test checklist

Test in a safe room: furniture only, no stairs, a sighted person nearby. Only film people who agree.

- [ ] Pairing works without a certificate warning; the live camera preview appears with **blurred** faces
- [ ] Continuous listening: questions are sent automatically after you stop speaking; answers are spoken; listening resumes by itself
- [ ] English: "What is in front of me?"; French: « Qu'est-ce qu'il y a devant moi ? »; switch EN → FR → EN with automatic detection on
- [ ] Sign reading: "What does this sign say?" with a printed sign
- [ ] Historical memory: show a sign or a chair, look away for a minute, then ask "What was written on the door?" or "Did I see a chair a minute ago?"
- [ ] Voice playback: natural laptop voice (en/fr) or Apple voice
- [ ] Obstacle warning: move slowly towards a chair; it is announced once, and ordinary warnings wait while you speak
- [ ] Stop Live deletes the session

## 5. Known differences from the web app

- **No Memory-screen appearance-search buttons:** spoken appearance questions work.
- **No automatic microphone watchdog:** listening pauses after 3 failed questions in a row.
- **Not yet built:** the latest native code (`e218d71`) has not been built or tested by anyone yet. The last verified build (26 Nov, Simulator) passed 203/203 unit tests and 37/40 UI tests.

Developer reference: `mobile/README.md` and `mobile/XCODE_TESTING_GUIDE.md`.
