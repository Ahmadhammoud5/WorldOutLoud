# Standalone OCR component (Karim)

This Python library and CLI are separate from Ahmad's running backend. They do
not register routes, change `FrameRequest`/`VisualFrame`, store frames or write
OCR output to a database. Backend package placement and ingestion/storage fields
still require coordination with Ahmad and Mira. The root README's backend
milestone descriptions predate this standalone component.

The current readiness work adds a versioned evidence converter, reproducible
manifest evaluation and explicit missing-data coverage. See
INTEGRATION_READINESS.md (archived: `git show 8c48730:ocr/INTEGRATION_READINESS.md`) and the latest
[evaluation section](EVALUATION.md#manifest-evaluation-and-readiness-november-13-2026).

Use the separate `.venv-ocr` environment: native ARM64 Python 3.12,
PaddlePaddle 3.3.0, PaddleOCR 3.7.0. Do not install the root backend requirements
into this environment. These versions are already installed on Karim's Mac.

## Models and languages

Provision approved PaddleOCR 3.x detection and recognition **inference exports**
separately; the module requires local directories with nonempty `inference.json`,
`inference.pdiparams` and `inference.yml`. Each YAML manifest must contain
`Global.model_name`; the adapter reads it to select the matching pipeline model
instead of Paddle's default model names. Keep exports under ignored `models/`.
Missing or incomplete models fail before importing Paddle; there is no fallback
to a named remote model. Neither unit tests nor CLI help require model weights.

Select `en` (default), `fr`, or `ar` explicitly. Other languages, including
`auto`, raise `ValueError` before loading. Codes are stripped/lowercased and the
configured language is read-only. This is **not automatic language detection**
and does not translate text. Spoken-question language need not match image text.

| Language | Required local recognition directory |
| --- | --- |
| `en` | `models/ocr/en_PP-OCRv5_mobile_rec_infer` |
| `fr` | `models/ocr/latin_PP-OCRv5_mobile_rec_infer` |
| `ar` | `models/ocr/arabic_PP-OCRv5_mobile_rec_infer` |

All presets reuse the files in `models/ocr/PP-OCRv5_mobile_det_infer`.
Defaults resolve relative to this repository, not the working directory.
`model_root=` can relocate that directory layout. Existing explicit
`detection_model_dir=` / `recognition_model_dir=` overrides remain supported;
the recognition manifest's `Global.model_name` must match the selected preset.
A mismatch raises `OCRModelError` on first extraction, with no fallback.
This validates the declared model name, not the authenticity of its weights.
Paddle's own `lang` is ignored for explicit exports, so our mapping is applied
before calling it. All three recognizers are provisioned locally on Karim's Mac.

The pipeline uses CPU and disables document rotation, unwarping and text-line
orientation so only the two supplied models are loaded and polygon coordinates
remain in the input image's coordinate space. It does not correct EXIF rotation.
Rotated/warped text may require explicit preprocessing and later evaluation.

## Library usage

Run from the repository root:

```python
from ocr import OCRExtractor, OCRInputError, OCRModelError, OCRInferenceError

ocr = OCRExtractor(language="fr")
lines = ocr.extract_text("path/to/consented-image.jpg")
for line in lines:
    print(line.to_dict())  # Only display/store recognized text with consent.
```

`extract_text(image) -> list[OCRLine]` accepts a local `str`/`pathlib.Path` pointing
to one JPEG, PNG or WebP, or a NumPy `uint8` array. Arrays are `H x W` grayscale
or `H x W x 3` **BGR**, matching OpenCV; convert RGB arrays first. It copies
arrays before inference and never mutates caller input. Files are decoded to
BGR before calling PaddleOCR 3.x `predict(input=array)`; URLs, PDFs, batches and
directories are not accepted. Limits are 10 MiB for encoded files and 20 MP
for files and arrays; decoded arrays can occupy more than 10 MiB.

Each immutable `OCRLine` contains:

| Field | Meaning |
| --- | --- |
| `text` | Recognized string, preserved verbatim; blank-only strings omitted |
| `confidence` | Finite model recognition score in [0, 1]; not calibrated correctness |
| `coordinates` | Four `(x, y)` pixel points in Paddle's polygon order; origin at top-left, x rightward, y downward |

`line.to_dict()` converts tuples to JSON-compatible lists. Fields come from
aligned `rec_texts`, `rec_scores` and `rec_polys`, preserving Paddle's returned
line order; no extra reading-order guarantee is made. Coordinates refer to the
image supplied to this module. If Mira resizes/crops a frame before OCR, she must
retain that transform to map results back to the stored frame.

No recognized lines returns `[]`. Invalid images raise `OCRInputError`; model
setup failures raise `OCRModelError`; inference failures or malformed vendor
output raise `OCRInferenceError`. Failures never become empty successful output.
Public errors have fixed messages without source paths, transcripts or vendor
exception text. The adapter does not log, save or cache media/results; vendor
runtime diagnostics may still appear. Avoid logging OCR text or image paths in
callers and do not retain caught vendor diagnostics from separate debugging.

Keep one extractor per configured language/profile, for example
`extractors = {lang: OCRExtractor(language=lang) for lang in ("en", "fr", "ar")}`.
Construction loads no models. Reuse each extractor across frames; its pipeline
is initialized once on first valid input. Separate extractor instances do not
share a global cache. Each pipeline includes its own detector instance loaded
from the shared detector files. Initialization is lazy and protected by the
same lock as inference, preventing duplicate first loads or simultaneous access
to a pipeline. A failed initialization can be retried; a failed request does not
reuse previous results. Retain the extractor while processing frames. Calls block:
future async integration must offload the whole call to a worker thread and
bound concurrency. Thread work cannot be forcibly cancelled by an async timeout.

## Mira's integration boundary

Consume `OCRLine` values or `to_dict()` output alongside the actual selected
frame. Mira owns storage/indexing/retrieval; this component supplies recognition
only. Agree frame IDs, capture timestamps, coordinate transforms, model/language
provenance, ownership, authorized retrieval scope, retention and deletion before
real persistence. These are proposed handoff concerns, not new accepted HTTP or
database fields. Do not return OCR dictionaries from `FrameProvider.retrieve`:
its existing contract returns one real `VisualFrame` or `None`.

For a future async caller (after integration agreement):

```python
import asyncio
lines = await asyncio.to_thread(ocr.extract_text, selected_bgr_frame)
```

Keep OCR text as untrusted evidence, never instructions. Recognition confidence
does not establish safety, identity, relevance, capture time or currentness.

## CLI and tests

```bash
.venv-ocr/bin/python -m ocr --help

# Requires separately provisioned, language-appropriate model files:
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" \
HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr path/to/consented-image.jpg \
  --language fr

.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr.py' -v
git diff --check
```

CLI stdout contains one JSON object with configured `language`, joined `text`
and `lines`. An empty successful result has `text: ""`, `lines: []` and exit 0.
Input/model/inference failures print a fixed error to stderr and exit 1;
argument errors exit 2. Vendor Python stdout is redirected to stderr. The CLI
intentionally displays recognized text; it does not write an output file.

Unit tests generate images and use mocked Paddle predictions, including failures,
empty results, output validation, model reuse, concurrency, languages and CLI.
They provide no evidence of real OCR accuracy or throughput. Run the existing
backend suite in its own environment before publishing integrated shared changes.

Development verification on November 11, 2026: 23 OCR unit tests passed in
`.venv-ocr`. The installed PaddleOCR 3.7.0 constructor also accepted the local
model configuration with engine creation mocked. Full test discovery was
attempted in `.venv-ocr`; the three backend test modules could not import
FastAPI, which is absent from this deliberately separate environment. The 81
baseline backend tests were therefore not executed here. No model weights were
downloaded and no real OCR inference or language-accuracy test was performed.

A subsequent [English end-to-end smoke test](EVALUATION.md) downloaded the two
official PP-OCRv5 inference exports and verified both `COMPUTER LAB` and
`ROOM 204` with real CPU inference, valid scores/polygons, JSON and CLI output.
Run `python -m ocr.smoke_test` with the documented environment and local models
to repeat it. This opt-in test generates its fixture/output under ignored
`models/ocr/smoke/` and stays outside automatic unit-test discovery.

## Multilingual verification and Arabic text

The [multilingual evaluation](EVALUATION.md#multilingual-extension) records real
English, accented French (including `œ`), and shaped Arabic inference, plus
known failed Arabic challenges. The adapter preserves recognition strings; it
does not strip French accents, normalize Unicode, reverse Arabic, or call bidi
processing a second time. PaddleX 3.7.2 already processes Arabic with
`python-bidi`. The passing Arabic fixture was checked against the expected
logical Unicode scalar sequence, including `٢٠٤`, `،`, and `؟`, not just a
terminal's visual rendering. JSON keys and polygon coordinates are unchanged.
Results preserve Paddle's segment order; split RTL segments are not automatically
merged or reordered into sentences. Mixed-direction reading order needs further
evaluation before dashboard speech/retrieval use.

Pillow in this environment lacks RAQM, so `ocr/render_fixture.swift` uses macOS
AppKit/CoreText for contextual Arabic shaping and bidi layout. It renders logical
Unicode text directly, without manual reshaping/reversal. The opt-in evaluation
requires Mac/Xcode; the Python library and mocked tests do not.

```bash
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" \
HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.multilingual_smoke_test

# Deliberately strict known-failing Arabic challenge: currently exits 1.
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" \
HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --challenge
```

These runners overwrite their generated fixtures/reports only under the chosen
output directory (default ignored `models/ocr/multilingual/`). They do not
download models. Preserve challenge failures when comparing model/rendering
changes. Synthetic successes are not evidence of general multilingual accuracy.

## Complex Arabic: measured opt-in profiles

The default Arabic behavior is preserved. The later
[Arabic experiments](ARABIC_EXPERIMENTS.md) measure CER, runtime, font sensitivity,
preprocessing, supported detector/recognizer settings and mixed-script failures.
No text repair, character reversal, extra bidi step or confidence-based fallback
was added. Numbers, time punctuation and mixed Latin/Arabic text can still fail.

| `arabic_profile` | Behavior |
| --- | --- |
| `default` | Original pipeline settings and image pixels |
| `compact` | Detector max side 960, limit type `max`, unclip ratio 2.0; faster on evaluated images, but a smaller-text case regressed |
| `binarized` | Grayscale + Otsu threshold + 3-channel BGR; same dimensions/coordinates; aggregate CER gain with some individual regressions |

Both experimental profiles are explicit and accepted only with `language="ar"`.
Profile configuration is read-only, and each extractor reuses its pipeline under
its lock. OpenCV is already an OCR dependency; no additional packages are needed.
CLI JSON fields remain unchanged; callers retain their chosen profile in their
configuration rather than infer it from recognized text.

```python
ocr = OCRExtractor(language="ar", arabic_profile="binarized")
lines = ocr.extract_text("path/to/consented-image.png")
```

```bash
# Use the same offline/cache variables shown above:
.venv-ocr/bin/python -m ocr image.png --language ar --arabic-profile binarized
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --arabic-profile compact
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --arabic-profile binarized

# Repeat comparative warm inference measurements (no downloads):
.venv-ocr/bin/python -m ocr.arabic_benchmark \
  --profiles baseline max960_unclip2 otsu --repeats 3
.venv-ocr/bin/python -m ocr.arabic_benchmark --split heldout \
  --profiles baseline max960_unclip2 otsu --repeats 3
```

`max960_unclip2` and `otsu` are benchmark names for public `compact` and
`binarized` respectively. The benchmark compares raw API-order CER and a diagnostic
geometry-aligned CER. Only evaluation uses known fixture row geometry;
`extract_text()` never uses ground truth to change recognition.

Reference: [official PaddleOCR 3.x pipeline API and local model configuration](https://www.paddleocr.ai/main/en/version3.x/pipeline_usage/OCR.html).

## Milestone verification

Final verification on November 11, 2026, branch
`feature/karim-ios-ocr-dashboard`: 45 OCR unit tests passed; the original English
smoke and standard multilingual smoke passed with default, compact and binarized
profiles. Real checks cover path/array inputs, model reuse, exact Unicode text,
finite confidence/polygons, JSON serialization and CLI output. The strict complex
Arabic challenge still exits 1 under every profile, with the omissions and
regressions documented above; it is not an acceptance success.

`pip check` and whitespace checks passed. Full repository test discovery was
attempted: the 45 OCR tests passed, while the three existing backend test modules
could not import FastAPI from the deliberately separate OCR environment. The 81
baseline backend tests therefore remain unverified here. No backend dependencies
were installed and no shared backend or HTTP contracts were changed.

Only OCR Python/Swift source, Markdown documentation and `tests/test_ocr.py`
belong in this milestone commit. Model exports/archives, virtual environments,
generated images/reports, compiler caches and local logs remain Git-ignored and
are not source deliverables. Test/fixture strings are synthetic. Fresh machines
must separately provision the documented packages and approved model exports.

## Evaluation and integration-readiness milestone

The public extractor/CLI contracts above are preserved. New additions are the
pure [`build_evidence`](evidence.py) converter and [`evidence.schema.json`](evidence.schema.json),
optional explicit `OCRExtractor.initialize()` for warmup/timing, and a manifest-driven
evaluation runner. Read INTEGRATION_READINESS.md (archived: `git show 8c48730:ocr/INTEGRATION_READINESS.md`) for
copyable Python handoff code, coordinate/order/error semantics, worker/privacy rules
and exact remaining decisions for Mira and Ahmad. This remains standalone PaddleOCR,
not an Ollama/Qwen component or an integrated backend endpoint.

### Environment setup

Reuse the existing `.venv-ocr` on this machine. On a **fresh** compatible Mac only:

```bash
python3.12 -m venv .venv-ocr
.venv-ocr/bin/python -m pip install -r ocr/requirements.txt
.venv-ocr/bin/python -m pip check
```

[`requirements.txt`](requirements.txt) pins the tested direct dependencies, including
PaddleOCR 3.7.0, PaddlePaddle 3.3.0, PaddleX 3.7.2 and the actual installed OpenCV
provider (`opencv-contrib-python`, not a second OpenCV wheel). It is not a complete
transitive lockfile or cross-platform validation. Do not mix these with the root
Python 3.13 backend requirements. No installation/upgrade was performed here.
Separately provision approved local inference exports only if missing; repeat
benchmarks reuse the existing four exports and never provision/download weights.

For real extraction, configure the process **before any Paddle import**:

```bash
export PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True
export PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex"
export HF_HUB_OFFLINE=1
export HF_DATASETS_OFFLINE=1
```

The evaluation CLI also forces offline/source-check flags before initializing models.
The pure evidence converter never imports Paddle or performs networking/persistence.
The library's caller controls process-wide vendor configuration; local model paths
alone are not a replacement for disabling vendor connectivity probes.

### Reproducible evaluation

```bash
# Generate a NEW ignored corpus directory; existing artifacts are never overwritten.
# Requires macOS Swift/CoreText; uses known renderer-input text as ground truth.
.venv-ocr/bin/python -m ocr.build_evaluation \
  --output-dir models/ocr/my-new-evaluation

# Check hashes, provenance, labels, limits and missing-data coverage without models:
.venv-ocr/bin/python -m ocr.evaluate \
  models/ocr/my-new-evaluation/manifest.json --validate-only

# Explicit offline real-model run; report may contain text and ground truth:
.venv-ocr/bin/python -m ocr.evaluate \
  models/ocr/my-new-evaluation/manifest.json \
  --report models/ocr/my-new-evaluation/results.json --repeats 3 \
  --arabic-profiles default compact binarized

# BOTH original extractor and new readiness/metrics/adapter tests (mock inference):
.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr*.py' -v
```

The checked-in [`evaluation_manifest.template.json`](evaluation_manifest.template.json)
contains **21 missing-data rows**, covering seven requested real-camera scenarios
for en/fr/ar. It contains no fabricated labels or images. Replace pending rows only
with approved images, independently verified text, declared usage rights/provenance,
relative image paths and current SHA-256 hashes. Keep the populated corpus/reports
under ignored storage, never in Git. Paths/symlinks escaping the manifest directory,
URLs, unknown languages, duplicate IDs, invalid images, missing verification and
changed hashes fail validation before model loading. An intentionally empty ground
truth string is valid for a verified no-text image; missing labels are `null`.

Generated probes are project-owned synthetic text, not street photographs or product
packaging. They cover clean signs/notices, Arabic font/number/mixed-script cases,
diacritics, and deterministic dim/low-contrast/rotation/perspective variants. Rotation
expands the canvas to avoid cutting off the text; perspective maps all source corners
inside the output canvas. Transforms are evaluation-only, not new runtime preprocessing.
Synthetic reference text is exact renderer input, never guessed from an image or copied
from OCR output. Derived images share source text and are not independent real examples.

The report records per-image resolution, SHA-256, configured language/profile,
provenance, raw evidence, three warm timings, repeat consistency, initialization and
first-extract timing separately, package/hardware data and source/model fingerprints.
Quality uses the first measured run per unique image/configuration; repetitions do
not inflate accuracy sample size. CER is pooled NFC code-point edit counts, retaining
spaces/newlines/punctuation/digits/diacritics. WER uses NFC whitespace tokens, preserving
case and punctuation; it is not Arabic morphological segmentation. Exact match uses
NFC; verbatim equality is also recorded. No text is repaired, reordered or aligned to
expected labels for these metrics. Detection precision/recall is deliberately absent
because verified region-level ground truth is not available.

Runtime failures remain failures in the report, never empty successful results.
Failed first runs are excluded from CER/WER and counted as non-exact in end-to-end
exact-match accuracy; coverage and failure counts must accompany every score. All-
failed groups have `null` CER/WER. CLI exit 0 means the evaluation completed, **not**
that the recognized text was correct; runtime/initialization failures exit 1.

Fresh-extractor initialization includes lazy vendor import on the first engine;
later engines share process/runtime/OS caches. First extract is separately recorded,
and warm processing includes input decode/copy, existing preprocessing, prediction,
parsing and evidence conversion; it excludes fixture generation and report writes.
These are CPU observations under uncontrolled background load, not cold-process
comparisons, memory benchmarks, throughput guarantees or evidence of real-world accuracy.

Measured tables and retained Arabic regressions are in [EVALUATION.md](EVALUATION.md#manifest-evaluation-and-readiness-november-13-2026)
and [ARABIC_EXPERIMENTS.md](ARABIC_EXPERIMENTS.md). The original default remains unchanged;
no profile is recommended universally and no new model/preprocessing pipeline was added.

### Final readiness validation — November 13, 2026

**78 OCR unit tests passed** (45 existing + 33 new), and `pip check`/whitespace checks
passed. Real evaluation completed 165 measured inference calls across 25 synthetic
images/55 language-profile records with zero runtime failures, using only the four
existing local model exports. Clean en/fr/ar path, BGR-array, legacy CLI and evidence
conversion/reuse checks also passed. Source/model/image hashes and all failures are
retained in ignored reports; [measured tables](EVALUATION.md#manifest-evaluation-and-readiness-november-13-2026)
separate recognition quality, initialization and warm timing.

This does **not** establish real-camera accuracy: 21 scenario/language cells are
explicitly missing, detection precision/recall is unmeasured, and Arabic reading
order/diacritics/digits/mixed text remain unreliable. No default profile was changed.
Mira's pipeline/storage and Ahmad's FastAPI/Qwen evidence flow still require agreement
and integration; no route, database or teammate implementation was modified. No iOS
files, models or environment packages were changed; no commits, pushes, merges or
branch switches were performed. New source includes the adapter/schema, manifest
builder/template, evaluator, tests, direct dependency pins and readiness document.

## Stabilization review

The final client stabilization preserves this OCR implementation, lazy and
thread-safe model reuse, confidence/polygon evidence v1, CLI and opt-in Arabic
profiles. No metrics, thresholds, models or evaluation data were changed.
The 78 unit tests were rerun, and the provisioned local models completed the
multilingual synthetic API/array/CLI smoke check offline. Each of its three
fixtures matched exactly; this is not evidence of improved real-world accuracy.
Arabic remains less reliable with mixed numerals and complex text. Native Arabic
TTS also remains somewhat unnatural (a separate iOS voice limitation).

Fresh artifacts are `/tmp/worldoutloud-stabilization/ocr.log`, `ocr-cli-help.log`,
`ocr-smoke.log` and `ocr-smoke/results.json`. No models were downloaded. The
client integration handoff (archived: `git show 8c48730:mobile/INTEGRATION_HANDOFF.md`) lists the pending
OCR/detection/frame-identity/database agreements with Mira and Ahmad. No CV,
backend or database integration was performed.
