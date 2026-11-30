# Local camera + voice testing page

This is a development tool for Ahmad's backend milestones, separate from Karim's
final app/dashboard. It is plain HTML, CSS, and JavaScript, served by the existing
FastAPI app. There are no frontend dependencies, external assets, or build steps.
For fresh-clone setup, start with the [root README](../../README.md). The local
recordings/images referenced below are ignored fixtures from Ahmad's machine;
use your own consented media if they are absent. Automated tests need no media files.

## Start on Windows

Open the installed Ollama app (or run `ollama serve` in another terminal). The
existing `qwen3-vl:4b-instruct` model must be listed by `ollama list`.

Stop an older FastAPI process with Ctrl+C and start the current code:

```powershell
# Run from your cloned WorldOutLoud repository root.
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Open **http://127.0.0.1:8000/test** in your laptop browser. Keep this same origin
while testing. Use the served URL rather than double-clicking `index.html`.
`http://localhost:8000/test` also works, but has separate site permissions.
No additional packages, models, or voice packs need to be downloaded.

## Complete workflow

1. **Choose a scene.** Upload a JPEG, PNG, or WebP file, or click **Use camera**,
   allow access, and click **Capture photo**. Capturing selects one JPEG and
   stops the camera; it does not stream video to the server.
2. Leave **Automatically ask Qwen after transcription** checked for the full
   automatic flow. Uncheck it if you want to review/correct Whisper first.
3. Click **Record question**, allow microphone access, and speak. Click **Stop
   recording**. The microphone is released, and audio is sent to `/transcribe`.
   Recording stops automatically after 55 seconds, below the backend limit.
4. Read the editable question, the original transcript, detected language, and
   Whisper processing time. With automatic mode enabled, the image and recognized
   question are immediately sent to `/ask`.
5. In review mode, correct the question, then click **Ask with this question**.
   You may also edit and resend after an automatic answer. Editing clears the
   previous answer so it is not mistaken for a response to the changed question.
6. Read Qwen's answer and AI request time. With automatic speaking enabled, the
   page requests browser text-to-speech. **Speak answer** retries playback;
   **Stop speaking** cancels it.
7. Record another question using the same image, or upload/capture a new scene.
   The existing recording can also be selected under **Use an existing audio
   recording instead** (`tests/audio/english.m4a`). This follows the same pipeline.

Questions can be spoken in English, French, or Lebanese Arabic. Whisper detects
the language automatically; the page does not force or improve its detection.
Qwen uses the question's language through the existing backend prompt. The
**Playback language** selector affects browser speech only. Select it manually
if you edit the question into another language or automatic voice selection is
wrong. Language accuracy still requires the recordings in the evaluation plan.

## Permissions, formats, and speech

- Camera/microphone access needs a supported browser and a secure context;
  loopback URLs such as `localhost` are suitable. Current Chrome or Edge is a
  practical starting point. Ordinary HTTP on a laptop's LAN IP can block access.
- If permission is denied, use the browser's site settings to allow camera or
  microphone access, and check **Windows Settings → Privacy & security → Camera /
  Microphone**. Also close another application if it has exclusive device access.
- The page checks the browser's recording formats, preferring WebM/Opus, then
  OGG/Opus or MP4. The backend decodes the actual audio. An unsupported format or
  recording failure produces an error; uploading an existing WAV/M4A is a fallback.
- Browser text-to-speech uses already available **local** voices only. Available
  languages and accents depend on your machine. No Lebanese voice is assumed;
  another Arabic voice may be selected. If none exists, the text answer stays
  visible and the page explains why playback is unavailable. You can choose a
  different installed voice explicitly, but pronunciation may be unsuitable.
- Some browsers require a direct click for playback after asynchronous API calls.
  If automatic speaking is blocked, click **Speak answer**.
- Starting another recording cancels answer playback so it is not recorded as
  the next question. Camera and microphone tracks are stopped after use and when
  leaving the page. Media permissions are requested only after a button click.

## Limits and timing

Images retain the existing 10 MiB / 20 MP limit. Audio retains the existing
10 MiB / 60-second limit. `/ask` accepts questions up to 2,000 characters.

**Whisper processing** is the backend's `transcription_seconds`: it includes
decoding, inference, and initial model loading, but excludes the HTTP upload.
**AI request** is elapsed browser time around `/ask`, including its upload and
response. Neither is a precise measure of GPU-only inference time. First model
requests can take longer than later ones.

The page makes same-origin requests to the unchanged APIs, so no CORS policy or
second development server is needed. It stores no browser history or recordings.
The backend's existing temporary upload behavior still applies. This page is
intended for a server bound to loopback, as shown above.

Backend tests (from the repository root):

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

Browser references: [getUserMedia](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia),
[recording format detection](https://developer.mozilla.org/en-US/docs/Web/API/MediaRecorder/isTypeSupported_static),
and [available speech voices](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis/getVoices).

## Verification

All 41 existing backend tests passed after adding the page routes. Installed
Chrome was exercised headlessly with simulated camera/microphone devices. The
microphone source replayed the existing English recording, encoded it with the
browser's MediaRecorder, and sent it to the real `/transcribe` and `/ask` endpoints.
One run returned the original English question and a description of a red square;
Whisper processing took 1.134 s and the AI request took 8.85 s. These are smoke-test
timings, not a benchmark.

Browser checks also covered audio upload, edit-before-send, resend, camera capture
and cleanup, denied permissions, missing/unsupported recording APIs, empty speech,
backend errors, and narrow layouts. French/Arabic response routing and voice
selection were checked with mocked outputs, not new language recordings. Speech
synthesis was simulated during automation; physical microphone/camera behavior,
audible playback, and your installed voice availability still need manual testing.

Reverified November 5, 2026 after Qwen3-ASR cleanup: the complete browser smoke
suite and all 41 backend tests passed again. The real simulated-microphone flow
returned `What is in front of me? Can you describe the objects around me?`
through Whisper in 1.231 seconds, then a Qwen3-VL image answer in 7.26 seconds.
These remain smoke-test timings. Qwen3-ASR is not used by this page; the image
model remains `qwen3-vl:4b-instruct`. The archived
[STT comparison and model decision](../../docs/evaluation/STT_COMPARISON.md) are retained.
