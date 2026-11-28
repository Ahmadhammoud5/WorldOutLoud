# Setup guide (Windows laptop backend)

This guide installs and starts WorldOutLoud on the Windows laptop that runs all the AI. Phones only need a browser, or Karim's native app (see [KARIM_IOS_HANDOVER.md](KARIM_IOS_HANDOVER.md)).

Reference hardware: Intel i7-12650H, NVIDIA RTX 3060 Laptop GPU (6 GB), 16 GB RAM, Windows 11. Run demonstrations on mains power: on battery, answers are about ten times slower.

## 1. Code and Python environment

```powershell
git clone https://github.com/Ahmadhammoud5/WorldOutLoud.git
Set-Location WorldOutLoud
git switch feature/ios-privacy-voice-performance
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
Set-Location web\dashboard; npm ci; npm test; Set-Location ..\..
```

- Reuse an existing working `.venv` instead of recreating it.
- PostgreSQL route tests need a disposable test database in `MIRA_TEST_DSN`; without it they are skipped.

## 2. Models and runtimes (provision once; the backend never downloads)

Check what is already installed before downloading anything. Every provisioning tool verifies SHA-256 checksums, never overwrites files, and records its sources in `data/runtime/*.json`.

| Resource | Command | Destination (ignored by Git) |
|---|---|---|
| Qwen3-VL 4B | `ollama pull qwen3-vl:4b-instruct` | Ollama store |
| Whisper Base | `.\.venv\Scripts\hf.exe download Systran/faster-whisper-base model.bin config.json tokenizer.json vocabulary.txt --local-dir models/whisper-base` | `models/whisper-base` |
| Whisper Small (selected Arabic, optional) | same command with `Systran/faster-whisper-small` and `--local-dir models/whisper-small` | `models/whisper-small` |
| Detection runtime (CPU PyTorch + Ultralytics) | see §2.1 | `data/runtime/detection` |
| YOLO26n + PaddleOCR exports | `.\.venv\Scripts\python.exe -m tools.integration.provision_models` | `yolo26n.pt`, `models/ocr/` |
| YuNet, YOLO26n-pose, YOLOE, E5, CLIP image + multilingual text encoder, BlazeFace (run `npm ci` in `web/dashboard` first) | `.\.venv\Scripts\python.exe -m tools.integration.provision_assistive_models` | `models/privacy`, `models/detection`, `models/embeddings`, `web/dashboard/public/models/mediapipe` |
| Piper runtime | `.\.venv\Scripts\python.exe -m pip install --target data/runtime/tts --no-deps --only-binary=:all: piper-tts==1.8.0 pathvalidate==3.3.1` | `data/runtime/tts` |
| Piper voices + Kokoro | `.\.venv\Scripts\python.exe -m tools.integration.provision_speech` (`--skip-kokoro` for Piper only) | `models/tts/` |
| Warning voice cache (optional; also built in the background) | `.\.venv\Scripts\python.exe -m tools.integration.prepare_natural_warnings` | `data/runtime/voice-cache` |
| OCR environment | separate `.venv-ocr` from `ocr/requirements.txt` (PaddlePaddle 3.3.0, PaddleOCR 3.7.0); never install these pins into `.venv` | `.venv-ocr` |

### 2.1 Detection runtime

`--no-deps` is deliberate: the backend's NumPy and OpenCV must not be shadowed.

```powershell
.\.venv\Scripts\python.exe -m pip install --target data/runtime/detection --no-deps --only-binary=:all: `
  torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212 ultralytics-thop matplotlib requests psutil `
  polars polars-runtime-32 nvidia-ml-py sympy networkx jinja2 MarkupSafe mpmath contourpy cycler `
  fonttools kiwisolver pyparsing python-dateutil six charset-normalizer urllib3 setuptools
```

## 3. PostgreSQL, TLS and the operator key

- **PostgreSQL:** use an existing local server, or `docker compose up` (`compose.yaml`, image `postgres:17`). Put the connection settings (`POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`) in a private root `.env`. Never commit it (`.env.example` shows the names).
- **TLS:** mkcert certificates in `data/tls/` (ignored). The launcher checks the key pair, names and dates. With `-Lan` it issues a certificate for the laptop's Wi-Fi address from the same local CA. Only the public root certificate is ever served to phones.
- **Operator key:** created and stored by the launcher, DPAPI-encrypted under `%LOCALAPPDATA%\WorldOutLoud`. It never goes in `.env`, Git or the frontend.

## 4. Start

```powershell
.\start-worldoutloud.ps1 -CheckOnly   # check every resource, start nothing
.\start-worldoutloud.ps1              # laptop only (https://localhost:8443/dashboard/)
.\start-worldoutloud.ps1 -Lan         # also phones on the same private Wi-Fi
```

Other parameters: `-Port`, `-NoBrowser` and `-LanIp <address>` (when the automatic Wi-Fi address is wrong).

- The launcher installs and downloads nothing. Missing optional resources (detection, OCR) are reported as disabled.
- With `-Lan` it prints the phone address `https://<laptop-ip>:8443/dashboard/`, the certificate link `https://<laptop-ip>:8443/local/ca.crt` and a single-use **pairing code** (valid 15 minutes; Settings › Use your phone shows a new one).
- Phone trust, firewall and troubleshooting: [PHONE_ACCESS.md](PHONE_ACCESS.md).
- Keep Ollama running (`ollama app.exe` or `ollama serve`) before starting.

## 5. Useful settings (environment variables)

| Variable | Default | Effect |
|---|---|---|
| `WOL_IMAGE_EMBEDDINGS` | `1` | `0` turns off CLIP appearance search; everything else keeps working |
| `WOL_WHISPER_DEVICE` | `auto` | `auto`, `cpu` or `cuda` for Whisper |
| `WOL_ARABIC_WHISPER` | Small | `base` keeps Whisper Base for selected Arabic |
| `WOL_KEYFRAME_INTERVAL` | `20` | Seconds between stored keyframes (tests use 2) |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama address |

## 6. Other setups

- **Legacy single-image development server** (no database, loopback only): `.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`, then `/docs`, `/test` or `/health`. See [backend/README.md](../backend/README.md).
- **Backend on Karim's Mac** (optional alternative to the Windows laptop): [MAC_M4_SETUP_KARIM.md](MAC_M4_SETUP_KARIM.md) and [IOS_PHONE_PAIRING.md](IOS_PHONE_PAIRING.md) (`tools/start_native_mac.py`).
- **Integration guide and verification tools:** [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md).
- **Reproducing measurements:** each evidence document ends with its commands. Benchmarks use a separate test backend on port 8453 with a throwaway key (`PERFORMANCE.md` §10).
