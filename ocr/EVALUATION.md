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

## Manifest evaluation and readiness — November 13, 2026

**Measured real PaddleOCR inference on synthetic images; no real-camera accuracy
claim.** The new manifest workflow supplements, rather than replaces, the retained
November 11 smoke/Arabic experiments. It does not change default recognition,
profiles, text ordering or the backend. All artifacts use existing local models.

### Dataset, provenance and missing coverage

`ocr.build_evaluation` generated **25 distinct PNGs** from exact renderer-input text:
English five, French five, Arabic fifteen. Thirteen base images include existing
English/French standards, six Arabic development pages, four previously used Arabic
validation pages, and one new explicitly rendered diacritics probe. Twelve derived
images apply dimming, low contrast, 15° rotation with expanded canvas, or perspective
mapping to the standard en/fr/ar pages. Ground truth is the logical Unicode input to
CoreText, never inferred from OCR or retrospectively edited to match predictions.
Installed fonts are Arial, Tahoma and Geeza Pro; no font binaries are distributed.
Arabic diacritic/rotated fixtures were visually inspected for shaping and clipping.

Clean/dim/contrast/perspective images are 1400×560; rotated images are 1498×904.
Each manifest entry records its image SHA-256, declared provenance, source text,
condition and split. Files must remain immutable during a run. Transforms preserve
visible source text but are idealized corruptions, not real low-light camera physics.
They are evaluation fixtures, not new runtime image-enhancement algorithms.

The manifest also explicitly records **21 missing real-camera cells**: street signs,
room numbers, printed labels, product packaging, short notices, lighting, and rotated/
perspective scenes, each for en/fr/ar. No labels/accuracy were fabricated for these
missing images. There is no verified region-level detection ground truth, so detection
precision/recall is **not evaluated**. No private images or recordings were collected.

Historical Arabic validation already informed profile decisions. Derived probes
reuse standard text and are correlated. Neither these splits nor the aggregate
below is an independent held-out estimate of visual-assistant accuracy.

### Environment and measurement

Apple M4 CPU, 10 logical cores, 16 GiB installed RAM; Darwin 27.0.0 ARM64,
Python 3.12.15, PaddlePaddle 3.3.0, PaddleOCR 3.7.0, PaddleX 3.7.2,
NumPy 2.3.5, Pillow 13.0.0, opencv-contrib-python 4.10.0.84 (cv2 4.10.0),
python-bidi 0.6.12. `OMP_NUM_THREADS=1`; OpenCV reported 10 threads. Device is CPU;
there were no concurrent evaluation workers, but other system/background load was
not controlled or measured. Installed RAM is hardware capacity, not peak OCR memory.
No packages, models or datasets were downloaded/installed during this milestone.

Every image was evaluated under its configured language; all fifteen Arabic images
were evaluated with **each** of default, compact and binarized. There were 55 image/
configuration records and three measured repeats per record (**165 timed calls**),
plus one initial extract per engine. Engines were initialized once and reused;
Arabic profile order alternated across repetitions. All 55 records had identical
recognized text across their three repeats. There were **zero runtime failures**.
Repeats are timing observations, not extra independent accuracy examples.

CER = total independent-image Levenshtein edits / total reference NFC code points;
spaces, newlines, punctuation, digits and diacritics remain. WER uses NFC whitespace
words, retaining case and punctuation; Arabic clitics are not morphologically split.
Exact match is whole-image NFC text equality. Raw text is newline-joined **vendor
order**, with no repair, geometric alignment or use of ground truth to select output.
These are end-to-end OCR text metrics, including detection/segmentation/order errors,
not isolated recognition-model accuracy. Empty-reference insertions have undefined
CER/WER (`null`); both empty is zero. Rates may exceed 100% due to insertions.

### Actual recognition and warm processing results

The aggregate is only a description of this constructed, correlated probe mix.
Detailed per-image/split evidence remains in the final JSON report.

| Language / profile | Images | CER (edits/reference chars) | WER (edits/reference words) | Exact images | Median warm seconds/call |
| --- | ---: | ---: | ---: | ---: | ---: |
| en / default | 5 | 1.90% (2/105) | 0.00% (0/20) | 3/5 | 0.500 |
| fr / default | 5 | 2.61% (6/230) | 0.00% (0/40) | 3/5 | 0.633 |
| ar / default | 15 | 35.58% (201/565) | 56.18% (50/89) | 3/15 | 0.468 |
| ar / compact | 15 | 26.55% (150/565) | 51.69% (46/89) | 4/15 | 0.316 |
| ar / binarized | 15 | 22.48% (127/565) | 50.56% (45/89) | 5/15 | 0.462 |

### Initialization and first-call scope

| Engine | Fresh-extractor initialization seconds | First extract seconds | Sum seconds |
| --- | ---: | ---: | ---: |
| en / default | 1.796 | 0.458 | 2.254 |
| fr / default | 0.085 | 0.491 | 0.576 |
| ar / default | 0.112 | 0.547 | 0.659 |
| ar / compact | 0.078 | 0.343 | 0.421 |
| ar / binarized | 0.078 | 0.480 | 0.557 |

Constructors themselves were approximately 9–12 microseconds and loaded no models.
Initialization was timed using the new optional `initialize()` method; normal lazy
extraction still works unchanged. The first English initializer includes the lazy
Paddle import. Later initializers reuse the process runtime; OS/vendor/filesystem
caches are warm. These numbers are **not a cold-machine/cold-process language
comparison**. First extract includes file decode/copy and first prediction. Warm
calls include decode/copy, existing profile preprocessing, prediction, parsing and
evidence conversion, and exclude renderer/report-writing time. Only three repeats
per image were recorded; medians are observations, not latency guarantees.

### Arabic tradeoffs and retained failures

All profiles used the same fifteen images and unchanged Arabic recognition weights.
No additional model, bidi pass, text correction or default-profile change was made.

| Arabic subset | Default CER / WER | Compact CER / WER | Binarized CER / WER |
| --- | ---: | ---: | ---: |
| Development, six pages | 41.20% / 62.16% | 29.61% / 56.76% | 35.62% / 59.46% |
| Previously used validation, four | 27.41% / 58.33% | 26.67% / 62.50% | 23.70% / 79.17% |
| Derived standard-text stress, four | 35.00% / 37.50% | 16.88% / 16.67% | 0.00% / 0.00% |
| New diacritics page, one | 32.43% / 100.00% | 48.65% / 150.00% | 32.43% / 100.00% |

`binarized` had the lowest aggregate CER on this mix, aided by four correlated
standard-text transforms. It still regressed on challenge-Tahoma (63.16→65.79% CER),
mixed Arabic/English (58.33→61.11%), and a previous validation page (21.62→24.32%).
Lower CER did not guarantee lower WER: on previous validation it raised WER from
58.33% to 79.17%. It is not a universally better recognition profile.

`compact` was approximately 33% faster in median warm calls here, but regressed on
the numeric page (41.67→47.22% CER), smaller text (12.90→19.35%), and diacritics
(32.43→48.65%). Default and binarized also failed the diacritics page. Western/Arabic
digits, times, punctuation, Latin/Arabic mixing and vendor segment order remain
failure modes. Model scores are not calibrated correctness and must not repair or
replace independently checked ground truth.

The original difficult challenge remains non-exact under all profiles. Clean
English/French controls were exact; their nonzero aggregate CER with zero WER comes
from line splitting/newline/spacing differences in distorted images, not permission
to normalize the actual evidence. Five variants of the same simple content do not
establish general English/French accuracy.

**Decision:** preserve default for compatibility and as the baseline. Keep compact
and binarized explicit opt-ins with these measured tradeoffs, not automatic fallbacks
or a general deployment recommendation. Obtain independent, appropriately licensed/
consented real-camera validation and task-specific acceptance thresholds first.

### Reproduction, compatibility and artifacts

Use the commands in [README.md](README.md#reproducible-evaluation). The run used
`models/ocr/integration-readiness-2026-11-13/manifest.json` and saved the final output
as `results-final.json` in that ignored directory. The earlier `results.json` is a
retained initial run; its text results agree, but it lacks the final OpenCV-provider
metadata. Do not overwrite earlier artifacts or compare timing runs as if they were
independent accuracy sets. The final manifest SHA-256 is
`03703999052b050e720752c540cecb9d5f7d48e5e57079b9e53bd8bd45f0a3f6`.
The final report records model/export and source-code hashes, resolution, provenance,
expected text, raw evidence, confidence/polygons, timing arrays, coverage and failures.
Generated images, model files, caches and reports remain ignored and outside Git.

A separate real-model compatibility check passed for the three clean en/fr/ar
controls: path and BGR-array text equality, unchanged caller pixels, pipeline reuse,
converter/`OCRLine.to_dict()` equivalence, finite confidence/polygons, strict JSON
round-trip, and the original CLI's exact `language`, `text`, `lines` key contract.
It is recorded as `integration-qa.json`, with legacy CLI stderr alongside it, in
the ignored corpus directory. This does not prove general recognition quality or
integration with another student's code.

The current **78 OCR unit tests passed**, including the original 45 and 33 new
adapter/metrics/manifest/warmup/CLI cases. They use mocks and generated images, require
no weights, and are separate from the real-model results above. `pip check` passed.
No iOS files or backend/Mira implementation was changed. Integration readiness and
remaining contracts are documented in INTEGRATION_READINESS.md (archived: `git show 8c48730:ocr/INTEGRATION_READINESS.md`).
