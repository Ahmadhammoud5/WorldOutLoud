# WorldOutLoud on a Mac with Apple M4 — setup guide for Karim

Branch: `integration/full-system`.

**Please read this first.**
- **Where it was tested.** WorldOutLoud was developed and measured on Windows 11
  with an NVIDIA RTX 3060 (6 GB). The backend has **not** been run on macOS by
  the team.
- **Your OCR environment.** Your `ocr/` component was developed on macOS ARM64,
  so that part is known to work on a Mac.
- **How steps are marked.**
  - **(verified on Windows)**: this step works there; macOS behaviour is not
    proven.
  - **(macOS: unverified)**: expected to work, but nobody has tried it.
  - **(blocker?)**: may fail; a workaround is given.
- **Nothing in this guide was executed on a Mac.** If a step fails, note the
  exact error and the step number, and tell Ahmad.

---

## A. What you need

| Component | Version | Why |
| --- | --- | --- |
| macOS + Xcode Command Line Tools | Current | Compilers, git |
| Homebrew | Current | Installs everything else |
| Git | Any recent | Clone the repository |
| Python **3.13** (ARM64) | 3.13.x | Backend `.venv` (`requirements.txt` is pinned for 3.13) |
| Python **3.12** (ARM64) | 3.12.x | Separate OCR environment `.venv-ocr` (your `ocr/requirements.txt` pins were tested on CPython 3.12, macOS ARM64) |
| Node.js + npm | 22.22.2+, 24.15+ or 26+ (required by `jsdom` in the lockfile) | Dashboard build |
| PostgreSQL | 17 (the project was also used with 18) | Visual memory database |
| Ollama | Current macOS app | Runs Qwen3-VL on the Apple GPU (Metal) |
| mkcert | Current | Trusted local HTTPS certificate (camera and microphone need HTTPS) |
| FFmpeg | Optional | Not needed by the backend: PyAV wheels include their own FFmpeg libraries |
| Xcode | Optional, for the iPhone app | Full Xcode, not only the command line tools |

Disk space:
- Models: about 4.5 GB (Qwen alone is about 3.6 GB).
- Python environments: about 2–3 GB, mostly PyTorch.

**Do not download** the evaluation datasets (WIDER FACE, COCO, Commons photos,
FLEURS) or the test videos. The app does not need them.

---

## B. Step by step

Run these in Terminal from your home folder unless stated otherwise.

### 1. System tools

```bash
xcode-select --install                      # skip if already installed
# Homebrew: see https://brew.sh for the official one-line installer
brew install git python@3.13 python@3.12 node postgresql@17 mkcert nss
brew install --cask ollama                  # or install the app from https://ollama.com
node --version                              # must satisfy the range in section A
python3.13 --version && python3.12 --version
```

If Homebrew's `node` is newer or older than the supported range, use a version
manager (for example `nvm`) to select a matching version. Do not edit
`package-lock.json` just to silence the warning.

### 2. Clone the repository and switch to the integration branch

```bash
git clone https://github.com/Ahmadhammoud5/WorldOutLoud.git
cd WorldOutLoud
git switch integration/full-system          # the remote branch is tracked automatically
git pull --ff-only
```

If you already have a clone, run `git fetch origin`, then `git switch
integration/full-system`. Never recreate the branch.

### 3. Backend Python environment (Python 3.13)

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

**(macOS: unverified)** All pins in `requirements.txt` are expected to have
macOS ARM64 wheels: `ctranslate2`, `onnxruntime`, `opencv-python`, `av`,
`psycopg[binary]`, `numpy`, `Pillow`.

If one fails with "no matching distribution", tell Ahmad which package it is.
Do not loosen the pins on your own. A changed pin must be tested on Windows too.

### 4. Detection runtime (YOLO26n, YOLO26n-pose, YOLOE)

The backend keeps PyTorch and Ultralytics in a separate folder, so they cannot
replace the backend's NumPy or OpenCV. This is the same command as on Windows,
with macOS paths:

```bash
.venv/bin/python -m pip install --target data/runtime/detection --no-deps --only-binary=:all: \
  torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212 ultralytics-thop matplotlib requests psutil \
  polars polars-runtime-32 nvidia-ml-py sympy networkx jinja2 MarkupSafe mpmath contourpy cycler \
  fonttools kiwisolver pyparsing python-dateutil six charset-normalizer urllib3 setuptools
```

**(macOS: unverified)**
- PyTorch publishes macOS ARM64 wheels on PyPI.
- `nvidia-ml-py` is pure Python and harmless without an NVIDIA GPU.
- If `polars-runtime-32` has no macOS wheel, remove it from the list and retry.
  It is only an optional dependency of Ultralytics.

Our code runs YOLO with `device="cpu"`. It does **not** use Apple's MPS backend.

### 5. Offline speech runtime (Piper, for French and Arabic voices)

```bash
.venv/bin/python -m pip install --target data/runtime/tts --no-deps --only-binary=:all: \
  piper-tts==1.8.0 pathvalidate==3.3.1
```

**(blocker?)** If no macOS ARM64 wheel exists for `piper-tts==1.8.0`, skip this
step. The app then uses the browser's local voices.
- macOS ships French and Arabic system voices, and Chrome or Safari may expose
  them as local voices. Check this in the dashboard's Diagnostics → "Playback
  voice".
- The app never uses remote (cloud) voices.

### 6. OCR environment (Python 3.12, your pins)

```bash
python3.12 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install -r ocr/requirements.txt
.venv-ocr/bin/python -m pip check
```

This is the configuration you already validated (`ocr/README.md`).
- **Never** install `ocr/requirements.txt` into `.venv`: its NumPy and OpenCV
  pins conflict with the backend.
- The backend runs OCR in a separate process through `WOL_OCR_PYTHON` (step 12).

### 7. PostgreSQL

```bash
brew services start postgresql@17
createuser --pwprompt worldoutloud          # choose your own password
createdb --owner worldoutloud worldoutloud
psql -h 127.0.0.1 -U worldoutloud -d worldoutloud -c 'SELECT version();'
```

The tables are created automatically the first time the backend connects
(`backend/mira/schema.sql`, `backend/integration/schema.sql`). You do not need
to load any dump.

### 8. Private `.env` file (never commit it)

```bash
cp .env.example .env
```

Edit `.env` so it contains:

```
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=worldoutloud
POSTGRES_USER=worldoutloud
POSTGRES_PASSWORD=<the password you chose>
```

**Important:** the code's default port is **5433** (the Windows setup), while
Homebrew PostgreSQL uses **5432**. Set `POSTGRES_PORT` explicitly.

### 9. Ollama and Qwen3-VL

```bash
open -a Ollama                              # or: ollama serve
ollama pull qwen3-vl:4b-instruct            # about 3.6 GB; the exact tag is required
ollama list                                 # must show qwen3-vl:4b-instruct
```

The backend checks for this exact tag at startup and never downloads it itself.

### 10. Model files (weights are never in Git)

Run each tool once. Each one downloads only missing files from the official
sources, checks the SHA-256 values, and records them under `data/runtime/`.

```bash
# YOLO26n (repository root) + PaddleOCR detection and en/latin/arabic recognition (models/ocr)
.venv/bin/python -m tools.integration.provision_models
# YuNet, YOLO26n-pose, YOLOE door model, multilingual-E5, BlazeFace (browser preview)
.venv/bin/python -m tools.integration.provision_assistive_models
# Piper French and Arabic voices (skip if step 5 was skipped)
.venv/bin/python -m tools.integration.provision_speech
# Whisper Base (required)
.venv/bin/hf download Systran/faster-whisper-base model.bin config.json tokenizer.json vocabulary.txt --local-dir models/whisper-base
# Whisper Small for Arabic (optional, about 484 MB; without it Arabic uses Base and says so)
.venv/bin/hf download Systran/faster-whisper-small model.bin config.json tokenizer.json vocabulary.txt --local-dir models/whisper-small
```

**Do not provision** `models/detection/rfdetr-nano`. It was benchmarked and
rejected, and the app never loads it.

### 11. Trusted local HTTPS certificate

```bash
mkcert -install                             # trusts the local CA on this Mac (asks for your password)
mkdir -p data/tls
mkcert -cert-file data/tls/desktop-cert.pem -key-file data/tls/desktop-key.pem localhost 127.0.0.1 ::1
```

The launcher requires these two file names, and the certificate must include
`localhost`. The private key stays in ignored `data/tls/`; never commit or share
it.

### 12. Dashboard and start

```bash
(cd web/dashboard && npm ci && npm run build)   # the backend serves web/dashboard/dist at /dashboard/
```

The Windows launcher `start-worldoutloud.ps1` uses Windows-only DPAPI key
storage, so it does **not** run on macOS. Use the same Python launcher
manually:

```bash
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False
export OMP_NUM_THREADS=1 PYTHONUTF8=1
export YOLO_CONFIG_DIR="$PWD/data/runtime/ultralytics" YOLO_OFFLINE=1
export WOL_INTEGRATION_ENABLED=1 WOL_LOCAL_ORIGIN=https://localhost:8443
export PYTHONPATH="$PWD/data/runtime/tts:$PWD/data/runtime/detection:$PWD"
export WOL_OCR_PYTHON="$PWD/.venv-ocr/bin/python"
export WOL_API_KEY="$(.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))')"   # fresh random key per run
.venv/bin/python -m tools.local_app --check --port 8443      # preflight only
.venv/bin/python -m tools.local_app --port 8443              # starts the server and opens the browser
```

Notes:
- **Separators.** `PYTHONPATH` uses `:` on macOS (`;` on Windows).
- **Preflight.** `--check` reports any missing piece: Whisper files, the Qwen
  tag, PostgreSQL, the certificate, YOLO/OCR/privacy models.
- **Missing privacy models.** The integration backend refuses to start without
  the privacy models (YuNet and pose). This is intentional.
- **Stopping.** `Ctrl+C` stops the server.
- **(macOS: unverified).** `tools/local_app.py` contains no Windows-specific
  code. The process priority setting in `backend/integration/ocr_bridge.py`
  applies only on Windows (`os.name == "nt"`).

### 13. Open the app and allow camera and microphone

1. The launcher opens `https://localhost:8443/dashboard/` with a one-time local
   code. If it does not open, copy the address it prints.
2. Allow camera and microphone access in the browser when asked.
3. The first time, macOS may also ask in **System Settings → Privacy &
   Security → Camera / Microphone** for Chrome or Safari. Enable it, then
   restart the browser.
4. Tick the consent box, then **Start Live**. Open Diagnostics and check:
   - **"Models (GPU / CPU)"**;
   - **"Face privacy"**;
   - **"Camera preview"**.

---

## C. Apple Silicon compatibility

| Component | On the RTX 3060 laptop (measured) | On an M4 Mac (expected; **unverified**) |
| --- | --- | --- |
| **Qwen3-VL (Ollama)** | CUDA, fully on the GPU, 1.07–1.9 s per answer | Ollama uses **Metal** on Apple Silicon with unified memory, so Qwen runs on the M4 GPU. The 6 GB VRAM limit does not exist; the limit is total RAM. |
| **Whisper (faster-whisper / CTranslate2)** | CUDA `int8_float16` (0.11 s) or CPU `int8` (1.4 s) | CTranslate2 has **no Metal/MPS backend**. `WOL_WHISPER_DEVICE=auto` finds no CUDA and uses the CPU (`int8`, 4 threads). It works, just not on the GPU. |
| **YOLO26n / pose / YOLOE** | CPU PyTorch | CPU PyTorch (ARM64). Our code forces `device="cpu"`; MPS is not used and would need a code change plus testing. |
| **YuNet** | OpenCV CPU | OpenCV CPU, the same code |
| **E5 embeddings, Piper** | ONNX Runtime CPU | ONNX Runtime ships macOS ARM64 CPU wheels. The E5 file is an int8 export named `…avx512_vnni`. It should run on ARM via the generic int8 kernels, but **this is unverified**. If it fails, memory search falls back to lexical matching (optional feature). |
| **PaddleOCR** | CPU, separate process; oneDNN disabled because of a Windows bug | Your verified macOS ARM64 setup (Python 3.12). Paddle has no Metal support; it runs on the CPU. |
| **BlazeFace (browser)** | Chrome WebGL | Chrome or Safari WebGL on macOS, with CPU fallback. Same code. |
| **GPU budget (`gpu_budget.py`)** | Reloads Qwen if Ollama splits it onto the CPU | On Apple Silicon `ollama ps` normally reports the model fully on the GPU, so the budget does nothing. `nvidia-smi` does not exist, so the VRAM checks return "unknown", and Whisper stays on the CPU anyway. |

**CUDA vs Metal/MPS.**
- CUDA is NVIDIA-only. None of the CUDA paths (Whisper on the GPU, the Ollama
  CUDA libraries) can work on an M4.
- Apple's GPU is reached through Metal (Ollama/llama.cpp) or PyTorch's MPS
  backend. **Our Python code does not use MPS anywhere**, so everything except
  Qwen runs on the M4's CPU cores.
- Never set `WOL_WHISPER_DEVICE=cuda` on a Mac.

**Likely failure points on ARM64, and how to check them:**
- **A package without an ARM64 wheel.** `pip` says "no matching distribution".
  Check the package page on PyPI for a `macosx_…_arm64` wheel, then report the
  package to Ahmad.
- **The detection runtime in the wrong folder.** `--check` then prints "Object
  detection: UNAVAILABLE". Check that `data/runtime/detection/ultralytics`
  exists and that `PYTHONPATH` includes it.
- **The OCR process does not start.** Test it on its own:
  `.venv-ocr/bin/python -m ocr --help`
- **Piper fails to import.** French and Arabic speech then fall back to browser
  voices, and Diagnostics → "Speech output" shows the reason.

---

## D. Models: what to download and approximate sizes

Sizes come from the Windows checkout.

| Model | Size | Required? | How it is obtained |
| --- | --- | --- | --- |
| Qwen3-VL 4B Instruct | about 3.6 GB | Yes | `ollama pull` (manual) |
| Whisper Base | 142 MB | Yes | `hf download` (manual) |
| Whisper Small | 464 MB | Optional (better Arabic) | `hf download` (manual) |
| YOLO26n | 5.5 MB | Yes, for warnings | `provision_models` |
| PaddleOCR det + 3 recognizers | 28 MB | Yes, for sign memory | `provision_models` |
| YuNet | 0.23 MB | **Yes (privacy)** | `provision_assistive_models` |
| YOLO26n-pose | 7.9 MB | **Yes (privacy)** | `provision_assistive_models` |
| YOLOE-26n | 16 MB | Optional (doors in memory) | `provision_assistive_models` |
| multilingual-E5-small | 130 MB | Optional (semantic search) | `provision_assistive_models` |
| BlazeFace + MediaPipe WASM | about 14 MB | Yes, for the smooth preview | `provision_assistive_models` |
| Piper fr + ar | 121 MB | Optional | `provision_speech` |

Nothing is downloaded automatically when the app starts.

**Not needed:**
- `models/detection/rfdetr-nano`;
- everything in `data/audit/` (datasets, videos, results);
- `tools/integration/evaluate_*` and `make_*_video` scripts. They are for
  benchmarks only; do not run them.

---

## E. Performance expectations (no Mac measurements exist)

**Measured on the RTX 3060 laptop:**
- Qwen: 1.2–1.9 s.
- Whisper: 0.1–0.4 s on the GPU (1.4 s on the CPU).
- Server frame: about 69 ms median.
- Perceived wait from the end of speech to sound: 2.5–3.3 s median.
- Preview: 19 fps.

**On the M4, by reasoning only (not measured):**
- **Whisper is likely slower** than the laptop's GPU path, because it runs on the
  M4 CPU. It may be close to or faster than the laptop's CPU path (1.4 s).
- **Qwen** runs on the M4 GPU. Its speed depends on the M4 variant and RAM, and
  cannot be predicted reliably.
- **Memory.** With unified memory, Qwen, the browser and the CPU models share the
  same RAM. **Confirm your RAM.** With 16 GB everything should fit; with 8 GB,
  expect swapping, so close other apps.
- **CPU models** (YOLO, YuNet, pose, OCR): the M4's performance cores are fast,
  so these may be similar or faster. Unknown until measured.

**To measure,** open Diagnostics and read:
- "Frame timing": server milliseconds per stage;
- "Last spoken reply": the stages of the last question;
- "Models (GPU / CPU)".

Please send Ahmad these numbers, with your RAM size.

---

## F. Troubleshooting

| Problem | What to do |
| --- | --- |
| Wrong Python version | Always call `.venv/bin/python` (3.13) or `.venv-ocr/bin/python` (3.12) explicitly; never the system `python3` |
| ARM64 install failure | See §C. Report the package name. Do not install Intel/Rosetta Python for this project. |
| PostgreSQL connection error | `brew services list` shows whether it runs. Check that `.env` has `POSTGRES_PORT=5432` and the right password. Test with `psql -h 127.0.0.1 -U worldoutloud -d worldoutloud`. |
| Ollama not responding | Start the Ollama app or `ollama serve`. `curl http://127.0.0.1:11434/api/tags` must list `qwen3-vl:4b-instruct`. |
| Missing model weights | `tools.local_app --check` names the missing file. Rerun the matching provisioning command from §B.10; existing files are never overwritten. |
| OCR startup error | Run `.venv-ocr/bin/python -m ocr --help`. Check that `WOL_OCR_PYTHON` points to `.venv-ocr/bin/python` and that `models/ocr/*_infer` exist. |
| CUDA errors or settings | Remove any `WOL_WHISPER_DEVICE=cuda` or `WOL_CUDA_LIBS` settings. Use `WOL_WHISPER_DEVICE=cpu` if in doubt. |
| Camera or microphone blocked | Allow access for the browser under System Settings → Privacy & Security → Camera / Microphone, then restart the browser. The page must be **https://localhost**; camera access does not work over plain http. |
| "Not secure" or certificate error | Run `mkcert -install` again, recreate `data/tls/desktop-*.pem` with `localhost`, then restart the browser |
| iPhone cannot reach the Mac | See §G. `localhost` on the phone means the phone itself. |

---

## G. Native iPhone app (your SwiftUI project)

1. **Open the project.**
   ```bash
   open mobile/WorldOutLoud.xcodeproj
   ```
   Use the shared **WorldOutLoud** scheme (iOS 18+) and keep your signing
   settings (`mobile/Configuration/Signing.xcconfig`). The build and test commands
   are in `docs/INTEGRATION_GUIDE.md` §5 and `mobile/XCODE_TESTING_GUIDE.md`.
2. **Backend address.** The address is not hard-coded. You enter it in the
   app's **Server Settings**. It is stored by `BackendURLStore`
   (`mobile/WorldOutLoud/Services/Configuration/BackendURLStore.swift`) and
   checked by `BackendURLValidation.swift`. The app accepts only an **HTTPS
   origin**: a host and optional port, with no path.
3. **Why `localhost` fails on the phone.** On an iPhone, `localhost` is the phone
   itself. The Simulator can reach the Mac's loopback; a physical phone cannot.
4. **Reaching the Mac from the phone on the same Wi-Fi (macOS: unverified):**
   - Use a hostname that the phone can resolve, for example the Mac's Bonjour
     name `your-mac-name.local`.
   - Issue a certificate for that name:
     `mkcert -cert-file data/tls/server-cert.pem -key-file data/tls/server-key.pem your-mac-name.local`
   - Install mkcert's root CA on the iPhone: `mkcert -CAROOT` shows the folder
     containing `rootCA.pem`. Send that file to the phone and install the
     profile, then enable full trust under Settings → General → About →
     Certificate Trust Settings. Never disable ATS.
   - Start the backend on the network interface, as documented in
     `docs/INTEGRATION_GUIDE.md` §3:
     `.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8443 --workers 1 --ssl-certfile data/tls/server-cert.pem --ssl-keyfile data/tls/server-key.pem`
     Use the same environment variables as §B.12, without `WOL_LOCAL_ORIGIN`.
   - Allow the incoming connection in the macOS firewall, on your consenting
     test network only. Never expose Ollama (11434) or PostgreSQL.
   - Enter `https://your-mac-name.local:8443` in Server Settings. iOS may ask
     for Local Network permission.
5. **Status, honestly:**
   - Session pairing for the phone uses the bearer-token session API
     (`docs/ASSISTANT_API.md`). The one-time local code works only on the same
     computer (loopback).
   - Your README states that production streaming is **disabled** in normal
     Debug and all Release builds.
   - **Real iPhone-to-backend streaming has never been tested.** Enabling and
     verifying it is open work.

---

## H. Quick-start checklist

- [ ] `xcode-select -p` prints a path; `brew --version` works.
- [ ] `python3.13 --version` and `python3.12 --version` work, and `node --version`
      is in the supported range.
- [ ] `git branch --show-current` shows `integration/full-system`.
- [ ] `.venv/bin/python -m pip check` and `.venv-ocr/bin/python -m pip check`
      both report no problems.
- [ ] `psql -h 127.0.0.1 -U worldoutloud -d worldoutloud -c 'select 1'` works,
      and `.env` has port 5432.
- [ ] `ollama list` shows `qwen3-vl:4b-instruct`.
- [ ] `models/whisper-base`, `models/privacy`, `models/detection/yolo26n-pose.pt`,
      `models/ocr` and `yolo26n.pt` exist.
- [ ] `data/tls/desktop-cert.pem` and `desktop-key.pem` exist, and
      `mkcert -install` was done.
- [ ] `web/dashboard/dist/index.html` exists after `npm run build`.
- [ ] `.venv/bin/python -m tools.local_app --check --port 8443` reports everything
      ready: object detection, OCR and face privacy.
- [ ] In the dashboard, after Start Live:
  - "Face privacy" is on;
  - the preview shows grey masks over faces;
  - a question gets a spoken answer;
  - "Models (GPU / CPU)" shows Qwen loaded.
- [ ] Send Ahmad your Diagnostics timings, your Mac's RAM size, and any step that
      failed (with the step number).
