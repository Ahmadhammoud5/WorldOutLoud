# iOS update guide for Karim (branch `feature/ios-privacy-voice-performance`)

Date: 2026-11-27. Written on the Windows laptop. **None of the Swift changes below
has been compiled or run.** There is no Xcode on that machine. The backend, web and
Python tests pass there; the Swift tests (XCTest) have not been run.

## Short answer

**Does Karim need to pull, rebuild and reinstall the native app? YES.**

- Seven Swift source files and three XCTest files changed after Karim's commit
  `f981559` (`origin/feature/karim-ios-full-system-pairing`). The changes are listed below.
- Your **current installed app keeps working** with the updated laptop backend. Every
  API change is additive; the "Compatibility" section below explains why. You do not
  need to rebuild just to keep the app running.
- You **do** need to rebuild to get the native features: the laptop natural voice
  option, better Apple voice choice, the blurred iPhone preview, faster
  question sending and gap-free streamed sentences.
- **What is still uncertain:**
  - whether the branch compiles with Swift 6 / iOS 18 in your Xcode;
  - whether the new XCTest cases pass;
  - how the new audio behaves on the iPhone 15 Pro.

  Only a build and a device test on your Mac can confirm these.

## What changed, by layer

| Component | Changed? | Description | Requires iOS rebuild? |
|---|---|---|---|
| Face privacy, backend (YuNet + pose + object/animal veto, `POSE_ALONE`) | Yes | Fewer false masks on fans, pets and round objects. Server images are blurred, not grey. | **No**: the server does it for every client |
| Blur inside the **iPhone preview** (`SmoothPreview.swift`) | Yes (Swift) | The on-device preview blurs Apple Vision faces and server regions instead of drawing grey boxes | **Yes** |
| Natural voice (Kokoro on the laptop: English, French) | Backend + Swift | New Settings choice "Natural voice from the laptop". Answers, warnings and notices are fetched as WAV from the laptop. If a warning's clip is not ready within 6 s, Apple's voice speaks it. | **Yes** to see the option. Without it the old app keeps using Apple voices or Piper |
| Apple voice selection (`AnswerSpeechService.swift`, `LiveScreens.swift`) | Yes (Swift) | Ranks Premium > Enhanced > Compact; never auto-picks Novelty, Eloquence or Personal Voice; prefers your region; keeps the audio session between streamed sentences | **Yes** |
| Audio session lease (`AudioRecordingService.swift`) | Yes (Swift) | `linger`/`owns`: the session stays active 0.4 s between sentences, and the microphone or a warning tone can take it at once | **Yes** |
| Pause detection and question sending (`NativeLiveModel.swift`) | Yes (Swift) | The "pause" event is re-armed when speech resumes (web parity), so `/prefetch` pins a fresh view. The question is sent as soon as the recorder file is finished. Measured on a replay of the app's requests: median first sentence 1.97 s → 1.83 s; pre-encoded view used 15/22 → 33/33 (`PERFORMANCE.md` §10) | **Yes** |
| Strings (`LiveStrings.swift`) | Yes (Swift) | en/fr/ar labels for the new voice option and the voice-quality hint | **Yes** |
| Automatic language (en/fr/ar only, Lebanese, mixed questions) | Backend | `choose_language`; warnings follow the last clearly established language | **No** |
| Repeated warnings, "getting closer" escalation | Backend | Same object and direction not repeated within 20 s; escalations kept | **No** |
| Walking questions ("what's in my way?") | Backend | Intent rules plus tracker `mention` | **No** |
| Phone/laptop clock difference | Backend | First frame measures the offset (up to 600 s) instead of rejecting frames with 422 | **No** |
| Warning interruption policy, audio fallback (Safari) | React only | `warningPolicy.ts`, `audioOutput.ts` | **No**: web app only |
| Pairing, authentication, HTTPS, grants | **Unchanged** | `backend/integration/native.py`, `local.py`, pairing and grant code untouched since `f981559` | No |
| Xcode project, entitlements, Info.plist, packages | **Unchanged** | `project.pbxproj` and `mobile/Configuration` have no diff; no new files and no Swift packages | No settings to change |

### Compatibility: why the old app still works

| Contract | Change | Effect on the old app |
|---|---|---|
| `GET /sessions/{id}` status | Adds `speech_natural_voices` | Ignored: Swift `Decodable` skips unknown keys |
| Streamed `/assistant/ask` | Accepts `speech=natural` in addition to `local` / `piper` | The old app never sends it |
| `POST /sessions/{id}/speech` | Optional `voice: "piper" \| "natural"`, default `piper` | Old requests get exactly the old behaviour |
| Frame `sampled_at` | Window is wider on the first frame only (clock offset) | More frames accepted, none newly rejected |
| Answer language without `language_hint` | Limited to en/fr/ar | Answers can no longer arrive in Spanish or Latin; the fields are the same |
| Answer and alert JSON | Only additive diagnostics (`evidence_pin`, …) | Ignored |

No endpoint, field or error format was removed or renamed (`git diff f981559 -- backend/`).

## Exact Git commands (on the Mac)

```bash
cd ~/path/to/WorldOutLoud          # your existing clone
git status                          # look for local changes first
# If you have uncommitted work, keep it safely (choose one):
git stash push -u -m "karim: local work before ios-privacy-voice update"
#   or commit it on your own branch: git switch -c karim/local-wip && git commit -am "wip"
git fetch origin
git switch --track origin/feature/ios-privacy-voice-performance   # first time
#   if you already have the branch locally:
#   git switch feature/ios-privacy-voice-performance && git pull --ff-only
git log --oneline -5                # the newest commit should match the one Ahmad reported
```

Do not merge this branch into your own branch or `develop` yet. Ahmad merges after
review. To get your stashed work back later: `git stash list`, then `git stash pop`
on the branch where it belongs.

## Rebuild and install

1. Open `mobile/WorldOutLoud.xcodeproj` and choose the shared **WorldOutLoud** scheme.
2. Run **Product › Clean Build Folder** (needed because files changed in place).
3. Run the tests with **Cmd+U**. The new and changed cases are in `LiveParityTests.swift`,
   `NativeFlowTests.swift` and `AssistantQuestionTests.swift`. Please send Ahmad the result.
4. Connect and unlock the iPhone, then **Cmd+R**. Same signing team and same settings; no
   Xcode settings change is required (deployment target iOS 18.0, Swift 6.0, unchanged).
5. No new Swift packages and no CocoaPods.

**AI models:** nothing to install on the Mac or the iPhone. Whisper, Qwen3-VL, YOLO26n,
YOLO26n-pose, YuNet, Kokoro, Piper, PaddleOCR and E5 all run on the Windows laptop.
The iPhone uses only Apple frameworks (Vision face detection for the preview,
AVSpeechSynthesizer). For a more natural Apple voice, download an Enhanced or Premium voice on the
iPhone: Settings › Accessibility › Spoken Content › Voices (English, French, Arabic).

**Pairing again:** yes, but not because of this update. Pairing grants never survive a backend
restart (`IOS_PHONE_PAIRING.md`). After Ahmad restarts the laptop server, enter the new
six-digit code. The HTTPS certificate and CA are unchanged.

## What Karim should test on the iPhone

1. Pair, Start Live, ask "What's in front of me?". You hear an answer, and the preview shows
   **blurred** faces (no grey boxes).
2. Settings › Voice › **Natural voice from the laptop**. Ask in English and French: you should hear Kokoro.
   Ask in Arabic: Apple's voice (or Piper if no Arabic iOS voice is installed).
3. With the laptop voice on, walk toward a chair. The tone comes first, then the warning words.
   Ask a question while a warning is pending; you should hear no silence and no clipped sentences.
4. Settings › Voice › Automatic: the chosen voice should be Enhanced or Premium when one is installed.
5. Ask questions with an early pause ("Hey, … what is in front of me?"). Diagnostics should show the
   pre-encoded view was used, and answers start in about 2 s.
6. Lebanese questions without changing the language ("شو في قدامي؟"). The answer and the voice should be Arabic.
7. Point at a fan and at a person. Check how often the fan is blurred and whether the face is always blurred.
8. Stop Live, then start again: no stale preview, and sound still works.

## Known native gaps (proposed, NOT applied, need Karim's or Ahmad's approval)

1. **Blur fade parity.** The backend and web now fade 5% outside each box (`BLUR_FEATHER = 0.05`,
   `PRIVACY.md` §12). `SmoothPreview.swift` still has `static let blurFeather: CGFloat = 0.15`, so a
   preview mask looks about 30% wider than the box. Proposed one-line change: `0.15` → `0.05`.
2. **Laptop clip dropped when the audio session is busy.**
   - `whenAudioFree` (`NativeLiveModel.swift`) waits at most 60 × 20 ms = 1.2 s for the recorder.
   - If the lease is still held, `LiveAudio.play` returns "skipped: audio busy" and nothing is spoken.
   - Proposed: in `speak`, when playing the laptop WAV fails and `speech.hasVoice(lang)`, speak the same
     words with Apple's voice, as already done when the WAV does not arrive.
