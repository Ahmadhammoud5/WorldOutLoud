# WorldOutLoud: minimal AI backend

This milestone sends **one image and one text question** to your local
`qwen3-vl:4b-instruct` model through Ollama. There is no speech recognition,
database, retrieval, object detector, or streaming yet.

## Run on Windows (PowerShell)

Run these commands from the repository root. Use the virtual environment's
Python directly, so PowerShell activation permissions are not an issue.

```powershell
Set-Location 'C:\Users\user\Desktop\MultimediaAI'
git branch --show-current
# Expected: feature/ahmad-ai-backend

.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On a fresh clone without `.venv`, create it first with `py -3.13 -m venv .venv`.
The existing environment already contains the original project dependencies.
This milestone adds only `python-multipart` (uploads) and `Pillow` (image validation).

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

Start FastAPI in another PowerShell window, from the repository root:

```powershell
Set-Location 'C:\Users\user\Desktop\MultimediaAI'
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
$imagePath = 'C:\Users\user\Pictures\scene.jpg' # Replace with an existing image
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

Reference: [FastAPI forms and files](https://fastapi.tiangolo.com/tutorial/request-forms-and-files/)
and [Ollama image inputs](https://docs.ollama.com/capabilities/vision).

## Automated tests

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_backend.py -v
```

The tests use the real Ollama SDK with a mocked HTTP transport. They check image
serialization, validation, response handling, and upstream failures without a
running model or downloads. A real `/ask` request is still needed to assess the
installed model's visual answers.

Verification on November 4, 2026: all 20 automated tests passed. A real HTTP
request through Uvicorn and local `qwen3-vl:4b-instruct` returned
`The large square is red.` for a synthetic 384 x 384 red-square image in about
14.7 seconds. `/health` and `/docs` also returned 200. This is a smoke test,
not an accuracy or performance benchmark for real scenes or other languages.
