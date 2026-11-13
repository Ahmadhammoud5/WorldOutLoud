# First integrated demo: Windows, Mac and iPhone

This guide describes the combined branch, not a passed physical-device demo.
The authoritative protocol is [ASSISTANT_API.md](ASSISTANT_API.md); current evidence
and blockers are in [INTEGRATION_REPORT.md](INTEGRATION_REPORT.md). Keep the original
[Mira handoff](mira/INTEGRATION_HANDOFF.md), [mobile handoff](../mobile/INTEGRATION_HANDOFF.md)
and [OCR readiness record](../ocr/INTEGRATION_READINESS.md) for component context.
Their earlier statements that adapters do not exist describe their source branches.

## 1. Windows prerequisites and model inventory

Run PowerShell at the existing repository root. Reuse the working environment.

```powershell
git switch integration/full-system
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
ollama list
Test-Path models/whisper-base/model.bin
Test-Path yolo26n.pt
Test-Path models/ocr/PP-OCRv5_mobile_det_infer/inference.pdiparams
```

Whisper requires `model.bin`, `config.json`, `tokenizer.json`, `vocabulary.txt`
under `models/whisper-base`. Ollama must already contain `qwen3-vl:4b-instruct`.
Use the separately provisioned local files; no model pull/download is needed for
tests. The examined laptop has these speech/VLM resources but lacks YOLO and OCR
weights/runtimes. Obtain the team's approved local weights/exports from their
existing installations rather than downloading replacements without checking.
Do not copy virtual environments across machines.

YOLO integration uses Mira's unchanged CPU `Detector('yolo26n', confidence=.5)`;
install its runtime only when preparing real detection:

```powershell
.\.venv\Scripts\python.exe -m pip install 'ultralytics>=8.4,<9'
```

Keep the approved `yolo26n.pt` at repository root. The integration checks its
existence before constructing Mira's detector. RF-DETR Nano remains available
through Mira's independent CLI/evaluator; the first streaming adapter intentionally
uses YOLO only. Model accuracy/selection is still subject to Mira's evaluation.

OCR's Mac manifest pins Python 3.12, Paddle 3.3.0, PaddleOCR/PaddleX 3.7.x,
NumPy 2.3.5 and opencv-contrib 4.10; the backend is Python 3.13 with different
NumPy/OpenCV pins. **Do not install `ocr/requirements.txt` into `.venv`.** Validate
a separate local Windows Python 3.12 OCR environment, provision the approved
exports listed in [OCR README](../ocr/README.md#models-and-languages), then point to it:

```powershell
# Only when Python 3.12 is installed and Windows wheel compatibility is verified:
py -3.12 -m venv .venv-ocr
.\.venv-ocr\Scripts\python.exe -m pip install -r ocr/requirements.txt
.\.venv-ocr\Scripts\python.exe -m pip check
$env:WOL_OCR_PYTHON = (Resolve-Path '.venv-ocr/Scripts/python.exe').Path
```

This Windows OCR provisioning was not performed here: neither a compatible runtime
nor weights were available. The bridge reuses Karim's existing extractor in a
persistent local process per OCR language; no network OCR service or alternate
recognizer is introduced. Its unit IPC tests do not establish real Paddle compatibility.
Model names in `inference.yml` must match the selected language. Arabic profile
stays `default`; mixed digits/text and vendor reading order remain known failures.

If the `.venv` launcher has the Microsoft Store interpreter access issue observed
by the agent, use an existing working Python 3.13 with the current packages:

```powershell
$Python = 'C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.13_3.13.3824.0_x64__qbz5n2kfra8p0\python3.13.exe'
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path + ';' + (Get-Location).Path
& $Python -m pip check
```

Replace that executable only if your installed version differs. It worked outside
the agent sandbox; no environment recreation was needed. Use `& $Python` in place
of `.\.venv\Scripts\python.exe` in subsequent commands when needed.

## 2. PostgreSQL and independent tests

Keep any existing `.env` and observations. For a fresh setup only:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
docker compose up -d postgres
docker compose ps
```

Replace the example password locally before starting; never commit/share it.
Mira's compose binds PostgreSQL 17 to loopback port 5433 with a persistent volume.
The existing `Database` reads PostgreSQL settings from environment, then `.env`;
other integration settings below are process environment settings, not `.env`
auto-loading. Only the backend connects to PostgreSQL. Use an authorized database
role able to create the existing tables and additive `wol_*` metadata tables.

For isolated tests, Docker must be running. This command owns a new temporary
container, random password, loopback ephemeral port, memory-backed storage and
`worldoutloud_test`; it stops/removes only its own container afterward:

```powershell
.\.venv\Scripts\python.exe tools/integration/test_postgres.py
# Smaller official PostgreSQL 17 image if the Debian image download is unavailable:
.\.venv\Scripts\python.exe tools/integration/test_postgres.py --image postgres:17-alpine
```

Alternatively privately configure `MIRA_TEST_DSN` to a separate `*_test` database,
different from `POSTGRES_DB`/`.env`, then run normal unittest discovery. Mira's tests
and new integration checks use isolated UUID schemas; they never truncate existing
observations. Unit suites can run without PostgreSQL, with explicit skips.

After building the dashboard and starting the existing Ollama installation, an
optional **partial** real backend smoke runs against that same disposable database:

```powershell
.\.venv\Scripts\python.exe tools/integration/test_postgres.py --image postgres:17-alpine --smoke-audio tests/audio/english.m4a --consent
```

Substitute an existing consented recording if that ignored file is absent. The
harness uses local OpenSSL (PATH or Git for Windows), a temporary certificate
trusted only by its own client, and an isolated loopback HTTPS Uvicorn process.
It checks actual CV/storage, current and historical Whisper/Qwen answers, question
history and deletion. It disables detection/OCR explicitly; there is no phone or
browser acceptance. No machine certificate trust is changed, and verification is
never bypassed. Certificates, keys, server/container and test data are cleaned up.

## 3. Dashboard build and HTTPS

Use a Node version satisfying the locked dependencies (Node 22.22.2+, 24.15+ or
26+ as required by jsdom); the installed Node 22.19 issued engine warnings, though
tests/build ran. Do not replace the lockfile merely to suppress this warning.

```powershell
Push-Location web/dashboard
npm.cmd ci
npm.cmd test
npm.cmd run build
Pop-Location
```

Build before starting FastAPI: it mounts `web/dashboard/dist` at `/dashboard/`
when that directory exists. Real requests use the same HTTPS origin, with no CORS,
private bearer headers and no browser persistence. `npm.cmd run dev` remains a
fixture-only development tool; its different origin is not wired to the real API.

Arrange a reachable LAN hostname and a certificate whose SAN matches it, with its
issuing CA explicitly trusted on the consenting iPhone/Mac/Windows browser. Use
your team's approved TLS setup or locally managed CA. Keep certificate private
keys under ignored `data/tls/` or another private location. Do not disable ATS,
accept arbitrary certificates, use `curl -k`, or globally trust forwarded headers.
No certificate trust/network configuration was modified by this integration.
Restrict firewall access to the consenting test network; do not expose Ollama or
PostgreSQL. No laptop IP is hardcoded into any client.

With local models and OCR runtime ready, start one backend process:

```powershell
$env:HF_HUB_OFFLINE = '1'
$env:HF_DATASETS_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK = 'True'
$env:OMP_NUM_THREADS = '1'
$env:WOL_INTEGRATION_ENABLED = '1'
$env:WOL_DETECTOR = 'yolo26n'
$env:WOL_OCR_ENABLED = '1'
$env:WOL_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Private random operator key (at least 32 characters)' -AsSecureString)).Password
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8443 --workers 1 --no-proxy-headers --no-access-log --ssl-certfile data/tls/server-cert.pem --ssl-keyfile data/tls/server-key.pem
```

Enter a separately generated random key from your secret manager, not a reused
password. Set `WOL_OCR_PYTHON` first when using the isolated runtime. No `--reload`
for real sessions: restart revokes/cleans sessions, and multiple workers are unsupported.
In another terminal start existing Ollama if needed (`ollama serve` or its app).
`/health` is liveness only; session creation checks OCR initialization, not VLM accuracy.

For **explicitly incomplete transport/storage tests only**, use
`WOL_DETECTOR=none` and `WOL_OCR_ENABLED=0`. The dashboard reports both disabled;
no fake labels or text are substituted. This is not the complete demo.

## 4. Consent, pairing and first real test

1. Obtain participant consent and use non-private printed signs/objects in a
   stationary controlled setting. This helper must not guide navigation or claim safety.
2. Open `https://<trusted-backend-host>:8443/dashboard/`. Select **Connect authorized
   backend**, then create a session with consent and explicit OCR language. The
   operator key stays on the operator's browser; reveal the generated session token
   only to pair the consenting phone. Session lifetime is fixed at 15 minutes.
3. On the phone save the HTTPS **origin** in Server Settings, test liveness, enter
   session ID/token and consent, and press **Join Demo Session**. Credentials stay
   in memory. Camera and transmission start only on explicit user action.
4. Open Camera -> Streaming -> Start Streaming. Watch actual server acknowledgments
   and the real dashboard live viewer. Refresh history to see Mira-selected stored
   frames, actual object labels and OCR v1 text/polygons. Duplicate/blur rejection
   is expected; the attempt counter is not a count of stored frames.
5. For the complete stream-backed voice path, enable **Use the running camera stream
   for voice answers** in settings before starting, then use **Ask while streaming**.
   Record a short question, Stop, Send to AI. A recently selected frame must exist;
   after STT the backend rechecks scope/freshness, then calls Qwen. Check the original
   recognized language, evidence mode/frame ID, answer and timing fields. Press
   **Speak Answer** for native TTS; Stop/Replay must not resend media.
6. Move the view slightly over consented content if the selector rejects duplicates.
   Its 15-second heartbeat can conflict with the current-answer five-second freshness
   policy: a still scene can correctly yield 404. Agree a calibrated selector/freshness
   policy with Mira before changing thresholds. Never quietly relax it or use old pixels.
7. Snapshot mode remains the default alternative: disable the stream-evidence toggle,
   record a camera question and send it. Its scoped response is explicitly a snapshot;
   it does not prove the stream-backed database path worked.
8. Verify historical retrieval by searching stored text/objects/time, selecting a real
   frame ID, and calling the scoped voice route with `mode=historical`. For example,
   in PowerShell with session credentials privately set in environment:

   ```powershell
   curl.exe --max-time 240 --fail-with-body "$env:WOL_HTTPS_ORIGIN/sessions/$env:WOL_SESSION_ID/assistant/ask" `
     -H "Authorization: Bearer $env:WOL_SESSION_TOKEN" `
     -F 'audio=@data/consented-question.m4a;type=audio/mp4' `
     -F 'mode=historical' -F 'frame_id=REPLACE_WITH_AUTHORIZED_ID'
   ```

   Replace the ID and use an existing consented recording. Do not log this command's
   output as a public artifact: it contains the question/answer. Historical picker UI
   is not yet implemented in the native app.
9. Test wrong-session token/frame ID, expired session, duplicate sequence, stale clock,
   empty/no fresh evidence, API failure, Stop, background/lock, reconnect, camera loss
   and explicit deletion. No frame should appear under another session or as mock data.
10. Delete the session in the dashboard; confirm live/images/search/questions are
    inaccessible. Stop FastAPI with Ctrl+C after the demo. Keep no private artifacts
    in Git or performance reports. Session expiry does not delete standalone Mira data.

## 5. Karim's Mac and iPhone gate

These Swift files can be inspected/edited on Windows; AVFoundation, SwiftUI, signing,
Simulator/device builds and audio/camera behavior require Xcode on Karim's Mac.
No Xcode run occurred for the integration changes. In an existing clean checkout:

```bash
git fetch origin
git switch --track origin/integration/full-system  # only if no local branch exists
git pull --ff-only origin integration/full-system
xcodebuild -list -project mobile/WorldOutLoud.xcodeproj
xcrun simctl list devices available
xcodebuild -showdestinations -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud
# Replace the destination ID with an available Simulator; choose a fresh results path.
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -destination 'platform=iOS Simulator,id=YOUR_SIMULATOR_UDID' \
  -parallel-testing-enabled NO -derivedDataPath /tmp/wol-integration-derived \
  -resultBundlePath /tmp/wol-integration-results.xcresult CODE_SIGNING_ALLOWED=NO test
xcodebuild -project mobile/WorldOutLoud.xcodeproj -scheme WorldOutLoud \
  -configuration Release -destination 'generic/platform=iOS' \
  -derivedDataPath /tmp/wol-integration-release CODE_SIGNING_ALLOWED=NO build
open mobile/WorldOutLoud.xcodeproj
```

If the local branch exists, switch to it instead of recreating it. Preserve local
edits and signing/team settings. In Xcode select Karim's connected iPhone, retain
his existing signing configuration, remove all mock launch arguments, Command+R.
Run the real pairing/test sequence above. New `HTTPSStreamingContractTests` are in
the existing test target. Also resolve/recheck the pre-existing missing-server
contrast audit recorded in `mobile/XCODE_TESTING_GUIDE.md` (33/34 latest UI checks).
Do not filter/skip that failure to report a pass. Recheck VoiceOver, maximum Dynamic
Type, portrait/landscape, nested Ask-while-streaming presentation, cancellation/TTS
and camera reuse. These UI additions have not been device-tested here.

## 6. Measuring the demo

The reproducible local-only model smoke command (no detection/OCR/database/phone):

```powershell
.\.venv\Scripts\python.exe -m tools.integration.smoke_models --audio tests/audio/english.m4a --consent
```

Use your own consented recording if that ignored historical fixture is absent.
The script outputs sizes, stage/HTTP timing and process-resource counters, not
transcript/answer/media. Its concurrent Python CPU intervals overlap. GPU is a
whole-device post-run snapshot, not peak VRAM or attributable stage usage.

For the genuine complete workflow record cold and at least three warm runs, input
sizes, stored/rejected counts, HTTP/stage times, failures, Python/Ollama RAM, CPU and
GPU memory with Task Manager/`nvidia-smi`/`ollama ps`. Then two controlled concurrent
callers and a short sustained phone stream. The serialized worker intentionally
drops on load; evaluate OCR+YOLO+Qwen coexistence, clock drift, network/TLS latency,
thermal load and memory. Full-system resource/accuracy acceptance remains open.
