# Setup (Windows and macOS)

**Overview:**
- All AI runs on **one computer, the backend**: Ahmad's Windows laptop or Karim's Mac.
- Phones only need a browser or the native app ([IOS_SETUP.md](IOS_SETUP.md)).
- **Model weights are never in Git.** Each tool below downloads only missing files, checks their SHA-256 values and never overwrites existing files. The backend itself never downloads anything.
- Use branch **`main`** (final stable release) or **`develop`** (shared development; identical at release).

**Reference hardware:**
- **Windows:** i7-12650H, RTX 3060 Laptop GPU (6 GB), 16 GB RAM.
- **macOS:** Apple silicon. The Mac runs Whisper and every other model on the CPU, and Qwen via Ollama with Metal. The Mac setup has **not** been verified end to end by the team on the final code.

Run demonstrations on mains power, with at least 4 GB of RAM free.

## 1. Code and Python environments

**Windows (PowerShell):**

```powershell
git clone https://github.com/Ahmadhammoud5/WorldOutLoud.git
Set-Location WorldOutLoud
git switch main          # or develop for development
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

**macOS (Terminal):**

```bash
brew install git python@3.13 python@3.12 node postgresql@17 mkcert nss
brew install --cask ollama
git clone https://github.com/Ahmadhammoud5/WorldOutLoud.git && cd WorldOutLoud
git switch main          # or develop for development
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

**Separate runtimes (both systems):**
- **OCR environment:** PaddleOCR needs its own interpreter, Python 3.12 on macOS. Never install `ocr/requirements.txt` into `.venv`.
  - Windows: `py -3.12 -m venv .venv-ocr`, then `.\.venv-ocr\Scripts\python.exe -m pip install -r ocr/requirements.txt`.
  - macOS: `python3.12 -m venv .venv-ocr && .venv-ocr/bin/python -m pip install -r ocr/requirements.txt`.
- **Detection runtime:** CPU PyTorch + Ultralytics in a target folder, so the backend's NumPy/OpenCV are not shadowed. Use `.\.venv\Scripts\python.exe` on Windows; on macOS write the same command on one line, or use `\` instead of `` ` ``:

  ```powershell
  .venv/bin/python -m pip install --target data/runtime/detection --no-deps --only-binary=:all: `
    torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212 ultralytics-thop matplotlib requests psutil `
    polars polars-runtime-32 nvidia-ml-py sympy networkx jinja2 MarkupSafe mpmath contourpy cycler `
    fonttools kiwisolver pyparsing python-dateutil six charset-normalizer urllib3 setuptools
  ```

- **Speech runtime** (Piper + espeak-ng; also needed by Kokoro and the isolated speech helper):

  ```bash
  .venv/bin/python -m pip install --target data/runtime/tts --no-deps --only-binary=:all: piper-tts==1.8.0 pathvalidate==3.3.1
  ```

  If no macOS wheel exists for your machine, skip this. French/Arabic speech then uses the device voices.

## 2. Models (run on the backend computer; only missing files are downloaded)

| Model | Purpose | Command (`.venv/bin/python` on macOS, `.\.venv\Scripts\python.exe` on Windows) | Folder |
|---|---|---|---|
| **Qwen3-VL 4B Instruct** | Visual answers | `ollama pull qwen3-vl:4b-instruct` (exact tag) | Ollama store |
| **Whisper Base** | Speech recognition (required) | `.venv/bin/hf download Systran/faster-whisper-base model.bin config.json tokenizer.json vocabulary.txt --local-dir models/whisper-base` | `models/whisper-base` |
| **Whisper Small** | Arabic (optional, 484 MB) | same with `Systran/faster-whisper-small` and `--local-dir models/whisper-small` | `models/whisper-small` |
| **YOLO26n** + **PaddleOCR PP-OCRv5 mobile** (detector + en/latin/arabic recognizers) | Objects, OCR | `python -m tools.integration.provision_models` | `yolo26n.pt`, `models/ocr/` |
| **YuNet**, **YOLO26n-pose** (required, privacy), **YOLOE-26n** (doors), **multilingual-E5-small**, **CLIP ViT-B/32 INT8 image encoder** + **multilingual CLIP text encoder**, BlazeFace (web preview) | Privacy, memory, image search | `python -m tools.integration.provision_assistive_models` (run `npm ci` in `web/dashboard` first, for BlazeFace) | `models/privacy`, `models/detection`, `models/embeddings`, `web/dashboard/public/models/mediapipe` |
| **Piper** fr/ar voices + **Kokoro-82M** (en/fr natural voice) | Speech output | `python -m tools.integration.provision_speech` (`--skip-kokoro` for Piper only) | `models/tts/` |

**Image embeddings (CLIP):**
- They are **on by default** (`WOL_IMAGE_EMBEDDINGS=1`) and active as soon as `models/embeddings/clip-vit-b32/` and `models/embeddings/clip-b32-multilingual/` exist.
- An older OpenCLIP installation is **not** used.
- **Check:** in the web app, Memory › *Find by appearance* shows "N/N saved views indexed for appearance search".

## 3. PostgreSQL and `.env`

- **Database:**
  - Windows: an existing local server, or `docker compose up` (`compose.yaml`, `postgres:17`).
  - macOS: `brew services start postgresql@17`, `createuser --pwprompt worldoutloud`, `createdb --owner worldoutloud worldoutloud`.
- **`.env`:** copy `.env.example` to a private `.env` and set `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`. Homebrew uses port **5432**, while the code default is 5433, so set the port explicitly.
- **Tables:** created and extended automatically when the backend starts, including the CLIP columns. No manual migration is needed.

## 4. HTTPS certificate

- **Windows:** `winget install FiloSottile.mkcert`. **macOS:** already installed by Homebrew above.
- Then, once on either system:

  ```bash
  mkcert -install
  mkdir -p data/tls
  mkcert -cert-file data/tls/desktop-cert.pem -key-file data/tls/desktop-key.pem localhost 127.0.0.1 ::1
  ```

- In LAN mode the launcher issues a certificate for the Wi-Fi address (`data/tls/lan-cert.pem`) from the same local CA. Phones download only the public CA.
- **Never commit `data/tls/` or the mkcert root key.**

## 5. Start

**Windows** (repository root; Ollama and PostgreSQL running):

```powershell
.\start-worldoutloud.ps1 -CheckOnly     # check every resource, start nothing
.\start-worldoutloud.ps1 -Lan           # start for this laptop and phones on the same Wi-Fi
.\start-worldoutloud.ps1 -Lan -LanIp 192.168.1.2   # when the automatic Wi-Fi address is wrong
```

The launcher:
- builds the web app if needed;
- stores the operator key with Windows DPAPI;
- warns about a Public network or low free memory.

The Wi-Fi must be **Private**. One-time firewall rule (Administrator PowerShell): `powershell -ExecutionPolicy Bypass -File .\tools\lan-firewall.ps1` (TCP 8443, Private profile, local subnet only).

**macOS** (repository root; Ollama and PostgreSQL running):

```bash
(cd web/dashboard && npm ci && npm run build)                 # after every pull
.venv/bin/python tools/start_native_mac.py --installation "$PWD" --check
.venv/bin/python tools/start_native_mac.py --installation "$PWD" --lan-ip "$(ipconfig getifaddr en0)"
```

`--installation` is the folder that holds `.env`, `models/`, `data/runtime/detection`, `data/runtime/tts`, `.venv-ocr` and `data/tls`. Use `"$PWD"` when it is this checkout. The Mac launcher:
- sets the offline and CPU settings;
- uses the separate OCR interpreter;
- creates a fresh operator key for each run.

If the Wi-Fi interface is not `en0`, find the address under System Settings › Wi-Fi › Details.

**Both systems print:**
- the laptop dashboard `https://localhost:8443/dashboard/`;
- the phone address `https://<ip>:8443/dashboard/`;
- the certificate link `https://<ip>:8443/local/ca.crt`;
- a single-use **6-digit pairing code** (15 minutes). Settings › *Use your phone on the laptop* shows a new one.

## 6. Connect a phone (web app)

1. Use the **same private Wi-Fi**. Guest networks with client isolation do not work.
2. **First time:** open `https://<ip>:8443/local/ca.crt` and trust the certificate.
   - **iPhone:** allow the profile download. Then Settings › General › VPN & Device Management › *mkcert…* › Install, and Settings › General › About › Certificate Trust Settings › enable full trust.
   - **Android:** Settings › Security › Install a certificate › CA certificate.

   The address must then open **without** a warning.
3. Open `https://<ip>:8443/dashboard/`, enter the pairing code, tick the consent box, press **Start Camera**, and allow the camera and microphone.

Locking the phone or leaving the page stops Live and deletes the session.

## 7. Useful settings (environment variables)

| Variable | Default | Effect |
|---|---|---|
| `WOL_IMAGE_EMBEDDINGS` | `1` | `0` turns off CLIP appearance search |
| `WOL_WHISPER_DEVICE` | `auto` (Mac launcher: `cpu`) | `auto`, `cpu` or `cuda` |
| `WOL_ARABIC_WHISPER` | `small` (Mac launcher: `base`) | Model used when Arabic is selected |
| `WOL_SPLIT_WHISPER` | `0` | `1` (NVIDIA only): Base on the CPU detects the language and Small writes French/Arabic; slower |
| `WOL_SPEECH_PROCESS` | `1` | `0` runs Piper/espeak-ng inside the backend instead of the isolated helper |
| `WOL_KEYFRAME_INTERVAL` | `20` | Seconds between ordinary stored views |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama address |

## 8. Tests

```bash
.venv/bin/python -m unittest discover -s tests -p 'test_*.py'     # Windows: .\.venv\Scripts\python.exe …
cd web/dashboard && npm test && npx tsc --noEmit
git diff --check
```

- Inference is mocked, and no running models are needed.
- PostgreSQL route tests need a disposable test database in `MIRA_TEST_DSN`; without it they are skipped.
- iOS tests: [IOS_SETUP.md](IOS_SETUP.md).

## 9. Troubleshooting

| Symptom | Fix |
|---|---|
| Launcher says the branch is wrong | `git switch main` (or `develop`) |
| "Qwen3-VL not found" | `ollama pull qwen3-vl:4b-instruct`, and keep Ollama running |
| Backend refuses to start: privacy models missing | `provision_assistive_models` (YuNet and YOLO26n-pose are required) |
| No appearance search | CLIP files missing: run `provision_assistive_models`; check `WOL_IMAGE_EMBEDDINGS` is not `0` |
| French/Arabic answers use the device voice | Piper runtime or voices missing (`data/runtime/tts`, `provision_speech`), or the helper is paused after repeated failures (wait 60 s) |
| Phone shows a certificate warning | Trust `ca.crt` again (Section 6); the CA must be the one from `mkcert -CAROOT` |
| Phone cannot connect (Windows) | Wi-Fi must be Private; run `tools/lan-firewall.ps1` once |
| Answers take 10–40 s | Too little free RAM: close large programs |
