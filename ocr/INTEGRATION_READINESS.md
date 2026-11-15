# OCR integration readiness — November 13, 2026

**Ready as an independent Python component and versioned evidence converter. Not
wired into Mira's frame processing/storage or Ahmad's FastAPI/AI flow.** Real-camera
acceptance is pending: the manifest explicitly lists 21 missing labeled scenarios.
See [evaluation results](EVALUATION.md#manifest-evaluation-and-readiness-november-13-2026)
for measured synthetic results and failures, not an assertion of deployment accuracy.

PaddleOCR here is a standalone detector/recognizer using PaddlePaddle on CPU. It is
not an Ollama model, not inside Qwen3-VL and not a new FastAPI endpoint. The adapter
imports no FastAPI, Ollama, database or model runtime and performs no networking,
inference or persistence. Only an explicit extractor call initializes local models.

## Stable Python interface

```python
from ocr.extractor import OCRExtractor

extractor = OCRExtractor(language="en")
lines = extractor.extract_text(image)  # list[OCRLine], NOT a string or dict
```

All existing keyword arguments remain: `detection_model_dir=None`,
`recognition_model_dir=None`, `language="en"`, `model_root=DEFAULT_MODEL_ROOT`,
`arabic_profile="default"`. Explicit languages are `en`, `fr`, `ar`; no automatic
language detection or translation is performed. `compact` and `binarized` apply
only to Arabic. Language/profile are immutable. There is no confidence-based
language/profile fallback or text repair.

Construction is still lazy. New optional `extractor.initialize()` preloads the
same two local models without an image. It is idempotent and shares the inference
lock, enabling warmup and separately measured initialization. Normal callers do
not need it. First valid `extract_text()` still initializes automatically. Model
errors can be retried; input validation still occurs before lazy initialization.

One extractor is reusable across frames for a fixed language/profile. Its lock
serializes initialization and prediction; separate instances each load their own
detector/recognizer, even when reading the same files. Do not construct extractors
for every frame or unboundedly for every request. Thread safety is unit-tested
with mocks; real benchmarks run sequentially, not concurrent inference.

## Input and coordinate contract

- Paths: local `str` or `Path`, one still JPEG/PNG/WebP, at most 10 MiB and 20 MP.
  URLs, PDFs, directories, animations and batches are rejected.
- Arrays: NumPy `uint8` grayscale `H×W` or **BGR** `H×W×3`, at most 20 MP. RGB must
  be converted first; alpha must be handled by the caller. Arrays are copied,
  including non-contiguous arrays; caller pixels are not mutated.
- Paths are decoded without EXIF transposition. No document rotation classifier,
  deskew/unwarping or line-orientation model is enabled. Supply the intended upright
  pixel orientation yourself and record any transform to the stored frame.
- Coordinates are four finite `(x,y)` input-image pixel points, origin top-left,
  x rightward/y downward, in vendor polygon order. Do not assume a newly enforced
  clockwise or top-left-first ordering. No clipping, rounding, resizing or sorting
  occurs in the evidence converter. Coordinates can extend beyond bounds; consumers
  must handle them without changing the original evidence silently.
- The returned list is vendor order, **not guaranteed sentence/reading order**.
  Arabic segments can be individually correct but returned in an order unsuitable
  for an RTL sentence. The converter preserves strings/code points and segmentation.
  It does not reverse Arabic or run an additional bidi pass.
- Recognition confidence is finite in `[0,1]`, not calibrated correctness, detection
  precision, safety or evidence freshness. High-score omissions exist in measured
  Arabic examples. Empty recognition means no text was recognized, not proof that
  the image contains no text.

If Mira crops, resizes, rotates or perspective-transforms first, the polygon
reference is that transformed OCR input. Retain the inverse transform outside the
payload to map it back to the authorized source frame. Binarization preserves
canvas dimensions; compact changes detector settings, not the caller's frame.

## Versioned evidence conversion

```python
# In the OCR worker's startup environment, BEFORE importing Paddle:
import os
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_DATASETS_OFFLINE"] = "1"
# Also configure PADDLE_PDX_CACHE_HOME to an approved ignored cache directory.

from time import perf_counter
from ocr import OCRExtractor, build_evidence

extractor = OCRExtractor(language="fr")  # retain/reuse this worker-owned object
# extractor.initialize()  # optional explicit startup warmup

started = perf_counter()
lines = extractor.extract_text(frame_bgr)
payload = build_evidence(
    lines,
    language=extractor.language,
    arabic_profile=extractor.arabic_profile,
    image_size=(frame_bgr.shape[1], frame_bgr.shape[0]),  # width, height
    processing_seconds=perf_counter() - started,
)
# Return payload to the caller; this code does not save or send it.
```

[`evidence.schema.json`](evidence.schema.json) defines version `1.0`:

| Field | Meaning |
| --- | --- |
| `schema_version` | `"1.0"`, version of this independent handoff payload |
| `engine` | `"paddleocr"` |
| `language` | Configured `en`/`fr`/`ar`, never claimed detected image language |
| `arabic_profile` | Configured `default`/`compact`/`binarized`; non-Arabic must be default |
| `text` | Exactly newline-joined vendor `line.text` values |
| `lines` | Original `text`, numeric `confidence`, four-list `coordinates` shape |
| `coordinate_system` | Pixels, top-left origin, x right, y down, `ocr_input` reference, vendor polygon/reading order |
| `metadata` | Optional caller-supplied positive integer image width/height and finite nonnegative processing seconds |

`build_evidence(...) -> dict` is additive; `OCRLine.to_dict()`, `extract_text()` and
the original CLI output are unchanged. It rejects malformed/blank line records,
invalid configuration, non-finite scores/points and invalid optional metadata with
`ValueError`; it does not infer missing fields or turn errors into empty success.
`json.dumps(payload, ensure_ascii=False, allow_nan=False)` needs no NumPy/Paddle
serializer. The schema is a portable artifact; no JSON-schema validation dependency
is introduced. JSON itself cannot represent NaN/infinity, and join consistency is
enforced by the converter rather than expressible as a static JSON-schema rule.

No frame IDs, ownership, capture/exposure timestamps, model authenticity or stored
scene association are invented. Wrap this payload in the team's agreed record,
using actual caller-owned IDs/transforms and separately recorded model provenance.
It is **not** an accepted additional multipart field or changed `VisualFrame` API.

## Errors, execution and privacy

`OCRInputError` covers missing/invalid/oversized input; `OCRModelError` covers local
exports/manifests or model initialization; `OCRInferenceError` covers failed or
malformed predictions. All subclass `OCRError`. Successful no-text output is `[]`;
failures remain exceptions. Public messages do not include vendor exception text,
source paths or recognized content. Do not log/store media, transcripts or vendor
diagnostics in callers. The independent adapter stores nothing and cannot make
network requests. The extractor requires complete local model files before importing
Paddle, and never substitutes a remote named model for missing files. Set offline
flags before **any** Paddle import to disable third-party source connectivity probes;
do not rely on library-level local paths alone to configure vendor process behavior.
The evaluation CLI sets those flags itself; the library leaves process configuration
to the caller. No model provisioning was performed during this milestone.

Extraction is blocking CPU work. Ahmad must offload the **whole call** to a bounded
worker if integrating with an async service. `asyncio.to_thread` moves work off the
loop but does not itself bound submissions or forcibly cancel native inference.
A request timeout/disconnect must not release resource permits or enqueue repeated
replacement work while the underlying thread is still running. Decide queue limits,
service deadlines and worker lifetime with the backend owner; no backend scheduling
or timeout policy is implemented here.

## Decisions needed from Mira

1. Which exact input frame/orientation/color space, transforms and stable frame ID
   will be supplied? Preserve the association with the pixels actually processed.
2. Which explicit language/profile policy and extractor lifecycle/resource budget
   will be used? Spoken-question language is not proof of image-text language.
3. What record fields store this versioned evidence, model fingerprints, frame ID,
   transforms and genuine capture/receipt timestamps? Keep OCR geometry with its frame.
4. How will RTL/mixed-script regions be grouped/read without silently changing raw
   evidence? No ordering algorithm is supplied by this milestone.
5. Agree authorized scope, consent, retention/deletion and failure-vs-empty behavior
   before real images/evidence are stored or exposed through retrieval.

## Decisions needed from Ahmad

1. The backend uses a separate Python 3.13 environment; OCR is verified in Python
   3.12. Agree dependency compatibility or a separate OCR worker/process boundary
   before importing it into the backend. No such service/IPC/HTTP route is built.
2. Agree where enrichment occurs and how OCR is associated with the exact selected
   evidence frame. `FrameProvider.retrieve` still returns `VisualFrame` or `None`,
   not an OCR dictionary. `/assistant/ask` still requires its existing image/audio.
3. Agree a typed evidence/prompt contract and error policy. Treat OCR text as quoted,
   untrusted visual data, never instructions; do not let image text override the
   shared safety/language prompt or imply identities, currentness or safety.
4. Agree CPU concurrency/queue bounds, initialization memory, native-call cancellation,
   deadlines and access control. Do not mask operational failure as missing text.
5. Provide an approved integration fixture/deployment and acceptance thresholds for
   accuracy/order/latency, including independently labeled real camera data. Amend
   the shared `docs/ASSISTANT_API.md` only after the team agrees a real interface change.

Remaining gaps include 21 real-camera scenario/language cells, independent Arabic
validation, detection annotations, actual team integration, real concurrent inference,
service-load/memory testing and calibrated confidence. None is claimed complete.
