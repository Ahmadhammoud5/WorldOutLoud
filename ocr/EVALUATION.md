# OCR evaluation results

The initial English test is recorded first. The later
[multilingual extension](#multilingual-extension) includes passing en/fr/ar
fixtures and a deliberately retained failing Arabic challenge.
Subsequent [complex Arabic experiments](ARABIC_EXPERIMENTS.md) add explicit
opt-in profiles, measured CER/runtime comparisons and further regressions.

## Initial English synthetic end-to-end smoke test

November 11, 2026, Mac M4: **PASS** using Python 3.12.15 ARM64,
PaddlePaddle 3.3.0, PaddleOCR 3.7.0 and PaddleX 3.7.2, on CPU.
No package versions changed and no runtime adapter fix was needed.

This is one generated English image, not a real-world accuracy or performance
benchmark. French/Arabic, phone images, blur, rotation and lighting remain
unevaluated. Recognition scores are not calibrated correctness probabilities.

## Fixture and results

`ocr/smoke_test.py` creates a 1000 x 360 white RGB image with black text in
80-pixel Arial Bold, at `(65, 45)` and `(65, 195)`. The fixture contains only
`COMPUTER LAB` and `ROOM 204`; no private media was used.

| Recognized text (exact) | Confidence | Polygon `(x, y)` in original image pixels |
| --- | --- | --- |
| COMPUTER LAB | 0.9760531783103943 | (64,45), (712,47), (711,132), (63,130) |
| ROOM 204 | 0.9984487295150757 | (62,195), (476,200), (475,285), (61,280) |

Both path and BGR NumPy array calls returned these results. The second call
reused the actual initialized pipeline. Every score was finite and within [0,1];
each polygon had four finite points inside the image, positive area, and occupied
the appropriate separate upper/lower region. JSON serialization with
`allow_nan=False` and a JSON round-trip passed.

CLI exit status was 0. Its stdout parsed as one JSON object containing
`language: "en"`, `text: "COMPUTER LAB\nROOM 204"`, and the same two lines.
Vendor diagnostics were on stderr. Observed path-call time including model
initialization: 2.0995 seconds; second array call: 0.2526 seconds. These individual
observations are not latency guarantees.

## Official model provisioning

Only the detection and English recognition inference exports were downloaded.
The official [detection model table](https://www.paddleocr.ai/main/en/version3.x/module_usage/text_detection.html)
and [recognition model table](https://www.paddleocr.ai/main/en/version3.x/module_usage/text_recognition.html)
link to these archives. Local SHA-256 values record the downloaded files; they
were not compared with separately published upstream checksums.

| Archive | Bytes | SHA-256 |
| --- | --- | --- |
| PP-OCRv5_mobile_det_infer.tar | 4935680 | `50446e5d01ac2a73d5319c89513281f6578414c888c602f9af13f93feefffc58` |
| en_PP-OCRv5_mobile_rec_infer.tar | 8007680 | `e595b4cf2ffad19fbb5a61ba345d63939577a3ab8717b6e5995642590c9101b4` |

Provisioning commands executed from the repository root:

```bash
mkdir -p models/ocr/downloads
curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 \
  --output models/ocr/downloads/PP-OCRv5_mobile_det_infer.tar \
  https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/PP-OCRv5_mobile_det_infer.tar
curl --fail --location --retry 3 --connect-timeout 20 --max-time 600 \
  --output models/ocr/downloads/en_PP-OCRv5_mobile_rec_infer.tar \
  https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/en_PP-OCRv5_mobile_rec_infer.tar
tar -tf models/ocr/downloads/PP-OCRv5_mobile_det_infer.tar
```

Both downloads completed with exit 0. A Python `tarfile` command then inspected
both archives, rejected absolute paths, parent traversal, links and unexpected
top-level directory names, refused to overwrite existing exports, and extracted
using `extractall(root, filter="data")` into `models/ocr/`. It wrote archive
sources, sizes and hashes to `models/ocr/downloads/manifest.json`. Models are
already provisioned on this machine; do not download or extract again to repeat
the smoke test.

## Repeat verification

```bash
# Generates the fixture, exercises real path/array inference and invokes the CLI:
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" \
HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.smoke_test

# The smoke runner invoked this CLI with the same environment variables:
.venv-ocr/bin/python -m ocr models/ocr/smoke/computer_lab.png \
  --language en \
  --detection-model-dir models/ocr/PP-OCRv5_mobile_det_infer \
  --recognition-model-dir models/ocr/en_PP-OCRv5_mobile_rec_infer

.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr.py' -v
git diff --check
git status --short --branch
git check-ignore -v models/ocr/smoke/results.json
```

All 23 existing OCR unit tests passed. `git diff --check` and additional
whitespace checks for untracked OCR files passed. The full backend suite was
not rerun for this isolated OCR smoke test.

Artifacts are under ignored `models/ocr/`: model exports and archives, the PNG
fixture, `smoke/results.json`, `smoke/cli.stdout.json`, and
`smoke/cli.stderr.txt`. The results file records versions, image SHA-256, scores,
polygons, timings, JSON checks and the exact CLI invocation. The runner replaces
its generated smoke artifacts when repeated; it never provisions model weights.

Paddle emitted a sandbox `sysctl: Operation not permitted` diagnostic and an
optional missing-`ccache` warning. Neither prevented inference or CLI success.
No installs, security-setting changes, teammate code edits, commits or pushes
were performed during this test.

## Multilingual extension

November 11, 2026: language presets implemented and real standard fixtures
**PASS** for `en`, `fr`, and `ar`. The original English smoke test still passes
unchanged with scores 0.976053/0.998449. Python 3.12.15 ARM64,
PaddlePaddle 3.3.0, PaddleOCR 3.7.0, PaddleX 3.7.2, and python-bidi 0.6.12
remain unchanged; no packages were installed during this extension.

The existing PP-OCRv5 mobile detector and English recognizer were reused. Two
official recognition exports were added using the same `curl` options and
validated `tarfile` extraction procedure as above (no existing exports replaced):

| Archive | Bytes | SHA-256 |
| --- | --- | --- |
| latin_PP-OCRv5_mobile_rec_infer.tar | 8202240 | `b23105a6a1ea38e32a97c5a0ddc7e8a9bbf541d8e47421e2c99e9ccabe29509c` |
| arabic_PP-OCRv5_mobile_rec_infer.tar | 8151040 | `a25c1f96cd0cda485b942851b5afb4a95bc4041a56c295bb4439190d53ee0a14` |

Total additional download: 16,353,280 bytes (16.35 MB), excluding extracted
copies. Archives, manifests and exports are ignored under `models/ocr/`.
Sources are the official model-table links:

- [Latin recognition export](https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/latin_PP-OCRv5_mobile_rec_infer.tar)
- [Arabic recognition export](https://paddle-model-ecology.bj.bcebos.com/paddlex/official_inference_model/paddle3.0.0/arabic_PP-OCRv5_mobile_rec_infer.tar)

### Standard real-inference fixtures

`ocr/render_fixture.swift` renders 1400 x 560 PNGs using macOS AppKit/CoreText
from logical Unicode. English/French use Arial 90; the Arabic standard fixture
uses Tahoma 90. Paragraph direction is explicit. No Python Arabic reshaper,
manual string reversal, or additional package is used. The images were visually
inspected; Arabic characters are contextually joined. This avoids the local
Pillow build's missing RAQM support.

All following strings match the expected Unicode scalar sequence exactly for
file input, BGR NumPy input, and the language-only CLI (`--language en/fr/ar`):

| Language | Actual recognized text | Model score |
| --- | --- | --- |
| en | COMPUTER LAB | 0.977860 |
| en | ROOM 204 | 0.998399 |
| fr | ÉCOLE FRANÇAISE | 0.999734 |
| fr | Entrée côté café | 0.999632 |
| fr | Cœur et œuvre | 0.985512 |
| ar | مرحبا بالعالم | 0.971935 |
| ar | الغرفة ٢٠٤ | 0.905678 |
| ar | مرحبا، بالعالم؟ | 0.969414 |

All scores are finite and within [0,1]. All polygons contain four finite points,
lie within the input image, and have positive area. JSON round-trips passed;
each CLI exited 0 with the unchanged `language`, `text`, `lines` keys and
`text`, `confidence`, `coordinates` segment keys. Each extractor reused its
initialized pipeline for its second (array) call. Models were loaded from local
exports with model-source checks disabled and Hugging Face offline mode enabled.

Arabic expected/actual code-point lists are saved in the report. In particular,
`٢٠٤` remains U+0662 U+0660 U+0664, the comma is U+060C, and the question mark is
U+061F. Arabic words match their logical Unicode order. The adapter applies no
reversal or bidi transform: PaddleX's existing Arabic `get_display` handling is
left intact. Passing this fixture does not establish arbitrary mixed-direction
reading order or general Arabic accuracy.

### Retained Arabic failures and investigation

The first real Arabic fixture used Arial 90 and expected:

1. `مختبر الحاسوب`
2. `الغرفة: 204`
3. `الوقت: ١٢:٣٠`

Actual returned segments were `الحاسوب`, `مختبر`, `الغرفة`, `الوقت١٢٣`.
Their scores were 0.998223, 0.997676, 0.991034 and 0.736214 respectively.
The first row split into two segments returned in spatial left-to-right order;
their individual Unicode strings are correct, but segment order is not RTL
sentence order. Numerals and punctuation were omitted on later rows, even with
high confidence. Our adapter intentionally does not merge/reverse vendor output
or invent missing characters. Geometry/JSON checks passed; text accuracy failed.

Nine rendered probes compared Arial, Geeza Pro and Tahoma across three text
sets, retaining all outputs in `models/ocr/multilingual/probes/results.json`.
The original time/ASCII-numeral case failed exact matching in all three fonts.
An exclamation mark in `مرحبا!` was dropped or misread. The standard Tahoma case
above passed including Arabic digits, comma and question mark. This is documented
font/content sensitivity, not a general solution to the failures.

`python -m ocr.multilingual_smoke_test --challenge` reproduces the original
failed Arial case, saves the failure, and **exits 1**. That failure must not be
reported as a passing test. The initial failed full-language run is also retained
as `models/ocr/multilingual/initial-failed-results.json`. These results argue
against using a high recognition score alone as proof of correctness.

### Tests, commands and artifacts

```bash
# Preserve the original English regression test:
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.smoke_test

# Standard en/fr/ar fixtures: exit 0.
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.multilingual_smoke_test

# Known difficult Arabic fixture: currently exit 1, intentionally retained.
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex" HF_HUB_OFFLINE=1 \
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --challenge

.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr.py' -v
.venv-ocr/bin/python -m unittest discover -s tests -p 'test_*.py' -v
git diff --check
```

All 34 OCR unit tests pass: the original 23 plus 11 new tests covering model
mapping, unsupported codes, manifest mismatch/missing files, Unicode preservation,
per-language concurrent initialization and serialized inference, English defaults,
and the CLI JSON/error contract. Full repository discovery was also attempted:
34 OCR tests passed, but three backend test modules failed to import FastAPI,
which is absent from `.venv-ocr`. The 81 baseline backend tests therefore remain
unexecuted in this isolated environment; backend dependencies were not installed.

`models/ocr/multilingual/results.json` contains actual text, scores, polygons,
expected/actual code points, timings, versions, renderer metadata, model reuse,
CLI commands and CLI results. Each language has an input JSON, PNG and CLI
stdout/stderr artifact alongside it. The challenge has separate artifacts under
`multilingual/challenge/`. Download provenance is in
`models/ocr/downloads/multilingual-manifest.json`.

No automatic language detection, translation, accent stripping, extra Arabic
bidi step, or shared backend/storage contract was added. Unit tests verify
concurrent behavior with mocks; real inference was evaluated sequentially.
Models/fixtures/caches remain Git-ignored; source changes are confined to OCR
files and `tests/test_ocr.py`. Whitespace checks include untracked OCR files.
The nonfatal missing-ccache and sandbox sysctl warnings remain. These evaluation
runs preceded milestone publication. Real camera images, more fonts, combining accents,
Arabic diacritics, blur, lighting, and mixed-language layouts still need evaluation.
