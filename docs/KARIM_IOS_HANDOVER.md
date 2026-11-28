# Karim: iOS handover

Hi Karim. This file tells you exactly what to do to update, build and test the native iPhone app before the presentation. You don't need to read the research report for this.

## Decision

**Do you need to pull the latest code and rebuild/reinstall the native app? YES.**

Compared with your base commit `f9815593447f3e5b1eb456ca46e9a4f95fa19755` (`f981559`, 2026-11-26), **7 Swift source files and 3 test files changed**, all in one commit, `e218d71` (2026-11-27):

| File | What changed | Why |
|---|---|---|
| `App/NativeAPI.swift` | Sends `speech=natural` when you choose the laptop voice; reads the server's list of natural voices | Natural voice option |
| `App/NativeLiveModel.swift` | Re-arms the "pause" event when speech resumes (so `/prefetch` pins a fresh view); sends the question as soon as the recording file is finished; laptop-voice playback for answers, warnings and notices | Faster answers (replay: 1.97 s → 1.83 s median first sentence), web parity |
| `Live/LiveScreens.swift` | Settings: "Natural voice from the laptop" and a voice-quality hint | New option |
| `Live/LiveStrings.swift` | en/fr/ar strings for the new options | New option |
| `Live/SmoothPreview.swift` | The preview **blurs** faces (Apple Vision + server regions) instead of drawing grey boxes | Same look as the server's privacy blur |
| `Services/Audio/AnswerSpeechService.swift` | Ranks Apple voices Premium > Enhanced > Compact; never auto-picks Novelty, Eloquence or Personal Voice; keeps the audio session between streamed sentences | Natural device voice |
| `Services/Audio/AudioRecordingService.swift` | Audio-session lease: the session stays active for 0.4 s between sentences; the microphone or a warning tone can take it at once | No clipped sentences |
| Tests: `LiveParityTests.swift`, `NativeFlowTests.swift`, `AssistantQuestionTests.swift` | New cases for the above | — |

**Not changed:** the Xcode project file, `mobile/Configuration`, entitlements, Info.plist and packages. There are no new files and no Swift packages, so you have no settings to change.

**Everything since 2026-11-27 is backend or web only. It needs no extra rebuild, and your app gets it automatically from the laptop:**

| Improvement | Where | Your app |
|---|---|---|
| Image embeddings (search past views by appearance, CLIP) | Backend | Works through spoken questions ("Did I pass a red chair?"). The Memory-screen search buttons exist only in the web app. |
| Ordinary warnings held while you speak (`/prepare` marks your turn) | Backend | Works: your app already calls `/prepare` at speech start |
| Historical questions from minutes earlier ("two minutes ago", "قبل دقيقتين") | Backend | Works |
| Signs stored silently, fewer repeated warnings | Backend | Works |
| Language fix for French questions ("Qu'est-ce que j'ai vu…") | Backend | Works |
| Microphone watchdog and automatic restart; no auto-pause after failures | **Web only** | **Not in your app.** The native app still pauses automatic listening after 3 failed questions (see "Known native gaps") |

**Your last verification (2026-11-26, simulator, before `e218d71`):**
- unit tests 203/203; UI tests 37/40 (3 accessibility-audit findings under the floating tab bar);
- unsigned Release build succeeded.

The new commit has not been built by anyone yet.

## 1. Update your code (safe Git commands)

Repository: `https://github.com/Ahmadhammoud5/WorldOutLoud` (private).
Branch: **`feature/ios-privacy-voice-performance`**.

Commits:
- latest native code: `e218d71`;
- latest application code: `d48f3e1`;
- use the head of the branch.

```sh
cd path/to/WorldOutLoud
git status                                  # see if you have local changes

# If you have uncommitted work, keep it safely (choose ONE):
git stash push -u -m "karim-before-handover"         # restore later with: git stash pop
#   or: git switch -c karim/local-wip && git add -A && git commit -m "wip"

git fetch origin
git switch feature/ios-privacy-voice-performance      # first time: git switch -c feature/ios-privacy-voice-performance --track origin/feature/ios-privacy-voice-performance
git pull --ff-only
git log -1 --oneline                                   # should match the branch head on GitHub
```

- **No merge is needed** to test. Build this branch as it is.
- Never use `git reset --hard`, `git clean` or `git push --force` for this.
- **Your Ocean redesign** (`origin/feature/karim-ios-ocean-frontend`, commit `3bb0ce1`) is **not part of this branch**:
  - it is based on an older commit (`8c48730`, 2026-11-13), from before the native Live shell;
  - a test merge conflicts in 5 files: `project.pbxproj`, `CameraView.swift`, `OpeningScreen.swift`, `OpeningScreenUITests.swift`, and `CameraStreamingView.swift` (which was deleted on this branch);
  - do not merge it into the presentation build without agreeing it with Ahmad first.

## 2. The backend runs on the Windows laptop

- All AI runs on Ahmad's Windows laptop: Qwen3-VL (Ollama), Whisper, YOLO, OCR, Kokoro/Piper and PostgreSQL.
- **You need no models on your Mac or your iPhone. Do not download any.**
- Your Mac is only needed to build the app with Xcode.

**On the laptop (Ahmad):**
1. Ollama and PostgreSQL are running.
2. Run from the repository root:

   ```powershell
   .\start-worldoutloud.ps1 -Lan
   ```

3. The launcher prints three things:
   - the address for phones: `https://<laptop-ip>:8443/dashboard/`;
   - the certificate link: `https://<laptop-ip>:8443/local/ca.crt`;
   - a **6-digit pairing code** (single use, valid 15 minutes; a new one is under Settings › Use your phone on the laptop).
4. The laptop's IP address can change when the Wi-Fi changes. Always use the address the launcher prints that day. Use `-LanIp <address>` only if the automatic choice is wrong.

**Network rules:**
- The phone and the laptop must be on the **same private Wi-Fi**. Guest networks with client isolation do not work.
- The laptop accepts only the exact printed HTTPS origin, from private addresses.
- Windows must treat the Wi-Fi network as **Private** (the launcher never changes a Public profile).

**Trust the certificate on the iPhone (first time, or if the laptop's certificate authority changed):**
1. In Safari open `https://<laptop-ip>:8443/local/ca.crt` and allow the profile download.
2. Settings › General › VPN & Device Management › *mkcert …* › **Install**.
3. Settings › General › About › **Certificate Trust Settings** › turn on full trust for the mkcert certificate.
4. Never disable TLS or App Transport Security, and never accept an untrusted certificate in code.

**Alternative:** running the backend on your Mac instead is possible, but it is not needed for the presentation:
- Mac setup: [MAC_M4_SETUP_KARIM.md](MAC_M4_SETUP_KARIM.md).
- Mac launcher and native pairing steps: [IOS_PHONE_PAIRING.md](IOS_PHONE_PAIRING.md), `tools/start_native_mac.py`.

## 3. Build and install with Xcode

1. Open the project:

   ```sh
   open mobile/WorldOutLoud.xcodeproj
   ```

   It is a project, not a workspace, and has no Swift packages to resolve.
2. Choose the shared scheme **WorldOutLoud** (targets: WorldOutLoud, WorldOutLoudTests, WorldOutLoudUITests; iOS 18, Swift 6).
3. **Signing:** create the ignored file `mobile/Configuration/Signing.local.xcconfig` once, with one line:

   ```
   DEVELOPMENT_TEAM = <your team ID>
   ```

   The tracked `Signing.xcconfig` includes it, and signing is Automatic. Never put the team ID in `project.pbxproj`.
4. Connect and unlock your iPhone, and trust the Mac. Enable **Developer Mode** if Xcode asks.
5. Select the iPhone as the run destination. In the scheme's Run arguments, make sure the test launch flags (`--tts-diagnostics`, `--native-live-test`, streaming/snapshot test flags) are **off**.
6. Optional but useful: run the tests with **⌘U** on the Simulator. New tests were added in `e218d71` and have not been run by anyone yet.
7. Build and install with **⌘R**. If iOS asks, trust your developer profile in Settings › General › VPN & Device Management.

## 4. Pair and start on the iPhone

1. On **Home**, enter only the printed origin with its port, for example `https://192.168.x.x:8443`. Do not add `/dashboard/`.
2. Tap **Test Connection**. This checks that the server is reachable, not that the models are ready.
3. Enter the 6-digit code from the laptop, then **Pair**.
4. **Settings: turn on "Detect my spoken language automatically".** It is **off by default**. When it is off, every question is treated as the interface language, so switching languages will not work.
5. Optional: Settings › Voice › **Natural voice from the laptop** (Kokoro for English and French; Arabic uses Apple's voice).
6. Accept consent, keep **Microphone on**, tap **Start Camera**, and allow Camera, Microphone and Local Network.
7. Wait for "I'm listening", then speak naturally. No buttons are needed.

## 5. Physical test checklist

Test in a safe, controlled room: furniture only, no stairs, someone sighted next to you. Only test with people who agree to be filmed. Faces are blurred, but they still reach the laptop.

- [ ] App launches; Home shows the server field
- [ ] Secure pairing works with the code (no certificate warning)
- [ ] Live camera starts; the preview appears
- [ ] Face privacy: faces in the preview are **blurred** (not grey boxes); note any fan or round object that gets blurred
- [ ] Continuous listening: "I'm listening", then a question is sent automatically after you stop speaking
- [ ] The answer is spoken, then it returns to listening by itself
- [ ] 10 questions in a row without touching the screen
- [ ] Microphone recovery: lock and unlock the phone, or take a call, then check that it listens again (report whether it says "listening paused")
- [ ] English: "What is in front of me?"
- [ ] French: « Qu'est-ce qu'il y a devant moi ? »
- [ ] Lebanese Arabic: «شو في قدامي؟»
- [ ] Language switching in the same session (EN → FR → AR → EN) with automatic detection **on**
- [ ] Natural laptop voice plays for English and French; Arabic uses Apple's voice
- [ ] No ordinary warning interrupts you while you speak; the answer comes first
- [ ] An obstacle in your way is announced once, not repeated while it stays still
- [ ] Walking slowly towards a chair still gives "getting closer" (urgent priority)
- [ ] Signs are not read aloud unless you ask about them
- [ ] Current questions: "What colour is it?", "Is there a chair?"
- [ ] Historical sign question: show a door sign, wait 1–2 minutes, then ask «شو كان مكتوب عالباب؟» or "What was written on the door?"
- [ ] Historical object question: "Did I pass a chair two minutes ago?"
- [ ] Appearance memory: "Did I pass a red chair?" (answered from a stored view, or "I don't have a saved view that clearly shows that")
- [ ] Network loss: turn Wi-Fi off for 10 s, then on; note what the app says and whether it recovers
- [ ] Stop Live: the session is deleted; starting again needs consent again
- [ ] Diagnostics: note the "first sentence" time for a few questions

Write down what passed and failed, with the time and what you heard. Only a test on your iPhone proves these. Everything above has so far been checked only on the laptop with simulated input and synthetic voices.

## 6. Known native gaps (proposed, not applied)

These are proposals, not applied. Ahmad will not change your Swift code without your agreement.

1. **Auto-pause after 3 failed questions** (`NativeLiveModel.swift`, `questionFailures >= 3`). The web app removed this on 2026-11-28 because it made listening stop.
   - Proposed: keep listening and only say the failure.
   - The web watchdog that restarts a muted, ended or suspended microphone (at most 3 times a minute) has no native equivalent yet.
2. **Blur fade:** `SmoothPreview.swift` has `blurFeather = 0.15`, while the backend and web use 0.05. Proposed: `0.15` → `0.05`.
3. **Laptop clip dropped when the audio session is busy:** if the laptop WAV cannot play, speak the same words with Apple's voice.
4. **No Memory-screen appearance search** in the native app (web only). Spoken appearance questions work.

## 7. Your final actions before the presentation

1. Pull the branch and build it (§1, §3). Tell Ahmad if it does not compile with your Xcode.
2. Run the XCTest suite once and report the result.
3. Pair with the laptop and go through the checklist (§5). Send the results to Ahmad.
4. Decide with Ahmad whether to apply the native gaps in §6 (one-line and small changes) and whether the Ocean redesign goes into the presentation build.
5. Confirm, for the report, why PaddleOCR **PP-OCRv5 mobile** was chosen instead of the PP-OCRv6 Small/Medium in our original notes.
6. Prepare to explain your parts in the oral questions: the native app (capture, audio session, pairing, TLS trust), the PaddleOCR pipeline and its Arabic results, and the dashboard (see [PRESENTATION_DEFENSE_GUIDE.md](PRESENTATION_DEFENSE_GUIDE.md)).
