# Mac M4 backend integration investigation

Date: November 23, 2026. Research only; no backend installation, model download,
service startup, database connection, trust change or implementation edit was performed.

## Findings that affect the next step

The full-system branch and Mac-specific guide exist. The hardware is a plausible
16 GB Apple Silicon target for a controlled, single-session trial, but the complete
system is not installed or verified on this Mac. The present frontend cannot use
the integrated authenticated media APIs just by saving a server URL.

Two concrete blockers precede a physical-phone full-system trial:

1. **Mac launcher portability defect.** `tools/local_app.py:62` uses
   `creationflags=subprocess.CREATE_NO_WINDOW` in the isolated OCR preflight.
   That constant does not exist on this Mac (verified using Python 3.12).
   When `WOL_OCR_PYTHON` is set as the guide requires, this expression raises
   `AttributeError`; the surrounding handler catches only OSError/TimeoutExpired.
   The outer launcher catches/sanitizes the failure and exits. This contradicts
   the guide's statement that the Python launcher contains no Windows-specific code.
   Ahmad should approve a portable guard, such as `getattr(subprocess,
   "CREATE_NO_WINDOW", 0)`, followed by a Mac regression test. No fix was applied.
   The real OCR bridge already guards its Windows flags with `os.name == "nt"`.
2. **Current iOS client lacks session authorization/pairing.** In integration mode
   the backend protects even legacy `/ask`, `/transcribe`, `/assistant/ask` with
   session bearer authorization and `X-WOL-Session`. The current app sends neither.
   `/health` can succeed while Send to AI receives 401. Native HTTPS streaming,
   session joining and scoped voice adapters exist on Ahmad's branch, but are not
   in this frontend working tree. Preserve the redesign and coordinate those
   functional changes separately; do not disable auth or overwrite the frontend.

Additional setup corrections and resource limits are detailed below.

## 1. Exact Git evidence and source scope

| Item | Observed |
| --- | --- |
| Remote | `https://github.com/Ahmadhammoud5/WorldOutLoud.git` |
| Exact branch | `integration/full-system` (slash, not a hyphenated guess) |
| Remote-tracking ref | `origin/integration/full-system` |
| Latest inspected commit | `a28bb251abe82fa74ca8d8eb551690b4e9d4a8be` |
| Author/date | Ahmad; November 23, 2026, 11:17:03 +02:00 |
| Commit subject | `feat: blind-first speech priority, hazard tracker and memory improvements` |
| Fetch result | Successful; remote ref advanced from `1d54c8d` to `a28bb25` |
| Preserved local branch/HEAD | `feature/karim-ios-ocean-frontend` / `8c48730` |
| Mac-specific document | `docs/MAC_M4_SETUP_KARIM.md` |

Remote branch inventory after fetch: `origin/main`, `origin/develop`,
`origin/feature/ahmad-ai-backend`, `origin/feature/karim-ios-ocr-dashboard`,
`origin/feature/mira-vision-db`, `origin/integration/full-system`;
`origin/HEAD` points to main. No other similarly named integration branch appeared.

Inspected using `git show`, `git ls-tree`, `git grep` and read-only diffs; no switch,
merge, rebase, reset, commit or push. Documentation and implementation refer to the
frozen commit above, not an assumed future branch tip. Older paragraphs in README,
API, performance and handoff files describe earlier milestones; recent additions
and actual code take precedence where they disagree.

Primary repository references:

- [Mac M4 setup guide](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/docs/MAC_M4_SETUP_KARIM.md)
- [Shared API reference](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/docs/ASSISTANT_API.md)
- [Integration/HTTPS/pairing guide](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/docs/INTEGRATION_GUIDE.md)
- [Launcher](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/tools/local_app.py), [security middleware](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/backend/main.py),
  [session routes](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/backend/integration/routes.py)
- [OCR bridge](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/backend/integration/ocr_bridge.py),
  [integration service](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/backend/integration/service.py)
- [Model provisioning](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/tools/integration/provision_models.py),
  [assistive provisioning](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/tools/integration/provision_assistive_models.py)
- [Local speech](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/docs/LOCAL_SPEECH.md), [performance evidence](https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be/docs/PERFORMANCE.md)

## 2. Ahmad's documented installation order

The Mac guide explicitly says the complete backend was tested on Windows 11 /
RTX 3060, **not macOS**. Its Mac instructions are proposals, not Mac acceptance.

| Guide step | Instruction, in documented order |
| --- | --- |
| B.1 | Xcode tools, Homebrew Git/Python 3.13/Python 3.12/Node/PostgreSQL 17/mkcert/nss; install Ollama app. |
| B.2 | Clone/switch to integration/full-system and fast-forward pull. Not appropriate inside this dirty frontend checkout. |
| B.3 | Create backend `.venv` with Python 3.13; install requirements; pip check. |
| B.4 | Install CPU Torch/Ultralytics runtime into `data/runtime/detection` using no-deps binary wheels. |
| B.5 | Optional Piper/pathvalidate runtime in `data/runtime/tts`. |
| B.6 | Separate Python 3.12 OCR environment and OCR pins. Existing validated OCR must be reused/preserved here. |
| B.7 | Start Homebrew PostgreSQL 17, create role/database, test SQL. |
| B.8 | Create private `.env`; explicitly use PostgreSQL port 5432, not default 5433. |
| B.9 | Start Ollama and explicitly pull exact Qwen tag if missing. |
| B.10 | Provision YOLO/OCR, privacy/pose/door/embedding/browser models, optional Piper, required Whisper Base, optional Small. |
| B.11 | Trust a local mkcert CA and generate `desktop-cert.pem` / `desktop-key.pem` for localhost. |
| B.12 | npm ci/build; export runtime variables; preflight/start Python launcher on 8443. |
| B.13 | Open dashboard, grant browser camera/mic, consent, Start Live, inspect diagnostics. |

Section G separately describes physical-iPhone LAN TLS, CA trust, non-loopback
Uvicorn and session pairing. Its claim that native production streaming remains
disabled is stale for the inspected integration code: `CameraStreamingModel.observe`
installs HTTPS transport after joining a session. It remains true for the **current
frontend branch**, which has only unavailable/development mock transport.

The exact documented shell command blocks are included in Appendix A below.
They are not endorsed as an unmodified copy/paste recipe for this dirty checkout.

## 3. Backend architecture, services and acceleration

| Layer | Implementation/version or requirement | Required/optional and Mac assessment |
| --- | --- | --- |
| HTTP backend | FastAPI 0.162.0, Starlette 1.10.0, Pydantic 2.14.2, Uvicorn 0.54.0; app metadata version 0.3.0 | Required; Python 3.13 backend environment. |
| Vision reasoning | Ollama Python client 0.6.3 → local Ollama daemon, `qwen3-vl:4b-instruct` | Required for VLM answers; Apple GPU through Ollama, not CUDA. |
| Speech recognition | faster-whisper 1.2.1 / CTranslate2 4.8.4, local Whisper Base | Required; branch auto/cpu/cuda selection yields CPU INT8 on this Mac; four CPU threads. |
| Arabic routing | Explicit Arabic hint can select local Whisper Small; automatic/en/fr use Base | Optional additional model; fallback is reported. Start with Base to reduce memory pressure. |
| Images/audio | Pillow 13, NumPy 2.5.4, OpenCV 5, PyAV 19.0.2 | Required backend validation/processing. Separate FFmpeg executable is optional. |
| Detection | Torch 2.14.0, torchvision 0.29.2, Ultralytics 8.4.212, YOLO26n | Required for complete awareness demo; integration explicitly selects CPU. |
| Privacy | OpenCV YuNet + YOLO26n-pose | Mandatory for integrated startup; missing privacy files stop startup. Pose uses CPU Torch. Redaction is not face recognition or a completeness guarantee. |
| OCR | PaddlePaddle 3.3.0 / PaddleOCR 3.7.0 / PaddleX 3.7.2; PP-OCRv5 mobile | Required for text memory; Python 3.12 isolated CPU process via WOL_OCR_PYTHON. Do not mix with backend NumPy/OpenCV. |
| Visual memory | Mira PostgreSQL tables plus additive wol_* session/event metadata; psycopg binary | Required for integrated mode. Homebrew PG17 recommended; PG18 was used on Windows. Docker PG17 is an alternative, not another required service. |
| Event enrichment | YOLOE-26n door association; multilingual-E5-small int8 ONNX | Optional. E5 uses CPUExecutionProvider; ARM execution of that export still needs a smoke test. Errors/missing enrichment remain explicit/lexical rather than invented evidence. |
| Server TTS | Piper 1.8.0, French siwis and Arabic kareem, ONNX Runtime CPU | Optional browser fallback; native iPhone AVSpeechSynthesizer needs no Piper backend voice. |
| Dashboard | React 19.3.1, TypeScript 7.0.2, Vite 8.3.8; MediaPipe tasks-vision 1.1.1 | Build with supported Node; served at backend /dashboard/. BlazeFace/WASM supports masked browser preview, not native iOS capture. |
| TLS | mkcert-generated/trusted local certificates | Required for documented integrated browser/phone access; no ATS/certificate bypass. |

The integrated flow accepts sampled JPEG uploads, checks timing/quality, redacts
faces, produces awareness, and selects bounded visual-memory candidates. OCR and
memory work are offloaded; scoped speech requests reuse Whisper, retrieval and
Qwen. The code has real session/frame/history/search APIs, **not** WebRTC, RTSP or
HLS. Optional NDJSON streams answer sentences, not camera video. The current
single-image APIs remain present with compatible multipart/JSON shapes, but
integration mode changes their authorization requirements.

Run one Uvicorn process with one worker and no reload for real sessions. Native
inference is not forcibly stopped by client cancellation; admission/backpressure
remains bounded. Sessions are scoped capabilities, expire after 15 minutes,
keep at most 100 selected frames and 100 answers, and require consent/deletion.
Current evidence in code is at most 3 seconds old at selection; older initial
API paragraphs still say 5 seconds. Acknowledged uploads need not be stored
frames. Do not infer privacy, accuracy or navigation safety from successful calls.

## 4. Full declared dependency inventory

These are the exact declared backend requirements and all explicitly requested
runtime packages, not a newly resolved transitive lock. Several dependencies are
unpinned; OCR's manifest explicitly is not a complete transitive lock. No pip
resolver, package installation or model inference was run during this review.

### Backend requirements.txt (exact inspected contents)

```text
annotated-doc==0.0.5
annotated-types==0.8.0
anyio==4.15.1
av==19.0.2
certifi==2026.10.23
click==8.5.0
colorama==0.4.6
ctranslate2==4.8.4
fastapi==0.162.0
faster-whisper==1.2.1
filelock==4.2.4
flatbuffers==25.12.19
fsspec==2026.9.0
h11==0.16.0
hf-xet==1.7.1
httpcore==1.0.9
httpcore2==2.16.0
httpx==0.28.1
httpx2==2.16.0
huggingface_hub==2.4.0
idna==3.20
numpy==2.5.4
ollama==0.6.3
onnxruntime==1.31.1
opencv-python==5.0.0.93
opentelemetry-api==1.45.2
packaging==26.3
protobuf==7.36.2
pydantic==2.14.2
pydantic_core==2.50.2
PyYAML==6.0.3
starlette==1.10.0
tokenizers==0.23.3
tqdm==4.70.1
truststore==0.10.5
typing-inspection==0.4.4
typing_extensions==4.16.0
uvicorn==0.54.0
python-multipart==0.0.33
Pillow==13.0.0
psycopg[binary]>=3.2,<4
```

### Separate OCR requirements (exact inspected contents)

```text
# Tested top-level runtime pins: CPython 3.12, macOS ARM64 CPU.
# This is not a full transitive lock; use a separate OCR environment.
paddlepaddle==3.3.0
paddleocr==3.7.0
paddlex==3.7.2
numpy==2.3.5
Pillow==13.0.0
opencv-contrib-python==4.10.0.84
python-bidi==0.6.12
```

### Detection target directory

The guide explicitly requests:

```text
torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212
ultralytics-thop matplotlib requests psutil polars polars-runtime-32 nvidia-ml-py
sympy networkx jinja2 MarkupSafe mpmath contourpy cycler fonttools kiwisolver
pyparsing python-dateutil six charset-normalizer urllib3 setuptools
```

Installed with `--target data/runtime/detection --no-deps --only-binary=:all:`.
No-deps deliberately avoids shadowing backend NumPy/OpenCV, but is not proof the
manual dependency closure is complete; verify imports and pip check with the
configured PYTHONPATH after an approved install. nvidia-ml-py is in the documented
package list; it does not provide CUDA/Metal acceleration or require NVIDIA drivers
for the CPU path. Do not install CUDA or NVIDIA drivers on this Mac.

Optional TTS target: `piper-tts==1.8.0 pathvalidate==3.3.1`; existing backend
ONNX Runtime is reused. Use the separate `data/runtime/tts` target, not global pip.

### Other manifests: alternatives/evaluation, not additional app requirements

- `requirements/mira/core.txt`: numpy>=1.26,<3; opencv-python>=4.10,<6;
  psycopg[binary]>=3.2,<4 (already covered by backend requirements).
- `models.txt`: core + ultralytics>=8.4,<9 + rfdetr>=1.3,<2. The app's chosen
  detector is YOLO; do not install RF-DETR just because this evaluation manifest
  lists it, and do not provision RF-DETR weights.
- `semantic.txt`: historical disabled OpenCLIP experiment, no extra package;
  this is separate from the newer integration E5 ONNX implementation.
- `coco.txt`: models + pycocotools>=2.0.8,<3 + psutil>=6,<8; evaluation only.
- `report.txt`: python-docx>=1.1,<2; optional Word report generator only.
- Docker Compose: only `postgres:17`, host loopback 5433 → container 5432,
  persistent volume. Native Homebrew PostgreSQL avoids needing Docker here.

### Dashboard package.json (exact declared versions)

```json
{
  "name": "worldoutloud-dashboard", "version": "0.1.0", "private": true, "type": "module",
  "scripts": { "dev": "vite --host 127.0.0.1", "typecheck": "tsc --noEmit", "test": "vitest run", "test:watch": "vitest", "build": "npm run typecheck && vite build", "preview": "vite preview --host 127.0.0.1" },
  "dependencies": { "@mediapipe/tasks-vision": "1.1.1", "react": "19.3.1", "react-dom": "19.3.1" },
  "devDependencies": { "@testing-library/jest-dom": "7.0.1", "@testing-library/react": "16.3.3", "@testing-library/user-event": "14.6.10", "@types/react": "19.3.0", "@types/react-dom": "19.3.0", "@vitejs/plugin-react": "6.3.0", "axe-core": "4.14.0", "jsdom": "31.0.1", "typescript": "7.0.2", "vite": "8.3.8", "vitest": "5.1.0" }
}
```

Use its committed package-lock.json with npm ci. Node 26.11.1 already satisfies
the guide's Node 22.22.2+ / 24.15+ / 26+ requirement; do not change the lockfile to
hide engine errors or use the current branch's mock dist as the integrated app.

## 5. Required model inventory and storage

Sizes below are the guide's Windows-checkout estimates, not measurements of
Mac resident memory or current network download totals.

| Model | Approximate size | Scope and local availability |
| --- | --- | --- |
| qwen3-vl:4b-instruct | 3.6 GB | Required; exact Ollama tag absent in checked local locations. |
| Systran/faster-whisper-base | 142 MB | Required; four model/config/tokenizer/vocabulary files absent. |
| Systran/faster-whisper-small | 464 MB in table, ~484 MB in step B.10 | Optional Arabic hint; absent. Treat as ~0.46–0.48 GB, not a precise download promise. |
| yolo26n.pt | 5.5 MB | Awareness detection; absent. |
| PP-OCRv5_mobile_det + en/latin/arabic mobile recognizers | 28 MB in guide | All four local export directories have the three required nonempty files. Existing entire models/ocr tree is ~129.5 MB (307 files, includes other assets); not directly comparable to the guide's selected exports. |
| YuNet face_detection_yunet_2023mar.onnx | 0.23 MB | Mandatory privacy; absent. |
| yolo26n-pose.pt | 7.9 MB | Mandatory privacy; absent. |
| yoloe-26n-seg-pf.pt | 16 MB | Optional door/event association; absent. |
| multilingual-e5-small int8 ONNX + tokenizer | 130 MB | Optional semantic ranking; absent. |
| BlazeFace + MediaPipe WASM | ~14 MB | Browser smooth masked preview; must be provisioned in integration checkout. |
| fr_FR-siwis-medium / ar_JO-kareem-medium | ~121 MB combined | Optional Piper voices; not provisioned here. |

Guide total: ~4.5 GB models plus ~2–3 GB Python environments. Reserve roughly
10–15 GB free for setup, dependency/build caches and initial database growth
(**planning allowance**, not a measured install size); database/WAL/backups grow
beyond it. About 154 GiB free was observed on the current volume. Do not download
WIDER FACE, COCO, Commons/FLEURS datasets, audit videos or RF-DETR for normal use.
Normal startup does not provision weights. Explicit provisioning can download
multiple optional models at once; review the tool's inventory first.

## 6. Apple Silicon compatibility and 16 GB assessment

The local probe reports ARM64, 17,179,869,184 bytes RAM (16 GiB), model Mac16,1,
CPU string **Apple M4**, macOS 27.0.1. The user described an M4 Pro; verify the chip
in About This Mac before using Pro-specific performance expectations. Both are
Apple Silicon, but this inspection must not silently call the observed chip M4 Pro.

- Ollama officially supports Apple M-series CPU/GPU execution on macOS 14+.
  Its Metal path is appropriate here; actual model placement/latency is untested.
  [Official Ollama macOS requirements](https://github.com/ollama/ollama/blob/main/docs/macos.mdx).
- The branch explicitly runs YOLO/pose on CPU and E5/Piper with ONNX CPU execution;
  no Python MPS path is enabled. PaddleOCR's existing ARM64 CPU environment is
  retained. No NVIDIA component is necessary for those paths.
- The Mac guide's blanket claim that CTranslate2 has no MPS backend is outdated
  relative to upstream documentation: an experimental explicit `device="mps"`
  path is documented. **This branch still validates only auto/cpu/cuda and selects
  CPU on this Mac.** Do not set WOL_WHISPER_DEVICE=mps, change runtimes or promise
  GPU Whisper without a separate approved implementation/evaluation.
  [CTranslate2 hardware support](https://github.com/OpenNMT/CTranslate2/blob/master/docs/hardware_support.md).
- PyPI lists compatible Mac ARM64 wheels for the exact Torch 2.14.0,
  torchvision 0.29.2, CTranslate2 4.8.4 and ONNX Runtime 1.31.1 versions. This
  narrows architecture risk but does not validate the whole pinned environment.
  [Torch](https://pypi.org/project/torch/2.14.0/),
  [torchvision](https://pypi.org/project/torchvision/0.29.2/),
  [CTranslate2](https://pypi.org/project/ctranslate2/4.8.4/),
  [ONNX Runtime](https://pypi.org/project/onnxruntime/1.31.1/).
- The guide's Piper-wheel uncertainty can be narrowed: PyPI lists
  `piper_tts-1.8.0-cp39-abi3-macosx_11_0_arm64.whl`. Availability does not establish
  French/Arabic inference or audible quality on this Mac.
  [Piper 1.8.0 files](https://pypi.org/project/piper-tts/1.8.0/).
- Optional E5's filename mentions avx512_vnni (x86 optimization). The branch uses
  ONNX CPUExecutionProvider; do not assume the export executes correctly on ARM
  solely from ONNX Runtime wheel support. Validate with a real embedding request.
- Another Mac memory caveat: SC_AVPHYS_PAGES is absent from this Python's sysconf
  names (verified). The branch catches that failure and returns unknown memory;
  Windows commit telemetry is also unavailable. Thus the optional Small guard
  lacks reliable physical/commit headroom information here. Start with Base,
  monitor actual memory pressure, and ask Ahmad to review the guard before Small.
- GPU budget and power diagnostics are Windows-oriented. nvidia-smi absence is
  handled, but battery telemetry returns unknown on macOS; do not infer a charge
  state or port RTX 3060 timings to this Mac.

**Reasoned assessment, not a benchmark:** 16 GB is plausible for one 4B Qwen,
CPU Whisper Base, CPU CV/OCR, PostgreSQL and one browser session, but is tight
under concurrent Xcode/simulator/browser use. Qwen's runtime exceeds its 3.6 GB
file size because of buffers/context. The branch's Windows full-system record
reports ~5.23 GB GPU usage, ~1.4–1.77 GB backend process working sets, Chrome
~1.9 GB, and as little as 0.34 GB free host RAM on a 16 GB Windows machine. Those
are separate Windows memory domains, not an exact Mac total; on Apple Silicon,
CPU/GPU share memory and macOS/Xcode compete for it. Do not guarantee fit or latency.

Prefer a physical iPhone rather than a simulator during full inference, close
unused simulators/heavy apps, use one session/worker, Base first and one browser
tab. Defer Small/Piper/semantic enrichment until baseline measurements. Plug into
power and record cold/warm latency, swap/memory pressure and sustained CPU load.
Avoid replacing the 4B model with a larger model. Optional-stage reductions must
be reported as incomplete features, not a successful complete-system demo.

## 7. Local read-only inventory

| Requirement | Result on this Mac | Action after approval |
| --- | --- | --- |
| Homebrew | 7.0.9 | Reuse. No installer/update executed. |
| Xcode/toolchain | Xcode 27.2, active /Applications/Xcode.app/Contents/Developer | Reuse signing/tools. |
| Git | Homebrew 2.55.0 installed | Reuse existing authorized remote. |
| Python default | /usr/bin/python3 = 3.9.6 | Do not use for backend/OCR; do not modify it. |
| Python 3.13 | Not on PATH and no Homebrew python@3.13 keg found | Install ARM64 3.13 into Homebrew, create separate backend venv. |
| Python 3.12 | 3.12.15 ARM64, Homebrew | Reuse. |
| Existing OCR environment | .venv-ocr, Python 3.12.15; exact eight OCR pins installed | Preserve; metadata checked without importing model frameworks/inference. |
| Existing OCR models | Required detection + en/fr/ar export files present | Preserve; verify/copy approved exports into isolated backend checkout later. |
| Node/npm | Node v26.11.1, npm executable present | Node meets guide. Rebuild the integration dashboard from its own lockfile. |
| Ollama | No CLI on PATH, no /Applications/Ollama.app, no default model manifests | Install/start only after approval; custom undiscovered installations are not ruled out. |
| PostgreSQL server | Homebrew PG17/18 and Docker not found | Prefer native Homebrew PG17; do not assume an unrelated database server is the project server. |
| PostgreSQL client | Homebrew libpq/psql 18.6 exists under /opt/homebrew/opt/libpq/bin | Client is not a server; psql is not on current PATH. |
| Backend .venv | Absent in this checkout | Create in an isolated integration checkout, not current frontend. |
| FastAPI/Whisper/ONNX/psycopg | Not installed in inspected Homebrew 3.12/global or OCR env; no backend venv | Install declared requirements into new 3.13 environment. Other unrelated environments were not exhaustively searched. |
| Torch/torchvision/Ultralytics | Not installed in inspected envs; no detection target | Install isolated target only. |
| PaddlePaddle/PaddleOCR/PaddleX | 3.3.0 / 3.7.0 / 3.7.2 in existing .venv-ocr | Already matches guide; do not recreate or contaminate environment. |
| mkcert and expected TLS files | mkcert not on PATH; expected desktop/server PEMs absent | Explicit later CA trust/certificate setup; preserve any unrelated certificates. |
| FFmpeg CLI | Not on PATH | Optional; no need to install just for backend PyAV. |
| Dashboard dist | Present for current frontend checkout | This is not proof of an integrated dashboard build; do not reuse it across branches. |
| Disk | ~154 GiB available | Adequate space for documented resources; no cleanup performed. |

No secrets, private .env contents, certificate keys, recordings or stored media
were read or printed. Version/package metadata and expected file existence were
checked only. This report does not claim a running backend, inference success,
OCR accuracy or iPhone integration on this Mac.

## 8. Environment configuration and API inventory

The database class reads POSTGRES_* from process environment, then root .env.
Other WOL_*, Ollama and offline flags must be exported; copying .env alone does
not configure them. The example file contains only POSTGRES_DB/USER/PASSWORD;
add explicit host/port privately for native PostgreSQL.

| Setting | Documented/default role |
| --- | --- |
| POSTGRES_HOST/PORT/DB/USER/PASSWORD | Default host 127.0.0.1, port 5433, database/user worldoutloud; native PG uses explicit 5432. Never put real password in report/source. |
| OLLAMA_HOST | Default http://127.0.0.1:11434; keep daemon private. |
| OLLAMA_TIMEOUT_SECONDS | Default 180, positive finite. |
| FRAME_RETRIEVAL_TIMEOUT_SECONDS | Default 10, positive finite. |
| WOL_INTEGRATION_ENABLED | Must be 1 for full system; absent preserves legacy stateless mode. |
| WOL_API_KEY | Server/operator secret, at least 32 characters; generate privately. Never put on phone. |
| WOL_LOCAL_ORIGIN | Exact https://localhost:8443 for loopback launcher only; **unset on LAN server**. |
| WOL_OCR_PYTHON | Absolute path to isolated Python 3.12 OCR interpreter. |
| WOL_DETECTOR / WOL_OCR_ENABLED | yolo26n / 1 for complete demo; none / 0 explicitly disable features for partial tests. |
| WOL_WHISPER_DEVICE | auto/cpu/cuda; use cpu or auto on this Mac, not mps/cuda. |
| WOL_WHISPER_MODEL / WOL_ARABIC_WHISPER | base primary; small Arabic by default; propose base/base initial memory-conservative trial. |
| HF_HUB_OFFLINE / HF_DATASETS_OFFLINE / TRANSFORMERS_OFFLINE | 1 during runtime after provisioning, not an instruction to fetch missing models. |
| PADDLE_PDX_DISABLE_MODEL_https://github.com/Ahmadhammoud5/WorldOutLoud/blob/a28bb251abe82fa74ca8d8eb551690b4e9d4a8be_CHECK | True; local-only configured exports. |
| PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT | False; existing Windows workaround, CPU OCR environment remains isolated. |
| OMP_NUM_THREADS / PYTHONUTF8 | Guide values 1 / 1. |
| YOLO_CONFIG_DIR / YOLO_OFFLINE | Project data/runtime/ultralytics / 1. |
| PYTHONPATH | macOS colon-separated TTS target, detection target, repository root. Not injected into OCR subprocess. |
| WOL_TORCH_THREADS | Optional positive thread count; no Mac-calibrated recommendation yet. |
| WOL_KEYFRAME_INTERVAL | Default 20 seconds for text-free keyframes; leave unchanged for baseline. |
| WOL_CUDA_LIBS | NVIDIA/Windows library discovery; irrelevant here, do not add CUDA paths. |

| Endpoint family | Actual branch support |
| --- | --- |
| GET /health | Public {status:ok}; HTTP liveness, not model readiness. |
| POST /ask | image file + question form text; integration requires session bearer + X-WOL-Session. |
| POST /transcribe | audio file; same integration auth requirements. |
| POST /assistant/ask | audio + image files; same integration auth; existing fields/detail forms preserved. |
| POST /sessions | Operator bearer; JSON consent:true and OCR language; returns session UUID/token/expiry/protocol 1.0. |
| GET/DELETE /sessions/{sid} | Session bearer; status or revoke/delete owned evidence. |
| POST /sessions/{sid}/frames | JPEG + sequence + sampled_at (+ optional camera_facing), session bearer; real sampled ingestion. |
| GET /sessions/{sid}/live | Authorized recent redacted JPEG. |
| GET /sessions/{sid}/frames and /frames/{fid}/image | Scoped text/objects/time search and stored image fetch. |
| GET /sessions/{sid}/questions | Scoped question/answer history. |
| POST /sessions/{sid}/assistant/ask | Audio + current/historical/auto mode; optional snapshot/frame_id/language_hint; JSON by default, opt-in NDJSON sentences. |
| POST /sessions/{sid}/speech | Authorized stored question/alert/fixed phrase → bounded Piper WAV, optional fallback. |
| POST /sessions/{sid}/language | Explicit en/fr/ar OCR language. |
| GET /sessions/{sid}/runtime | Placement/timing/power diagnostics, not a global /runtime route. |
| POST /sessions/{sid}/prepare or /prefetch | Warm/pre-encode helpers, authorized. |
| /local/bootstrap, /local/session | Loopback-only browser bootstrap/cookie/CSRF; not an iPhone authentication mechanism. |
| /dashboard/, /docs, /openapi.json, /test | Static UI/docs/development surfaces; dashboard must be built before mount. |

These tables summarize inspection, not a competing specification. Consult the
shared API document and actual route code for exact validation and limits.

## 9. Compatibility with the existing ocean frontend

Inspected current BackendURLStore/BackendURLValidation, HealthClient,
AskAPIClient, AssistantAPIClient, ConfiguredAssistantService, HTTPTransport,
AssistantReply, FrameStreamingTransport, CameraStreamingModel and project plist
settings without modification.

The app stores only its HTTPS backend origin in UserDefaults under
`backendBaseURL`. It rejects HTTP, credentials, paths other than root, query and
fragment. It uses ephemeral URLSession, no persistent cookies/cache and refuses
media redirects. The camera sends upright JPEG bytes. Combined asks send M4A
`audio/mp4` and JPEG `image/jpeg` as multipart `audio` and `image`; typed asks
send multipart `image` and UTF-8 `question`. Returned text/model/language/timings
are decoded as JSON; the native Apple speech service displays/speaks answers
only when requested. Unknown additive JSON keys do not themselves break Codable.
There is no current auth/session UI or credential transport.

| iOS feature | Expected API | Integration backend support | Compatible? | Required action |
| --- | --- | --- | --- | --- |
| Save server URL | HTTPS origin in UserDefaults | LAN/local trusted HTTPS | Yes, URL format only | Supply reachable matching-TLS origin, no /dashboard or API path. |
| Test Connection | GET /health, {status:ok} | Same public response | Yes, liveness only | Do not equate reachable with authenticated or model-ready. |
| Camera preview | Local AVFoundation session | No server needed | Yes, local | Unchanged. Preview alone sends no stream. |
| Snapshot voice question | POST /assistant/ask, audio+image multipart, JSON fields | Same wire fields; now session auth in integration mode | **No, as-is in full mode** | Later add approved in-memory pairing and authenticated transport; reuse branch adapters without overwriting UI. |
| Typed snapshot question client | POST /ask image+question | Body/answer model shape retained; now authenticated | **No, as-is in full mode** | Session bearer + X-WOL-Session; current typed client exists even though main camera UI uses voice. |
| Home voice recording | Temporary local file, no upload/transcription | /transcribe exists but app does not call it here | Local workflow only | Do not claim Home voice accesses backend. |
| Standalone transcription | No current UI/client call | POST /transcribe | Not wired | Future explicit workflow only if needed. |
| Speak/Stop/Replay en/fr/ar | Native AVSpeechSynthesizer, answer JSON | JSON text retained; Piper optional for browser | Compatible after authorized answer | Keep native speech; no server TTS installation required for phone playback. |
| Camera streaming | Current default unavailable; Debug mock is in memory | Real POST /sessions/{sid}/frames sampled HTTPS | **No, current client lacks adapter/pairing** | Coordinate future HTTPSFrameStreamingTransport + credentials + UI integration and device testing. |
| Live-backed voice | Current recording pairs one snapshot | Scoped audio-only ask with fresh live frame | **No** | Session API + continuing sender + explicit stream-evidence workflow, separately authorized change. |
| Historical memory/search/history | No current native history UI | Session frame/event search and historical asks | Backend code exists, not exposed by current app | Use integrated dashboard first; native UI later if requested. |
| Sentence-streamed answers | Current client expects one JSON response | Opt-in stream=true NDJSON | Not implemented/needed for compatibility default | Keep default JSON unless deliberately implementing streaming decoder/playback. |
| Pairing/auth | No current capability support | Operator creates, session token scopes requests | **No** | Use authenticated in-memory pairing; never send/store operator key in phone or UserDefaults. |

Ahmad's branch contains SessionHTTPTransport (adds bearer/X-WOL-Session and rewrites
assistant asks to scoped route), BackendConfiguration.joinSession, HTTPS frame
transport, stream-evidence settings and joining UI. Source inspection does not
establish those changes compile/run on the Mac or phone. There are 15 changed
mobile files relative to committed local HEAD; this dirty redesign overlaps Views
and project references. Do not blindly merge/switch/cherry-pick over local edits.

Running WOL_INTEGRATION_ENABLED unset can preserve the legacy API for a separate
loopback development test, but that is not the full system. Do not expose the
unauthenticated legacy mode to a LAN merely to bypass the missing phone adapter.

## 10. Safe installation plan — proposals only, approval required

Estimated complexity: **moderate to high**, because this is a multi-environment,
model/database/TLS setup plus a known launcher bug and a separate native-client
integration task. It is not solved by one pip command or entering the Mac IP.
No reliable Mac timing or completion-time promise is available.

### Recommended execution order (after a separate approval)

1. Confirm chip/hardware and choose initial Base-only, one-session scope. Agree
   consent, authorized retrieval scope and retention/deletion for real data.
2. Have Ahmad approve/fix the launcher portability issue, or approve a documented
   direct-Uvicorn authenticated deployment path. Do not edit teammate code now.
3. Use a new isolated checkout of the inspected integration commit; keep the
   current frontend branch, worktree, signing and OCR environment in place.
4. Install only missing system tools; verify Python 3.13 ARM64 and current Node.
5. Create new backend .venv; install exact root requirements and detection target.
   Check dependency compatibility/imports before large model downloads. Piper is
   optional initially. Never global pip or OCR requirements inside backend .venv.
6. Reuse the existing OCR interpreter (`<main checkout>/.venv-ocr/bin/python`) for subprocess
   execution after verifying imports from the isolated checkout. Copy/verify the
   four approved OCR exports into that checkout's models/ocr only after approval;
   the extractor's default model root follows source checkout, not interpreter.
7. Run npm ci **before** provision_assistive_models, then provision required
   weights/assets and optional features chosen explicitly. Build dashboard **after**
   copying MediaPipe WASM. The guide's B.10-before-B.12 order can miss WASM:
   browser_assets() copies only if node_modules/@mediapipe/tasks-vision/wasm exists,
   otherwise silently proceeds. npm ci alone later does not perform this copy.
8. Set up native PG17 role/database and private .env, explicitly port 5432. Keep
   database and Ollama on loopback. Do not reuse private observations accidentally.
9. Generate/trust local TLS only after user approval; preserve existing PEMs.
   Verify that the approved Qwen/Whisper/YOLO/privacy inventory from step 7 is
   complete; do not repeat downloads or overwrite existing verified files.
10. Export runtime configuration and preflight after the approved fix. Note that
    --check constructs Database(), which can create tables; it is not a purely
    read-only check and was deliberately not run during this investigation.
11. Run one trusted loopback HTTPS backend and the integration dashboard. Test
    real non-private signs/objects, en/fr/ar speech, auth, storage/search/deletion,
    privacy and latency. Report disabled optional stages and failures honestly.
12. Separately authorize/review integration of the session/HTTPS adapters into the
    preserved ocean frontend, including relevant unit/UI tests. No change today.
13. Only after desktop acceptance, configure a consenting private-LAN TLS listener
    and iPhone trust, pair a session and run physical iPhone 15 Pro acceptance.

### Proposed adaptations (not commands executed during research)

Separate checkout rather than the guide's switch inside the existing repository:

```bash
git clone --branch integration/full-system --single-branch \
  https://github.com/Ahmadhammoud5/WorldOutLoud.git \
  ../WorldOutLoud-integration      # sibling of the main checkout
cd ../WorldOutLoud-integration
git switch --detach a28bb251abe82fa74ca8d8eb551690b4e9d4a8be
```

This is a proposed new directory, not something created now. Detached inspection
pins the researched baseline; any future fix should be coordinated on a suitable
feature branch in that separate checkout. Do not run the guide's switch/pull in
this dirty frontend tree.

Only missing system tools, with no global Python package changes:

```bash
brew install python@3.13 postgresql@17 mkcert
brew install --cask ollama
```

The guide additionally installs git/python@3.12/node/nss. The first three already
exist here; nss is relevant if an NSS/Firefox trust store is needed. Reuse existing
OCR rather than rerunning python3.12 -m venv over it. Prefer explicit interpreter
and PostgreSQL keg paths if tools are not linked into PATH.

Model/browser ordering adjustment:

```bash
(cd web/dashboard && npm ci)
# After approved runtime/model provisioning and reuse of existing OCR exports:
.venv/bin/python -m tools.integration.provision_models
.venv/bin/python -m tools.integration.provision_assistive_models
(cd web/dashboard && npm run build)
```

These provisioners can fetch large/optional assets; review their inventory and
approve downloads first. Existing model hashes can mismatch a newer upstream
revision; the fetcher preserves them and errors. Do not overwrite to force a pass.

Initial resource-conservative additions to the guide's exports:

```bash
export WOL_OCR_PYTHON="$PWD/../WorldOutLoud/.venv-ocr/bin/python"   # the main checkout's OCR venv
export WOL_WHISPER_DEVICE=cpu
export WOL_WHISPER_MODEL=base
export WOL_ARABIC_WHISPER=base
```

Arabic still uses Base in that baseline and may be less accurate; Small is a later
explicitly measured option, not an invisible fallback presented as Small quality.
When pairing from iPhone, use the authenticated LAN command below, not the local
bootstrap launcher. Do not expose WOL_API_KEY or echo its generated value.

## 11. Physical iPhone connectivity plan

Observed Wi-Fi interface: en0; LAN address at inspection: **192.168.1.105**;
Bonjour local hostname: **Karims-MacBook-Pro.local**. Addresses can change; these
are observations, not hardcoded app configuration or connectivity guarantees.

Read the current values later with:

```bash
networksetup -listallhardwareports
ipconfig getifaddr en0
scutil --get LocalHostName
```

Use the consenting phone and Mac on the same reachable private LAN/Wi-Fi. Guest
network/client isolation, VPN routes or firewall policy can block peer access.
USB deployment from Xcode alone does not make the Mac's localhost the phone's
localhost. No router port forwarding, public tunnel or public deployment is needed.

### TLS and listeners, after explicit setup approval

The Python local launcher binds **127.0.0.1:8443**. It cannot serve a physical
phone. Its /local bootstrap additionally requires a loopback peer and exact
https://localhost origin; do not change its binding to expose bootstrap.

The guide's native-phone command uses Uvicorn on 0.0.0.0:8443 and matching server
PEMs. A narrower proposed binding is the current Mac LAN IP. Use one of these
server modes at a time; never two processes sharing the session database.

Documented certificate naming command (substitute actual hostname):

```bash
mkcert -cert-file data/tls/server-cert.pem \
  -key-file data/tls/server-key.pem Karims-MacBook-Pro.local
```

Proposed SAN extension if both hostname and IP will be used, preserving existing
files instead of overwriting them blindly:

```bash
mkcert -cert-file data/tls/server-cert.pem -key-file data/tls/server-key.pem \
  localhost 127.0.0.1 ::1 Karims-MacBook-Pro.local 192.168.1.105
```

Re-read the IP before issuing; DHCP changes can invalidate the IP SAN. Prefer a
resolvable stable hostname. Certificate validity, SAN, trust and actual reachability
must all be checked. Install only mkcert's **rootCA.pem certificate** on the
consenting iPhone, then explicitly enable full trust in Settings → General → About
→ Certificate Trust Settings. Never share rootCA-key.pem or any server private key.
Trust installation changes device security settings and has not been performed.
[Apple's manual certificate trust procedure](https://support.apple.com/en-us/102390).

After all services/models/configuration are ready, with WOL_API_KEY and other
exports set privately, a proposed restricted LAN startup is:

```bash
unset WOL_LOCAL_ORIGIN
export WOL_INTEGRATION_ENABLED=1 WOL_DETECTOR=yolo26n WOL_OCR_ENABLED=1
.venv/bin/python -m uvicorn backend.main:app \
  --host 192.168.1.105 --port 8443 --workers 1 \
  --no-proxy-headers --no-access-log \
  --ssl-certfile data/tls/server-cert.pem \
  --ssl-keyfile data/tls/server-key.pem
```

The guide's 0.0.0.0 variant is recorded in Appendix B; use a current verified
private interface. Allow only the intended listener/test network through the
firewall if required; do not disable the firewall globally. Never expose
PostgreSQL 5432/5433 or Ollama 11434 to the phone or internet. Stop with Ctrl+C.

### Health, pairing and app settings

1. From the Mac, verify normal TLS without -k:
   `curl --fail https://Karims-MacBook-Pro.local:8443/health`.
2. From Safari on iPhone, visit the same `/health` URL. Expect `{ "status": "ok" }`
   with no TLS warning. This confirms listener/routing/trust, not AI readiness.
3. The current app's Server Settings accepts
   `https://Karims-MacBook-Pro.local:8443` (origin only). Test Connection can work
   now after server setup; Send to AI remains blocked by missing session auth.
4. After a separately approved client integration, create a consenting session
   in the authorized dashboard using the **operator** credential on Mac only.
   Privately pair the returned session ID/token into the app's new in-memory join
   flow. Do not put tokens in URLs, reports, launch arguments or UserDefaults.
5. Start sampled camera ingestion explicitly, then ask about fresh live evidence;
   validate stored OCR/objects/history/deletion separately. Snapshot success alone
   is not proof streaming/memory worked. Native speech remains explicit.

The app already declares NSLocalNetworkUsageDescription, NSCameraUsageDescription
and NSMicrophoneUsageDescription in Debug and Release project settings. Local
Network permission must be allowed on the physical phone; check Settings → Privacy
& Security → Local Network. Direct URL connections do not imply a Bonjour discovery
browser or a multicast entitlement requirement. Browser camera/microphone permission
on the Mac is separate from native iPhone camera/mic permission.
[Apple local-network privacy guidance](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy).

HTTPS is required both by app URL validation and integration security middleware.
Keep normal URLSession certificate validation and ATS; do not add global arbitrary
loads exceptions, custom trust-all delegates, curl -k or disabled browser security.
A trusted local CA and matching TLS hostname solve the trust requirement without
weakening the transport policy. Native URLSession does not need browser CORS.

## 12. Troubleshooting and decision gates

| Symptom | Interpretation / next step |
| --- | --- |
| Python launcher exits with generic preflight failure on Mac | First resolve the unguarded CREATE_NO_WINDOW OCR probe; do not assume reinstalling models fixes code portability. |
| No matching wheel | Identify exact package/Python/ARM tag and coordinate pin changes with Ahmad. Do not switch to Intel/Rosetta or loosen pins blindly. |
| Backend imports fail after --no-deps | Check both target directories/PYTHONPATH and dependency closure, not global pip. |
| PostgreSQL connection error | Distinguish libpq client from running server; inspect approved service and explicit port 5432 vs Compose 5433. Never print DSN/password. |
| Missing Ollama tag | Start installed app; ollama list / loopback /api/tags should show exact qwen3-vl:4b-instruct. Download only after approval. |
| Missing OCR or 503 on session create | Absolute interpreter path, three nonempty export files per model, language/model-name match; validate imports/inference separately. Do not mix virtual environments. |
| No browser masks despite model download | npm ci before assistive provisioning; check copied MediaPipe WASM in public assets, rebuild dist. |
| /health works, Send fails 401 | Current app lacks scoped authorization; TLS success is not authentication. Do not disable backend checks. |
| iPhone cannot resolve/reach server | Use current LAN address or resolvable .local host, non-loopback listener, same reachable Wi-Fi, Local Network permission, SAN/trust and firewall. |
| Snapshot/live 404 or 429 | No fresh suitable evidence, clock drift or bounded busy worker; correct capture/clock/load and deliberately retry. Do not use stale frames as current. |
| French/Arabic sound absent | Check actual local voice availability. Native iOS TTS is separate from browser/Piper; missing TTS must not select a wrong-language voice silently. |
| Swap/slow Arabic/cold latency | Base first, one process/session, close unused heavy apps, measure memory/CPU/Qwen placement. Optional Small headroom telemetry is incomplete on Mac. |

Decisions needed before the next phase:

- Approve a separate integration checkout and installation scope; keep this dirty
  frontend branch intact.
- Coordinate Ahmad's launcher fix (and Mac memory/optional-model validation), or
  explicitly choose direct authenticated Uvicorn deployment instead.
- Choose initial optional stages (recommend Base first; defer Small/Piper/E5 until
  baseline measurements). The privacy models are mandatory and cannot be skipped.
- Approve CA/device trust and private-LAN listener configuration when ready.
- Separately authorize the native session/HTTPS adapter integration before claiming
  physical-phone full-system compatibility. Preserve the ocean views and signing.

No message to Ahmad was sent. No installation or implementation action is implied
by this report. Stop here pending approval.

## 13. Final preservation checks

The requested deliverable is the only newly created/modified file in this
investigation: `mobile/MAC_M4_BACKEND_INTEGRATION_REVIEW.md`. The pre-existing
frontend modifications and untracked design files were fingerprinted and checked
for preservation. Git status, active branch and diff whitespace were rechecked.
No backend/iOS source, existing frontend report, signing, environment or model
files were altered. Fetch updated Git metadata only. Nothing committed or pushed.

## Appendix A — exact documented Mac guide command blocks (not executed)

These reproduce section B commands in their original order. Apply the preservation,
portability, environment-reuse, npm/WASM ordering and LAN/auth adjustments above
before any approved execution; they are evidence of the guide, not a safe blind
installation script for the current checkout.

### Documented 1. System tools

```bash
xcode-select --install                      # skip if already installed
# Homebrew: see https://brew.sh for the official one-line installer
brew install git python@3.13 python@3.12 node postgresql@17 mkcert nss
brew install --cask ollama                  # or install the app from https://ollama.com
node --version                              # must satisfy the range in section A
python3.13 --version && python3.12 --version
```

### Documented 2. Clone the repository and switch to the integration branch

```bash
git clone https://github.com/Ahmadhammoud5/WorldOutLoud.git
cd WorldOutLoud
git switch integration/full-system          # the remote branch is tracked automatically
git pull --ff-only
```

### Documented 3. Backend Python environment (Python 3.13)

```bash
python3.13 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
```

### Documented 4. Detection runtime (YOLO26n, YOLO26n-pose, YOLOE)

```bash
.venv/bin/python -m pip install --target data/runtime/detection --no-deps --only-binary=:all: \
  torch==2.14.0 torchvision==0.29.2 ultralytics==8.4.212 ultralytics-thop matplotlib requests psutil \
  polars polars-runtime-32 nvidia-ml-py sympy networkx jinja2 MarkupSafe mpmath contourpy cycler \
  fonttools kiwisolver pyparsing python-dateutil six charset-normalizer urllib3 setuptools
```

### Documented 5. Offline speech runtime (Piper, for French and Arabic voices)

```bash
.venv/bin/python -m pip install --target data/runtime/tts --no-deps --only-binary=:all: \
  piper-tts==1.8.0 pathvalidate==3.3.1
```

### Documented 6. OCR environment (Python 3.12, your pins)

```bash
python3.12 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install -r ocr/requirements.txt
.venv-ocr/bin/python -m pip check
```

### Documented 7. PostgreSQL

```bash
brew services start postgresql@17
createuser --pwprompt worldoutloud          # choose your own password
createdb --owner worldoutloud worldoutloud
psql -h 127.0.0.1 -U worldoutloud -d worldoutloud -c 'SELECT version();'
```

### Documented 8. Private `.env` file (never commit it)

```bash
cp .env.example .env
```

```
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=worldoutloud
POSTGRES_USER=worldoutloud
POSTGRES_PASSWORD=<the password you chose>
```

### Documented 9. Ollama and Qwen3-VL

```bash
open -a Ollama                              # or: ollama serve
ollama pull qwen3-vl:4b-instruct            # about 3.6 GB; the exact tag is required
ollama list                                 # must show qwen3-vl:4b-instruct
```

### Documented 10. Model files (weights are never in Git)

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

### Documented 11. Trusted local HTTPS certificate

```bash
mkcert -install                             # trusts the local CA on this Mac (asks for your password)
mkdir -p data/tls
mkcert -cert-file data/tls/desktop-cert.pem -key-file data/tls/desktop-key.pem localhost 127.0.0.1 ::1
```

### Documented 12. Dashboard and start

```bash
(cd web/dashboard && npm ci && npm run build)   # the backend serves web/dashboard/dist at /dashboard/
```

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

## Appendix B — documented phone Uvicorn command

From Mac guide section G; process exports as in B.12, but WOL_LOCAL_ORIGIN unset.
The integration guide adds no-proxy-headers and no-access-log, retained in the
recommended command above:

```bash
.venv/bin/python -m uvicorn backend.main:app --host 0.0.0.0 --port 8443 --workers 1 --ssl-certfile data/tls/server-cert.pem --ssl-keyfile data/tls/server-key.pem
```
