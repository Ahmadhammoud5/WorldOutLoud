# First integrated demo: Windows, Mac and iPhone

This guide describes the combined branch, not a passed physical-device demo.
The authoritative protocol is [ASSISTANT_API.md](ASSISTANT_API.md); current evidence
and blockers are in [INTEGRATION_REPORT.md](INTEGRATION_REPORT.md). Keep the original
Mira handoff (archived: `git show a5b7405:docs/mira/INTEGRATION_HANDOFF.md`), mobile handoff (archived: `git show 8c48730:mobile/INTEGRATION_HANDOFF.md`)
and OCR readiness record (archived: `git show 8c48730:ocr/INTEGRATION_READINESS.md`) for component context.
Their earlier statements that adapters do not exist describe their source branches.

**For this laptop's normal Windows application, use [section 8](#8-local-windows-application).**
Sections 1–7 retain the advanced integration/phone/manual-key setup and historical
desktop workflow. The local launcher reuses the installed PostgreSQL 18, mkcert
certificates and provisioned AI; do not start Docker or regenerate certificates.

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
a separate local OCR environment, provision the approved exports listed in
[OCR README](../ocr/README.md#models-and-languages), then point to it:

```powershell
# Validated on this Windows laptop with CPython 3.13.14 (Windows wheels exist):
py -3.13 -m venv .venv-ocr
.\.venv-ocr\Scripts\python.exe -m pip install --only-binary=:all: -r ocr/requirements.txt
.\.venv-ocr\Scripts\python.exe -m pip check
$env:WOL_OCR_PYTHON = (Resolve-Path '.venv-ocr/Scripts/python.exe').Path
```

**Windows x86 requirement:** Paddle 3.3's default oneDNN CPU path initializes but
fails PP-OCRv5 prediction (`NotImplementedError: ConvertPirAttribute2RuntimeAttribute`).
The bridge and launcher set `PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False` (PaddleX's
plain CPU mode); set it yourself when calling `OCRExtractor` directly on Windows.
macOS ARM never used oneDNN, so Karim's Mac results are unaffected.

Provisioned and actually run on November 14, 2026 (see
LOCAL_INTEGRATION_CHECKPOINT.md (archived: `git show a28bb25:docs/LOCAL_INTEGRATION_CHECKPOINT.md`)). The bridge reuses
Karim's existing extractor in a persistent local process per OCR language; no
network OCR service or alternate recognizer is introduced. Generated-text smoke
checks are not accuracy evaluation.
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

## 7. Live Desktop Testing Mode (Windows browser)

This mode is inside the existing authorized React workspace on
`integration/full-system`. Use current Windows Edge or Chrome. It uses actual
webcam video, sampled JPEG ingestion and microphone audio through the existing
Whisper/Qwen workflow, plus native browser speech. No new dependencies, models or
Docker images are needed. Physical webcam/microphone/AI/database acceptance is
performed by the tester; frontend fixture tests do not establish those results.

### Prepare the existing services

In PowerShell:

```powershell
Set-Location C:\Users\user\Desktop\MultimediaAI
git branch --show-current   # Must say integration/full-system; do not switch branches.
git status --short
Push-Location web/dashboard
npm.cmd run build
Pop-Location
```

Reuse the existing PostgreSQL service and private `.env`. If it has not been set
up, create `.env` only if absent, set its password locally, and start Compose using
the **already downloaded** official PostgreSQL 17 Alpine image. The override below
only changes the image; it preserves Mira's Compose ports, volume and schema:

```powershell
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env   # Check existing settings; replace the example password for a fresh DB.
@'
services:
  postgres:
    image: postgres:17-alpine
'@ | docker compose -f compose.yaml -f - up -d --pull never postgres
```

Do not reset an existing database or change a provisioned database's password in
`.env` without updating its role. If you already use a different PostgreSQL service,
keep it and its connection settings instead. `--pull never` fails if the image is
absent; it cannot download one. There is no need to run the integration benchmarks.

### Trusted localhost HTTPS, once

The existing authenticated backend requires HTTPS, including on localhost. Use an
existing trusted localhost certificate if you have one. Otherwise the following
**manual, optional setup** creates a seven-day localhost certificate and trusts it
in your Windows current-user certificate store. It does not change machine-wide
trust. Run only if you choose to trust this local test certificate. Do not bypass
browser certificate warnings or launch with disabled certificate verification.
The PEM paths below are dedicated to this desktop test and ignored by Git.

```powershell
New-Item -ItemType Directory -Force data/tls | Out-Null
if ((Test-Path data/tls/desktop-cert.pem) -or (Test-Path data/tls/desktop-key.pem)) {
    throw 'Desktop TLS files already exist. Preserve them and reuse the trusted certificate, or choose new paths.'
}
$WolCert = New-SelfSignedCertificate -DnsName localhost -Type SSLServerAuthentication -CertStoreLocation Cert:\CurrentUser\My -KeyExportPolicy Exportable -NotAfter (Get-Date).AddDays(7)
$WolTlsPassword = Read-Host 'Temporary PFX export password' -AsSecureString
Export-PfxCertificate -Cert $WolCert -FilePath data/tls/desktop-localhost.pfx -Password $WolTlsPassword | Out-Null
Export-Certificate -Cert $WolCert -FilePath data/tls/desktop-localhost.cer | Out-Null
$WolOpenSSL = 'C:\Program Files\Git\usr\bin\openssl.exe'
$env:WOL_TLS_EXPORT_PASSWORD = [System.Net.NetworkCredential]::new('', $WolTlsPassword).Password
try {
    & $WolOpenSSL pkcs12 -in data/tls/desktop-localhost.pfx -passin env:WOL_TLS_EXPORT_PASSWORD -nocerts -noenc -out data/tls/desktop-key.pem
    if ($LASTEXITCODE -ne 0) { throw 'Private-key export failed.' }
    & $WolOpenSSL pkcs12 -in data/tls/desktop-localhost.pfx -passin env:WOL_TLS_EXPORT_PASSWORD -clcerts -nokeys -out data/tls/desktop-cert.pem
    if ($LASTEXITCODE -ne 0) { throw 'Certificate export failed.' }
} finally { Remove-Item Env:\WOL_TLS_EXPORT_PASSWORD }
Import-Certificate -FilePath data/tls/desktop-localhost.cer -CertStoreLocation Cert:\CurrentUser\Root | Out-Null
```

The only certificate import is this specific test certificate. To remove its trust
later, open `certmgr.msc`, identify its exact thumbprint (printed by
`$WolCert.Thumbprint` in the setup terminal), and remove that certificate from your
current-user Trusted Root store. Preserve unrelated certificates. Renew the setup
when it expires. No certificate setup or trust changes were executed by the agent.

### Start the backend and open the existing dashboard

In a separate PowerShell terminal start the installed Ollama service, if its app
is not already serving:

```powershell
ollama serve
```

In the repository PowerShell terminal use the existing Python environment. On this
laptop the `.venv` launcher reported a Store access failure, so these exact commands
use the already-installed interpreter with the existing environment's packages:

```powershell
$WolPython = 'C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.13_3.13.3824.0_x64__qbz5n2kfra8p0\python3.13.exe'
$env:PYTHONPATH = (Resolve-Path '.venv/Lib/site-packages').Path + ';' + (Get-Location).Path
$env:HF_HUB_OFFLINE = '1'
$env:HF_DATASETS_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:WOL_INTEGRATION_ENABLED = '1'
$env:WOL_DETECTOR = 'none'
$env:WOL_OCR_ENABLED = '0'
$env:WOL_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Private random operator key, at least 32 characters; enter the same key in the dashboard' -AsSecureString)).Password
& $WolPython -m uvicorn backend.main:app --host 127.0.0.1 --port 8443 --workers 1 --no-proxy-headers --no-access-log --ssl-certfile data/tls/desktop-cert.pem --ssl-keyfile data/tls/desktop-key.pem
```

If your existing `.venv` launcher works, use it instead; no environment recreation
or dependency install is needed. Reuse your approved certificate paths if you
skipped the one-time TLS block. Detection/OCR are **explicitly disabled** here
because this laptop did not have their approved runtime/weights. OpenCV selection,
PostgreSQL, Whisper Base and installed Qwen still run. Enable the existing stages
only when separately provisioned/validated using sections 1–3; do not fetch models
just to try desktop voice. Start exactly one backend worker, without `--reload`.

1. Open **https://localhost:8443/dashboard/**, with a valid/trusted certificate.
   Select **Connect authorized backend**. Create a session using the same operator
   key and storage consent, or join an existing authorized session. Use one sender;
   stop any phone sender using that session first.
2. Select **Open Live Desktop Testing Mode**, check its device/transmission consent,
   then **Start desktop camera**. Allow webcam permission. The continuous local
   preview is separate from server acknowledgments. Wait for **Stored frame**.
3. Select **Record question**, allow microphone permission, speak, then **Stop
   recording** and **Send question**. The microphone closes after recording;
   webcam video and sampled uploads keep running while Whisper/Qwen answer.
4. Read the recognized question, answer and evidence frame/time. Auto-speech uses
   an available local Windows/browser voice matching the recognized language.
   **Speak answer** retries playback, **Stop speaking** cancels it. If no local voice
   is loaded, the text remains available; no voice/model is downloaded automatically.
5. Repeat Record → Stop recording → Send without restarting the camera. Current
   evidence is rechecked by the server after transcription. Duplicate/blur rejection
   or a stalled preview cannot renew freshness. Move slightly over consented content
   and wait for **Stored frame** when prompted. No historical/snapshot fallback occurs.
6. Busy frame responses drop a sample; the next upload uses current pixels. Busy
   questions require explicit resend. Stop and restart after network/protocol errors;
   a timed-out server operation may still finish. The 100-frame cap/15-minute expiry
   requires deletion/new session. History polling pauses while desktop mode is open.
7. **Stop desktop camera**, close this mode or hide/leave the tab to release devices,
   cancel requests and stop speech. Hiding the tab also clears dashboard session
   access; rejoin before explicitly starting again. Close desktop
   mode to refresh stored frames and Q&A, then **Delete session and all evidence**
   when done. Stop the backend with Ctrl+C. Stop does not itself delete server data.

## 8. Local Windows application

From PowerShell at the existing repository root:

```powershell
Set-Location C:\Users\user\Desktop\MultimediaAI
.\start-worldoutloud.ps1
```

The actual URL is **https://localhost:8443/dashboard/**. The launcher opens your
default browser with a short-lived local authorization fragment; allow it to
finish loading. The operator key never enters frontend source or a form. A grant
cookie is ephemeral, Secure and HttpOnly; session/CSRF tokens stay in memory.
Reload works while the browser grant remains valid. If it expires or browser
cookies are cleared, run the same command again; it opens a fresh authorized tab.
Use one sending tab. Close duplicate tabs before starting another camera.

If your older manually started backend still occupies 8443, the launcher reports
that clearly. **Ctrl+C in that backend's own terminal**, then run the launcher.
It never kills an existing process or silently starts a second production server.
Its HTTPS worker binds only to 127.0.0.1, no reload and no access logs. Ctrl+C in
the launcher terminal stops it. Existing Ollama/PostgreSQL services stay running.
No firewall, machine trust, driver or database password changes are needed.

1. On the real WorldOutLoud page select the text recognition language and review
   storage consent. Check consent and click **Start Live**. Session creation and
   camera activation happen internally; allow Chrome/Edge camera permission.
2. The large preview shows **LIVE**, a session timer and a view chip: **Ready** when
   a quality-checked frame is under five seconds old, otherwise the actual reason
   (too blurry, moving, too dark). Current-view questions use that fresh live frame
   even when visual memory skipped it; memory stores new scenes plus a 10-second
   heartbeat, and runs YOLO26n/OCR on stored frames.
3. Allow the microphone when asked. After a brief **Getting ready** (noise
   calibration) the status reads **Listening**. Just speak; **Hearing you…** shows
   speech was detected and about one second of silence sends it automatically.
   **Thinking…** (Whisper → current view → Qwen), then the answer appears and is
   **Spoken** with a local Windows voice; listening resumes afterwards. The
   microphone is ignored while thinking/speaking, so the answer cannot re-trigger it.
4. **Ask** (Alt+A; it was "Tap to ask") / **Send question** is the manual fallback; **Hands-free
   listening** and **Speak answers aloud** toggles are below it. Unrecognized speech,
   busy or no-evidence replies are explained and never retried; three failures in a
   row switch hands-free off until you turn it back on. Diagnostics (counters,
   sharpness, microphone level/threshold) and detected objects/text are in the
   collapsible panels.
5. Visual memory refreshes sequentially about every five seconds between uploads,
   skipped while a voice question is pending. Search actual stored object labels
   and OCR text, view a frame, and inspect its boxes/polygons on stored prepared
   pixels. **Ask about this historical frame** makes the next spoken question
   historical. **Ask about the current view** restores fresh current selection.
6. **Stop Live** releases devices, cancels local requests/speech, clears browser
   evidence and deletes the local session. If deletion is temporarily busy or
   offline, Start stays blocked and Stop Live retries cleanup. Hiding the tab also
   stops devices and attempts cleanup; closing a browser cannot guarantee a final
   HTTP request, so server expiry/sweeping still bounds retention.

Recording is bounded to 55 seconds/10 MiB. Each session retains at most 100 frames
and expires after 15 minutes. Under the displayed consent, expiry/full storage
while visible replaces the session, deletes old evidence and restarts the camera;
question audio is discarded, never replayed. If replacement fails, fix the shown
error and Start explicitly. Native inference may finish after browser cancellation.
Prepared sharp duplicate scenes receive a **new sampled** heartbeat after two
seconds using Mira's existing selector, rather than changing the standalone
15-second default or forging timestamps. Blur/slow processing can still leave
no current evidence. No navigation or safety guarantee is implied.

The launcher checks the existing Python/packages, Whisper files, exact Qwen tag,
PostgreSQL connection, certificate key pair/localhost name/dates and frontend
build freshness. It reuses the private root `.env` and existing trusted PEMs.
It installs/downloads nothing. Missing optional YOLO/OCR resources are explicitly
reported disabled; provisioned-stage inference failures are errors, never fixtures.
Paddle uses the existing isolated-process bridge and a separate `.venv-ocr`;
CPU detection packages live under ignored `data/runtime/detection`, leaving the
backend's NumPy/OpenCV/Whisper packages intact. No extra GPU model copy is used.
`YOLO_OFFLINE=1` disables Ultralytics usage analytics and runtime downloads.
Provision the detection runtime once (official wheels, CPU torch from PyPI):

```powershell
.\.venv\Scripts\python.exe -m pip install --target data/runtime/detection --no-deps --only-binary=:all: `
  torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212 ultralytics-thop matplotlib requests psutil `
  polars polars-runtime-32 nvidia-ml-py sympy networkx jinja2 MarkupSafe mpmath contourpy cycler `
  fonttools kiwisolver pyparsing python-dateutil six charset-normalizer urllib3 setuptools
```

`--no-deps` is deliberate: the backend's NumPy/OpenCV must not be shadowed.

The operator key loads from `%LOCALAPPDATA%\WorldOutLoud\operator-key.txt` using
`Get-Content -Raw`, trimming and explicit SecureString conversion for the legacy
DPAPI format. A versioned CurrentUser DPAPI envelope is also supported. If a key
really cannot decrypt, its exact encrypted bytes are backed up privately before
a random replacement is saved under user-only directory permissions. Nothing is
printed except status. The key does not belong in `.env`, Git or frontend code.

Useful non-destructive diagnostic:

```powershell
.\start-worldoutloud.ps1 -CheckOnly
```

Other workspaces preserves authenticated operator/iPhone pairing and the explicit
synthetic demo. A future network-reachable phone server must use trusted reachable
HTTPS and existing bearer pairing, with `WOL_LOCAL_ORIGIN` unset. Do not expose
the local bootstrap by changing this launcher's loopback binding.

Focused real verification is deliberately separate from normal startup:

```powershell
# Uses an isolated UUID schema on existing PostgreSQL and a temporary test server;
# actual inference, generated pixels, existing consented test recording.
.\.venv\Scripts\python.exe -m tools.integration.verify_local --consent --browser
```

The optional browser check uses installed Chrome and explicit synthetic camera
devices, with normal TLS verification. It does not test physical hardware or
audible TTS. Model/output checks and remaining manual gates are recorded in
LOCAL_INTEGRATION_CHECKPOINT.md (archived: `git show a28bb25:docs/LOCAL_INTEGRATION_CHECKPOINT.md`).
