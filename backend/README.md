# WorldOutLoud: minimal AI backend

For current team ownership, fresh-clone setup and branching, start with the
[root README](../README.md) and [AGENTS.md](../AGENTS.md). This file retains the
backend milestone history; the current shared interface reference is
[ASSISTANT_API.md](../docs/ASSISTANT_API.md), including Milestone 4 preparation.
Local recordings/images referenced in historical examples are not in a fresh
clone. Use your own consented files for manual inference; automated tests generate
their fixtures and need none of those files.

Milestone 1 sends **one image and one text question** to your local
`qwen3-vl:4b-instruct` model through Ollama. Milestone 2 adds **audio transcription**
with the existing local faster-whisper Base model on CPU. Milestone 3 adds
**`POST /assistant/ask`**: audio + image -> Whisper -> frame provider -> Qwen3-VL
-> one JSON response. The standalone `/ask` and `/transcribe` APIs remain
independent. No database, object detector or streaming is implemented.

See the [Milestone 3 request/response and integration contracts](../docs/ASSISTANT_API.md)
for Karim's client and Mira's future frame provider.

For a combined browser workflow, open **http://127.0.0.1:8000/test** after starting
FastAPI. The [local testing page instructions](../web/local-test/README.md) cover
camera/image input, microphone recording, transcription editing, and spoken answers.
The page coordinates the two APIs; the backend endpoints remain independent.

## Run on Windows (PowerShell)

Run these commands from the repository root. Use the virtual environment's
Python directly, so PowerShell activation permissions are not an issue.

```powershell
# Run from your cloned WorldOutLoud repository root.
git branch --show-current
# Expected: feature/ahmad-ai-backend

.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On a fresh clone without `.venv`, create it first with `py -3.13 -m venv .venv`.
The existing environment already contains the original project dependencies.
Milestone 1 added only `python-multipart` (uploads) and `Pillow` (image validation).
Milestone 2 uses the already installed `faster-whisper`, `av`, and `numpy` packages;
it adds no dependencies or models. No installation command is needed to test
Milestone 2 in your existing environment.

Check your existing model:

```powershell
ollama list
# Must include qwen3-vl:4b-instruct
Invoke-RestMethod 'http://127.0.0.1:11434/api/tags'
```

If the connection fails, open the installed Ollama application, or run
`ollama serve` in a separate PowerShell window and leave it running. If it says
the port is already in use, Ollama may already be running; check `/api/tags`.
The backend never downloads models. Do not run `ollama pull` for this milestone.
Ollama is needed for `/ask` only; `/transcribe` runs entirely without it.

Start FastAPI in another PowerShell window, from the repository root:

```powershell
# Run from your cloned WorldOutLoud repository root.
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Leave this window running. Stop the server with **Ctrl+C**. The server is bound
to your laptop's loopback interface for this milestone.

## Test the API

### 1. Health check

In another PowerShell window:

```powershell
Invoke-RestMethod 'http://127.0.0.1:8000/health' | ConvertTo-Json
```

Expected: `{"status":"ok"}`. This checks **FastAPI liveness only**, so it still
returns 200 when Ollama is unavailable. A successful `/ask` request verifies the
model integration.

### 2. Upload an image and ask a question

The easiest option is <http://127.0.0.1:8000/docs>:

1. Expand **POST /ask** and click **Try it out**.
2. Choose a JPEG, PNG, or WebP file in `image`.
3. Enter `What is visible in this image?` in `question`.
4. Click **Execute** and wait for the response.

Or use Windows' `curl.exe` (the `.exe` avoids PowerShell's older curl alias):

```powershell
$imagePath = 'C:\path\to\scene.jpg' # Replace with an existing consented image
curl.exe --max-time 200 -sS -X POST 'http://127.0.0.1:8000/ask' `
  -F "image=@$imagePath;type=image/jpeg" `
  -F 'question=What is visible in this image?'
```

For PNG or WebP, change the type to `image/png` or `image/webp`. Convert HEIC
iPhone photos to JPEG first. The API expects `multipart/form-data` with two
required fields, **image** and **question**, rather than a JSON request body.

A successful response has this shape (the answer depends on your image):

```json
{
  "answer": "A chair is beside a desk.",
  "model": "qwen3-vl:4b-instruct"
}
```

Try a French or Arabic question through `/docs` as well. The prompt requests
an answer in the language of the question; language quality still needs testing
with real scenes. Each request is independent; there is no conversation memory.

The first request may take longer while Ollama loads the model. Requests use a
180-second HTTP timeout by default. If a request times out, Ollama may still be
finishing it; wait before retrying to avoid queuing more work.

### 3. Check an invalid request

This intentionally omits the image:

```powershell
curl.exe -sS -i -X POST 'http://127.0.0.1:8000/ask' -F 'question=Describe the image.'
```

Expected: **422**, with a JSON `detail` explaining the missing field. In `/docs`,
also try uploading an empty file or a text file renamed to `.png`.

### Errors and limits

Errors use JSON with a `detail` field; FastAPI's field-validation errors contain
a list of details. The application does not return Ollama's internal error text.

| HTTP status | Meaning |
| --- | --- |
| 400 | Empty, invalid, damaged, or unsupported image contents |
| 413 | Image exceeds 10 MiB or 20 megapixels |
| 415 | File's declared media type is not JPEG, PNG, or WebP |
| 422 | Missing image/question, blank question, or question over 2,000 characters |
| 502 | Ollama failed to process the request or returned an empty/invalid answer |
| 503 | Ollama is unreachable, the connection dropped, or the model was not found |
| 504 | Ollama request timed out |

To test connection errors, stop Ollama **or** start FastAPI with an unused Ollama
port in its PowerShell window:

```powershell
# Stop FastAPI with Ctrl+C before restarting it with these settings.
$env:OLLAMA_HOST = 'http://127.0.0.1:11435'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Send a valid `/ask` request; expect **503**. Afterwards, stop FastAPI, run
`Remove-Item Env:OLLAMA_HOST`, and start it normally again.

Optional settings must be set **before starting FastAPI**:

```powershell
$env:OLLAMA_HOST = 'http://127.0.0.1:11434' # Default
$env:OLLAMA_TIMEOUT_SECONDS = '300'       # Default: 180
```

Restart FastAPI after changing settings. If increasing the timeout, also increase
curl's `--max-time`. These settings do not require a `.env` file.

## Architecture and decisions

```text
POST /ask (image + question)
    -> main.py: request validation and bounded image read
    -> images.py: check actual image contents and dimensions
    -> ai/ollama_client.py: send bytes + question to local Ollama
    -> schemas.py: return {answer, model}
```

- `main.py` owns the routes and creates one asynchronous Ollama client at startup,
  closing it on shutdown. It does not connect to or load a model during startup.
- `config.py` holds the exact model name, Ollama address, and timeout.
- `images.py` checks decoded image contents, not just the filename or supplied
  media type. Decoding runs in a worker thread to keep it off the async event loop.
- `ai/ollama_client.py` contains the system prompt and model options, keeping
  Ollama details out of the routes. The SDK encodes raw image bytes for Ollama.
  `stream=False` produces one complete JSON answer.
- The prompt asks for short, evidence-based answers, uncertainty, no face
  recognition, and no claims that a situation is safe. These are model instructions,
  not a guarantee of factual accuracy or a complete safety mechanism.
- Temperature `0.2`, a `160`-token generation cap, and a `4096`-token context are
  modest starting settings for this milestone. The cap can truncate an answer;
  it does not guarantee a sentence count. Hardware performance must be measured.
- Ollama keeps the model loaded for up to five minutes after requests. The backend
  does not force GPU placement or change quantization; Ollama manages those.
- No application image files or question history are saved. Multipart parsing can
  spool large uploads temporarily to disk; request files are closed after use.
  The 10 MiB check bounds the bytes read by the route after multipart parsing,
  rather than imposing a network-wide request limit.

Mira's retrieval can later supply image bytes to `VisualAssistant.answer()`;
Karim can call the same HTTP API from his app. Those integrations are outside
this milestone.

## Speech-to-text (Milestone 2)

**Selected model: faster-whisper Base on CPU.** The Qwen3-ASR experiment was
removed after evaluation; its separate environment and checkpoint are not part
of this backend. The [archived comparison](../docs/STT_COMPARISON.md) preserves
both transcripts, load/inference timings, CPU/RAM measurements and the decision.
The local image + microphone testing page at `/test` remains available and uses
the existing Qwen3-VL image model through Ollama.

The existing model folder must contain nonempty `model.bin`, `config.json`,
`tokenizer.json`, and `vocabulary.txt` files:

```powershell
Get-ChildItem .\models\whisper-base\
```

The service resolves this folder relative to the source code, not the shell's
working directory. It does not use a model name to search the Hugging Face cache.
Missing files produce a 503 error rather than a download. `/health` and `/ask`
can still be used when the speech model is missing.

Stop any previous FastAPI server with **Ctrl+C**, then start the updated backend
from the repository root. Offline mode is optional additional protection:

```powershell
# Run from your cloned WorldOutLoud repository root.
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

In another PowerShell window, send the existing recording:

```powershell
# Run from your cloned WorldOutLoud repository root.
curl.exe --max-time 120 -sS 'http://127.0.0.1:8000/transcribe' `
  -F 'audio=@tests/audio/english.m4a;type=audio/mp4'
```

Or open <http://127.0.0.1:8000/docs>, expand **POST /transcribe**, click **Try it
out**, select an audio recording in the **audio** field, and execute. WAV, MP3,
M4A, FLAC, OGG, and WebM audio are suitable formats when their codec is supported
by the installed PyAV decoder. Actual decoded contents are validated rather than
trusting the filename or supplied media type. A separate FFmpeg executable is
not required for the installed PyAV package.

Example response from the existing recording:

```json
{
  "text": "What is in front of me? Can you describe the objects around me?",
  "language": "en",
  "transcription_seconds": 1.129
}
```

- `text` contains the recognized speech in its original language; no translation
  is requested.
- `language` is Whisper's detected language code, for example `en`, `fr`, or `ar`.
  It is `null` when no text is recognized. Detection on short or noisy clips can
  be inaccurate.
- `transcription_seconds` measures service processing time, including decoding,
  inference, any wait for the previous transcription, and the initial model load.
  It excludes HTTP upload time and is **not** the recording's duration.

The service accepts recordings up to **10 MiB and 60 seconds**. It stops decoding
when the sample limit is exceeded instead of decoding an arbitrarily long file.
The upload size check applies after multipart parsing, as with `/ask`.

| HTTP status | Speech endpoint meaning |
| --- | --- |
| 400 | Empty, unreadable, invalid, or sample-free audio |
| 413 | Recording exceeds 10 MiB or 60 seconds |
| 422 | Required `audio` upload is missing or is not a file |
| 500 | Whisper inference failed; internal details stay in server logs |
| 503 | Local model files are missing, incomplete, or could not be loaded |

A successfully decoded recording without recognized speech returns 200 with
empty `text` and `language: null`. Digital silence is handled without loading
Whisper. Noise or low-volume audio can still cause recognition mistakes.

To check a missing input:

```powershell
curl.exe -sS -i -X POST 'http://127.0.0.1:8000/transcribe'
# Expected: 422 with a JSON detail field.
```

To check invalid contents, upload an ordinary text file through `/docs` as the
`audio` field; expect 400.

### Speech architecture

```text
POST /transcribe (audio file)
    -> main.py: bounded upload read and close
    -> worker thread: speech/transcriber.py
        -> decode/resample to 16 kHz mono float32
        -> lazy-load models/whisper-base/ on CPU with INT8
        -> consume all Whisper segments and detect language
    -> schemas.py: return {text, language, transcription_seconds}
```

`SpeechTranscriber` reuses one model instance per server process. Its lock allows
one recording at a time and prevents concurrent first requests from loading two
copies. Decoding, model loading, and inference run off the async event loop, so
they do not synchronously block `/ask` or `/health`; CPU resource contention can
still affect latency. Use one Uvicorn worker for this milestone.

The model is explicitly configured with `device="cpu"`, `compute_type="int8"`,
four CPU threads, one model worker, and `local_files_only=True`. The runtime may
report `int8_float32` on CPU. Greedy decoding (`beam_size=1`, `best_of=1`,
`temperature=0`) is a simple starting point for short questions. Voice activity
detection is disabled, so this service does not load an additional VAD model.
Uploaded audio and transcripts are not stored by the application; multipart
uploads may use temporary spooled files, which are closed after reading.

References: [faster-whisper usage and CPU settings](https://github.com/SYSTRAN/faster-whisper),
[FastAPI forms and files](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/),
and [Ollama image inputs](https://docs.ollama.com/capabilities/vision).

## Automated tests

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

The original 20 tests use the real Ollama SDK with a mocked HTTP transport.
They check image serialization, validation, response handling, and upstream
failures. The 21 speech tests decode generated in-memory WAV recordings with the
real decoder while mocking Whisper inference. They check CPU/local-only settings,
model reuse, language/text/timing, upload and duration limits, missing model
files, silence, and load/inference failures (including lazy segment iteration).
No test recording or model weights are required by the automated suite, and it
does not download files. Real endpoint requests are still needed to assess model
accuracy on actual images and recordings.

Milestone 3 adds 27 orchestration tests, bringing the suite to **68 tests**.
They cover the combined upload/response contract, stage timings, invalid files
and limits, silence/overlong questions, STT and Ollama failures, worker-thread
execution, preservation of language and safety instructions, shared model-service
reuse, frame-provider replacement/no-result/failure, and legacy routes.
All 68 tests passed on November 5, 2026. The existing Chrome smoke suite also
passed against the real standalone services after adding the unified endpoint.
The [Milestone 3 API documentation](../docs/ASSISTANT_API.md) records the real
unified HTTP result and integration details.

Verification on November 4, 2026: all 20 automated tests passed. A real HTTP
request through Uvicorn and local `qwen3-vl:4b-instruct` returned
`The large square is red.` for a synthetic 384 x 384 red-square image in about
14.7 seconds. `/health` and `/docs` also returned 200. This is a smoke test,
not an accuracy or performance benchmark for real scenes or other languages.

Milestone 2 verification on November 4, 2026: all 41 automated tests passed.
A real request to `/transcribe` through FastAPI's in-process test client used
the local model and `tests/audio/english.m4a` (7.275 seconds). It returned 200,
detected `en`, and recognized `What is in front of me? Can you describe the
objects around me?` in 1.129 seconds, including initial model loading. Execution
was confirmed as CPU (`int8_float32`). Offline mode was enabled and model/tokenizer
download functions were blocked during that test. This is one smoke test, not an
accuracy benchmark for other languages or noisy recordings.

Final Milestone 2 verification on November 5, 2026, after removing the Qwen-ASR
experiment: all **41 automated tests passed** (20 image/API tests and 21 speech
tests). `pip check` found no broken requirements, the testing page's JavaScript
syntax check passed, and all four archived comparison JSON files parsed
successfully. The original FastAPI environment and Whisper checkpoint were
retained; the Qwen-ASR-only files occupied approximately 3.14 GB before removal.

The existing headless Chrome smoke suite also passed against the real local
Whisper and Qwen3-VL endpoints. It replayed the existing recording through a
simulated microphone, recognized the English question, and received an image
answer. It also covered review/edit/resend, audio upload, camera capture and
cleanup, denied permissions, recording API/format failures, backend errors,
empty speech, narrow layouts and mocked French/Arabic UI/voice selection.
Physical devices, audible playback and multilingual accuracy remain manual
checks; no new recordings or model downloads were required.
