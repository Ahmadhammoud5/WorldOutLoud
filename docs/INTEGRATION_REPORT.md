# Full team integration: evidence and remaining acceptance

Date: November 13, 2026. Branch: `integration/full-system`, targeting `develop`.
This is an implemented integration candidate, **not a verified physical end-to-end
demo**. Keep the PR open until the acceptance gates below pass. `develop` and
`main` have not been advanced by this integration.

## Windows local application follow-up — November 14, 2026

Work remains uncommitted on `integration/full-system`; no PR/branch/merge changes.
The existing uncommitted desktop implementation is preserved and extended into
the normal real Start Live application. Exact latest checks, pending provisioning
and continuation details are in LOCAL_INTEGRATION_CHECKPOINT.md (archived: `git show a28bb25:docs/LOCAL_INTEGRATION_CHECKPOINT.md`).
Launch with `.\start-worldoutloud.ps1`; see guide section 8.

Installed Chrome reproduced the original fault: native `fetch` invoked as
`BackendSessionClient.fetcher` throws **Illegal invocation**, while a direct HTTPS
health fetch succeeds. An arrow wrapper fixes its receiver; real browser capture
and authorized uploads now passed. The previous generic TypeError message hid the
cause. Auth/session/worker failures remain explicit, never fixture fallbacks.

Added authenticated loopback launcher bootstrap, ephemeral HttpOnly cookie/CSRF,
automatic consented local session creation/replacement, normal Start/Stop Live,
stored evidence/history/historical voice selection and timing. The operator key
stays backend-held. Legacy DPAPI key loading succeeded as one trimmed string;
launcher verification preserved its encrypted bytes exactly. Existing older
backend8443 is deliberately left running; stop it in its terminal before launching
the new local configuration. No private database observations were deleted.

The new focused real check used **existing PostgreSQL18.6 in an isolated UUID
schema**, verified mkcert HTTPS, generated sharp pixels, consented existing audio,
actual OpenCV selection/storage, Whisper Base CPU INT8 and installed Qwen. Two
current questions returned200 (11.222s,1.890s) and historical200 (1.836s). Eight
selected frames, three question records, image retrieval, deletion and access
revocation passed. Detection/OCR were explicitly OFF in this P0 run. Temporary
server/schema cleaned up; no new PostgreSQL/Docker instance or certificate trust
change. No transcript, generated answer or recording is published.

Installed headless Chrome with **synthetic camera devices** passed consent →
Start Live → 1280px continuous preview → actual authenticated JPEG uploads →
stored-evidence UI → Stop/deletion/removal of video, with zero runtime exceptions,
network failures or HTTP errors. This is browser workflow verification, not a
physical webcam/microphone or audible-TTS acceptance test. The existing shared
Whisper/Qwen prompt does not establish answer accuracy. Physical checks remain
for the user; native iPhone/Xcode acceptance remains open.

Mira's existing selector is configured **only by the integration adapter** for a
two-second duplicate heartbeat, preserving standalone defaults and blur checks.
New sharp samples are selected with their original timestamps; stale/frozen
pixels never renew freshness. Current limit stays five seconds at post-STT
selection. Frame jobs drop on busy; small controls have an explicit eight-waiter,
ten-second bound on the same serialized worker. One scoped voice inference is
admitted process-wide. Honest freshness/overload errors remain possible.

### P1 real detection and OCR — November 14, 2026

YOLO26n (official Ultralytics v8.4.0 asset) runs on CPU through Mira's unchanged
`Detector` from an ignored project-local runtime; Karim's unchanged `OCRExtractor`
runs PP-OCRv5 mobile exports in an isolated `.venv-ocr` (CPython 3.13, his exact
pins, `pip check` clean) via the existing process bridge. Windows needed
`PADDLE_PDX_ENABLE_MKLDNN_BYDEFAULT=False`: Paddle's oneDNN path initializes but
fails prediction. Ultralytics analytics are disabled with `YOLO_OFFLINE=1`.

Actual checks: YOLO26n found bus/person (5 boxes) on Ultralytics' bundled sample,
0.062s warm; Whisper and torch coexist in one process. OCR returned exactly
"TEST ROOM 204" (en, 0.973) and "ENTRÉE SALLE 204" (fr, 0.998) on generated
images, ~0.3s warm; Arabic executes, but Pillow renders unshaped Arabic, so that
fixture is not an accuracy measure. The full `verify_local --consent --browser`
run with **detector and OCR on** passed twice: OCR text on 7/7 stored frames, three
answers (warm: 2.4s, 1.7s, historical ~1.5s; Qwen cold first answer 12.8s),
deletion/revocation and the synthetic-media Chrome workflow. Chrome's only network
failure was the page's own cancellation of an in-flight frame upload at Stop Live.
These are smoke checks on generated pixels, not accuracy evaluation; physical
webcam/microphone/audible TTS remain for the user.

The November13 component/test records below are historical measurements. Latest
P1 model inference and final regression results are maintained in the checkpoint.

## Contributions and preservation

| Owner | Implemented contribution inspected and retained | Verification boundary |
| --- | --- | --- |
| Ahmad | FastAPI multipart image/text/audio APIs, validation/limits, lazy local CPU INT8 Whisper Base, local Qwen3-VL through Ollama, language/safety prompt, stateless assistant orchestration and async frame-provider contract | Original 81 automated tests; real local speech/VLM smoke described below. Prompt behavior is not measured safety/accuracy. |
| Mira | OpenCV resizing, blur rejection, timing/dedup selection and dark-frame CLAHE; YOLO26n/RF-DETR Nano wrappers and detection evaluator; PostgreSQL frames/objects/embeddings, transaction support, structured time/object/text search and retrieval evaluator; CLI/demo/report tools | Existing source and tests preserved. Model comparison tooling is implemented; no new YOLO/RF-DETR accuracy result is claimed. Semantic search explicitly remains unimplemented. |
| Karim | SwiftUI iOS 18+ app, configurable HTTPS origin, camera preview/latest sampled JPEG, microphone recording, snapshot/voice asks, native explicit TTS, bounded mock streaming seam and lifecycle handling; multilingual local PaddleOCR/extractor/evidence/evaluation; React dashboard fixtures and live-camera seam | His branch records Mac/simulator and local iPhone/mock checks. Those are historical component evidence, not results of running the new integration on a phone. |

Started with a clean working tree on Ahmad's `ec499cf`. Fetched origin and updated
existing `develop` with `--ff-only` (`6104e6f`). Created `integration/full-system`;
merged Mira `a5b7405` in `21c56ad`, then Karim `8c48730` in `c708018`, both with
`--no-ff`, without conflicts. Ahmad's head was already contained in `develop`.
The GitHub PR search found the historical merged backend PR, with no open teammate
PR to merge instead. No feature branch was recreated, reset, deleted or force-pushed.

Compared source histories/diffs and implementation, schema, dependencies, tests,
handoffs and evaluation documents across the three contributions. Mira's
`backend/mira/` and Karim's `ocr/` remain byte-for-byte unchanged from their branch
heads. Existing team tests and handoffs remain. The OCR readiness test's manifest
writer now explicitly uses UTF-8: its original implicit encoding failed on Windows
for Arabic fixture strings. Integration does not replace any teammate algorithm.

## What was connected

1. `backend/integration/` adds an opt-in protocol around the existing FastAPI app.
   Operator authorization and explicit storage consent create a random, scoped
   capability session. TLS is required; only a hash of the session token is stored.
2. Sampled upright JPEGs arrive as multipart files with strictly increasing
   sequence/sample-receipt time. The worker validates/normalizes pixels, invokes
   Mira's actual `Pipeline`, detector and `Database`, and associates Karim's full
   OCR evidence with that exact prepared frame. Frame/objects/OCR/sequence commit
   atomically. Rejected frames receive truthful processing acknowledgments.
3. One dedicated worker owns blocking CV/models/SQL. Busy requests get 429 rather
   than an accumulating frame backlog. Cancellation does not pretend to stop
   native inference; admission stays closed until the real job finishes. Errors
   do not expose SQL credentials, media or adapter exception text.
4. Karim's reusable OCR extractor is warmed per explicit session language. BGR,
   orientation, vendor polygon order and prepared pixel dimensions are preserved.
   Optional persistent local subprocesses support his separately pinned Python
   environment without contaminating backend NumPy/OpenCV. No alternate OCR,
   cloud service, temporary image or automatic model download is introduced.
5. A request-local scoped frame provider feeds Ahmad's existing assistant workflow.
   Current mode requires fresh received **and stored** evidence, reselected after
   speech recognition. Historical mode requires a frame ID from scoped search.
   Snapshot mode preserves original multipart behavior and marks its capture time
   unverified. Temporal context reaches the same VLM/shared safety prompt.
6. Additive APIs expose actual session/configuration status, one recent live JPEG,
   stored evidence search/images/OCR/objects, scoped voice answers and question
   history. Existing `/ask`, `/transcribe`, `/assistant/ask` body/response contracts
   remain compatible; when integration is enabled their media requires session
   authorization. `/health` remains liveness only.
7. The native HTTPS transport implements the existing serial `connect/send/disconnect`
   interface. Credentials stay in memory. Existing latest-slot capture/backpressure,
   explicit start/stop and lifecycle cancellation remain; no TLS/ATS bypass or
   hardcoded address was added. Voice asks can use fresh server-stored stream
   evidence; snapshot remains default. TTS stays an explicit native action.
8. Dashboard fixture services remain available. A separate real workspace uses
   same-origin authorized APIs for live JPEG, stored timeline/search, full OCR/
   object evidence, actual question/answer history and evidence provenance.
   Failures never select fixtures. Backgrounding clears access/media; explicit
   session deletion removes server evidence.

Protocol details and exact fields/errors are maintained in
[ASSISTANT_API.md](ASSISTANT_API.md), not a competing API specification.

## Privacy and operational limits

- Fixed 15 minute sessions; no renewal. At most four active sessions, 100 stored
  frames and 100 question records per session. Maximum image/audio is 10 MiB each;
  images also have a 20 MP limit, with a 21 MiB entire request cap.
- Raw latest previews remain in memory for at most five seconds of idle age on
  access/sweep. Selected frames/OCR/questions persist in PostgreSQL until deletion
  or expiry cleanup. Expired credentials immediately lose access; physical deletion
  can wait for a busy native worker/next sweep. Restart revokes and cleans recorded
  integration sessions. Standalone Mira observations are not session-owned.
- This is a single-process, single-worker demo. Multiple Uvicorn workers, browser
  storage of credentials, public deployment and access logs containing media or
  text are unsupported. Stop halts transmission; it does not implicitly delete
  evidence retained for review. Database/WAL/backups require normal private handling.
- Tokens are bearer capabilities: all consenting participants sharing a session
  can read/write/delete its evidence. This is not individual user accounts/RBAC.
  Clock bounds rely on a synchronized consenting device; timestamps are callback
  receipt times, not attested camera exposure times.
- No face recognition, identity inference, autonomous warnings or navigation/safety
  guarantees. The helper does not replace a white cane or guide dog. No private
  recordings, frame/database/model files, `.env`, certificates/keys or environments
  are included in the integration commit.

## Tests run here

Windows Python 3.13 with the existing `.venv` packages was reused. The Store
interpreter launcher needed execution outside the agent sandbox; no environment
was recreated. Installed only the declared psycopg binary dependency into that
environment. No AI model was fetched. Dashboard dependencies came from its existing
lockfile, without changing versions.

| Check | Actual result / interpretation |
| --- | --- |
| Combined Python discovery without a database | 202 discovered, 184 passed, 18 PostgreSQL-dependent skips. Includes original backend, Mira evaluation/transaction contracts, OCR and new session/worker/IPC tests. |
| Real PostgreSQL integration | **202 tests passed, no skips**, against a disposable official PostgreSQL 17 Alpine container on loopback with memory-backed storage. Includes actual selection/persistence/retrieval, OCR evidence association, rollback after frame/objects insertion, scope, expiry/deletion and chunked input limits. Detector/OCR/STT/VLM fixtures in these automated checks remain explicit mocks. The ordinary `postgres:17` download stalled; the smaller official 17 Alpine image completed. |
| Dashboard | 43 tests passed across four files; TypeScript and production Vite build passed. Five new adapter tests verify auth/scope/cancellation/provenance, bounded busy reads and no fixture fallback. |
| Dependency check | `pip check` passed. Node 22.19 produced engine warnings for locked jsdom; use a compatible version from the guide. |
| Native integration | Three new transport/credential/multipart contract tests authored, **not run**. No Xcode, simulator, signing or physical integration build was executed on Windows. |
| Real YOLO/RF-DETR/Paddle | Not run here: weights and compatible detection/OCR runtimes absent. Injected test detector/OCR are explicit fixtures, not accuracy evidence. |
| Partial real HTTPS backend | Passed with real loopback TLS certificate verification, Mira CV/PostgreSQL, installed Whisper/Qwen, current and historical answers, dashboard static serving, history and deletion. Detection/OCR explicitly disabled; generated pixels and consented audio; no phone/browser UI acceptance. |
| Genuine iPhone/HTTPS/dashboard end-to-end | Not run; requires Karim's Mac/phone, trusted reachable TLS and the approved detection/OCR installations. |

The first merged OCR readiness run exposed a Windows default-encoding failure;
explicit UTF-8 fixed it. The dashboard prints an existing jsdom canvas-context
diagnostic, but all tests pass; no real canvas rendering is established by jsdom.
Inference calls are mocked in ordinary Python tests. Tests generate pixels and
do not require private recordings or the installed model files.

Karim's **latest** source record reports 132 unit tests passed and 33/34 UI/
accessibility tests passed, with an unresolved missing-server contrast audit.
Older all-pass records are not current sign-off. His user-reported iPhone 15 Pro
acceptance establishes local moving preview and mock receipt/counts only. The
new HTTPS/session/settings/voice UI must be rebuilt and rechecked on his Mac.

## Actual local model and resource measurements

Ran the existing installed Whisper Base and `qwen3-vl:4b-instruct` through the
real FastAPI/TestClient assistant endpoint, using a consented existing audio file
(185,616 bytes) and a generated red-square JPEG (2,971 bytes, 320 × 240). Neither
the recording, transcript nor generated answer is published. No accuracy judgment
is inferred. The Qwen model was already present; Ollama was started locally.
The test-started Ollama server was stopped after verification; launch it again
with the guide when preparing the next demo.

| Measurement | Observed |
| --- | --- |
| Four sequential requests | HTTP 200 for all; 1.936, 1.555, 1.599, 1.484 seconds |
| Warm HTTP median (last three) | 1.555 seconds |
| Sequential STT | 1.289, 1.184, 1.203, 1.109 seconds |
| Sequential VLM answering | 0.630, 0.366, 0.392, 0.369 seconds |
| Two concurrent requests | Both HTTP 200; 1.534 and 2.668 seconds |
| Concurrent STT / VLM | STT 1.141 / 2.282; VLM 0.374 / 0.369 seconds |
| Python process RAM after / peak working set | 260.06 / 387.43 MiB |
| GPU | RTX 3060 Laptop, 6,144 MiB total; whole-device post-run use 4,733 MiB, utilization 0% after completion |

An additional invocation recorded CPU counters on the same i7-12650H / RTX 3060
laptop. All six requests again returned 200. Its first HTTP call took 9.896 seconds
(STT 1.350, VLM 8.524); model residency was not instrumented, so this is not a
controlled cold-load result. Subsequent calls took 1.421 / 1.446 / 1.393 seconds,
warm median **1.421 seconds**, and used 4.766 / 4.875 / 4.781 Python CPU seconds.
The two concurrent calls took 2.567 / 1.483 seconds (STT 2.203 / 1.107; VLM
0.354 / 0.367). Their overlapping Python CPU intervals were 9.000 / 5.672 seconds.
Python RAM after/peak was 280.15 / 388.09 MiB; GPU post-run snapshot was 4,754 MiB
and 89% utilization, reflecting the device's sampling window, not a stage peak.

These are local smoke results, not controlled cold-load or full-system benchmarks.
Retrieval measured zero for supplied images. TestClient excludes real TCP/TLS,
phone capture/upload, detector, OCR and PostgreSQL. Python RAM excludes Ollama;
GPU counters are post-run whole-device snapshots, not attributable or peak stage
measurements. No CPU utilization percentage or full-system CPU/RAM/VRAM peak was measured.
Concurrent CPU intervals overlap and must not be added. Whisper's serialized CPU
work is visible in the longer second request.

The disposable database harness also launched a real HTTPS Uvicorn process using
a temporary certificate trusted only by its test client. No OS trust was changed
and verification was not bypassed. With detection/OCR explicitly off, a generated
19,128-byte JPEG passed Mira's actual selector and PostgreSQL insertion in **0.028
seconds**. Actual current voice answering returned 200 in **8.911 seconds** (STT
1.324, retrieval 0.009, VLM 7.556); historical answering of the same scoped stored
frame returned 200 in **1.489 seconds** (STT 0.975, retrieval 0.008, VLM 0.486).
Both questions were persisted with correct evidence modes/frame association.
Live JPEG identity, stored image/search, dashboard serving, unauthorized denial,
deletion and subsequent access revocation passed. The server, ephemeral certificate/
key and disposable database were cleaned up. These demonstrate a partial real
backend path; object/OCR models, phone capture/TTS and browser UI remain unverified.

## Missing work and acceptance gates

1. ~~Provision YOLO weights and a Windows Paddle runtime~~ — done November 14
   (see P1 section above). Remaining: Mira/Karim review of the Windows oneDNN
   workaround, real-camera OCR coordinates, and CPU/memory measured alongside Qwen.
2. Build/test all new Swift changes on Karim's Mac, resolve the known contrast
   audit without filtering, then test physical iPhone permissions, nested
   Ask-while-streaming presentation, camera reuse, background/lock/stop/cancel,
   VoiceOver, maximum text, landscape and native TTS.
3. Configure a trusted reachable HTTPS hostname/certificate and privately provision
   a consented session. Run the eleven-step phone → CV/OCR → PostgreSQL → voice →
   Whisper → scoped evidence → Qwen → iPhone/TTS → dashboard workflow from the guide.
   Check wrong-session/expired/deleted access, network failure and clock skew.
4. Calibrate current-evidence availability with Mira: her unchanged duplicate
   heartbeat is 15 seconds, whereas current evidence expires after five seconds.
   A stationary stream can legitimately yield 404. Do not silently refresh stale
   stored evidence or loosen thresholds to get a successful answer.
5. Historical retrieval currently uses structured time/object/text search and an
   explicitly chosen frame ID. Natural-language query interpretation, semantic
   retrieval and a native historical-frame picker are absent. Sampled JPEG polling
   is not WebRTC/RTSP/HLS continuous video. Confirm assignment/demo expectations.
6. Evaluate real multilingual/noisy speech, objects, text and answer grounding.
   Karim's existing synthetic OCR report has 21 missing real-camera cells and
   substantial Arabic errors (default CER 35.58%; experimental preprocessing does
   not establish camera accuracy). Do not treat passing fixtures as that evaluation.
7. Measure full-system cold/warm latency, sustained stream drops, two consenting
   clients, Python/Ollama/Paddle RAM, CPU and GPU peaks/thermal behavior. The worker
   is deliberately serialized and rejects busy work; global backpressure may also
   reject dashboard/status/voice requests. Dashboard GETs have bounded busy retries;
   frame uploads, deletion and phone reconnect never retry automatically.

`integration/full-system` is ready for coordinated validation after provisioning.
**`develop` is not yet signed off for the complete real demo**; leave the integration
PR open while these blockers remain. No merge to `develop` is justified by mocked
checks alone, and `main` remains untouched.

## Launch instructions and handoff

Follow [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) for exact Windows commands for
the existing environment, local model inventory, separate OCR environment,
PostgreSQL, disposable tests, dashboard build, one-worker TLS Uvicorn startup and
consented session pairing. It also contains exact `xcodebuild` simulator/unsigned
device commands and physical iPhone test steps for Karim. No private hostname,
network address, certificate or bearer secret is embedded in those instructions.

Integration implementation commit:
[`fc94d43`](https://github.com/Ahmadhammoud5/WorldOutLoud/commit/fc94d4390751e9ab537d98cdb3e17e9ce22e265e).
Published as [draft PR #2 into develop](https://github.com/Ahmadhammoud5/WorldOutLoud/pull/2).
It remains open and unmerged because the model/device/accessibility gates above
are unresolved. The branch also contains a documentation follow-up recording
these publication details. No GitHub Actions workflow is configured in this tree;
the results above are local execution, not hosted CI or a passed Xcode build.
