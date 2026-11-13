# Complex Arabic experiments — November 11, 2026

Two **opt-in** profiles have measured aggregate gains; the original default is
unchanged because neither experiment is consistently better on every image.
Complex numbers, time punctuation and mixed-script reading order remain
unreliable. No recognized text is repaired, reversed, or inferred from ground
truth. The public input/output/JSON and error contracts remain intact.

Environment: Mac M4, Python 3.12.15 ARM64, PaddlePaddle 3.3.0,
PaddleOCR 3.7.0, PaddleX 3.7.2. All existing local model exports were reused.
No model downloads, package installs, or version changes were needed.

## Corpus and metric

`ocr/arabic_benchmark.py` defines six development images (18 rows, 233 reference
characters) and four held-out-content validation images (12 rows, 135 reference
characters). Fixtures use CoreText-rendered logical Arabic in Arial, Tahoma and
Geeza Pro at 90 px, with a 72 px smaller-text case. They include the original
challenge/control, Western/Eastern digits, times, decimal punctuation, phone
numbers, Arabic comma/question mark, and Latin `LAB`, `Wi-Fi`, `A-12`, `B2`, `OK`.
All fixtures are synthetic; there is no private media or real-camera evaluation.
Validation was used to decide whether to change defaults; it is not an untouched
final accuracy test. Repeated runs are not additional independent examples.

CER is Levenshtein edits divided by NFC Unicode reference code points, retaining
spaces, digits, punctuation, diacritics and newlines. NFC applies only to the
metric, never to returned OCR text. Reported corpus CER pools edits/characters,
rather than averaging image percentages. Raw CER joins API segments with newline,
matching the CLI contract. Diagnostic aligned CER uses known fixture row centers
and RTL geometric segment ordering; it does not change product output, merge
model segments in production, or select text using the reference.

Warm timings exclude model initialization and file/fixture rendering I/O, include
preprocessing and prediction parsing, and are medians over three repetitions per
image. Profile order alternates between repetitions. The final timing runs were
performed without another inference workload running concurrently. They are
small synthetic observations, not performance guarantees.

## Measured before/after

| Corpus / metric | Default baseline | `compact` | `binarized` |
| --- | --- | --- | --- |
| Development raw CER | 41.20% (96/233) | 29.61% (69/233) | 35.62% (83/233) |
| Validation raw CER | 27.41% (37/135) | 26.67% (36/135) | 23.70% (32/135) |
| Development aligned CER | 28.76% | 29.61% | 27.90% |
| Validation aligned CER | 25.93% | 26.67% | 23.70% |
| Development median warm seconds/image | 0.450 | 0.305 | 0.450 |
| Validation median warm seconds/image | 0.453 | 0.308 | 0.452 |

`compact` reduces observed warm time by about 32%; much of its raw CER gain is
from less fragmented detection/ordering, not improved numeric recognition.
Its aligned CER is slightly worse than baseline. `binarized` has a modest
recognition/aligned CER gain on these samples, with essentially unchanged speed.
Neither is a universal improvement: the smaller validation fixture regresses
from 12.90% to 19.35% CER with `compact`, while `binarized` regresses another
validation image from 21.62% to 24.32%. On the mixed-script development page,
CER is 58.33% baseline, 50.00% compact, and 61.11% binarized. These regressions
are why both profiles require explicit selection.

### Original failing challenge

Reference: `مختبر الحاسوب` / `الغرفة: 204` / `الوقت: ١٢:٣٠` (38 characters
including two newlines). Baseline raw CER is **55.26% (21/38)**; geometry-aligned
CER is **23.68% (9/38)**. Correctly recognized words split into separate segments
account for much of that difference. The remaining errors include missing
numbers, punctuation and spaces.

| Profile | Actual API segments | Raw CER |
| --- | --- | --- |
| default | `الحاسوب`, `مختبر`, `الغرفة`, `الوقت١٢٣` | 55.26% (21/38) |
| compact | `مختبر الحاسوب`, `الغرفة`, `الوقت٣` | 28.95% (11/38) |
| binarized | `مختبر الحاسوب`, `الغرفة`, `الوقت٢٣` | 26.32% (10/38) |

All three still fail exact matching. The tuned profiles improve the first-row
layout but do not recover the missing `204` or full time. Their challenge aligned
CER is 11/38 and 10/38 respectively, slightly worse than baseline 9/38.
Do not describe this challenge as solved or report raw CER gain as purely
character-recognition improvement.

## Failure localization and rejected experiments

- **Detection/segmentation:** baseline splits `مختبر الحاسوب` into two boxes and
  returns the left box before the right box. Compact/thresholded images often
  produce one correct row. Coordinates are validated in original image space.
- **Recognition:** direct recognition of foreground-bounded, padded known-row
  crops returns `مختبر الحاسوب`, `الغرفة`, `الوقت٢٣`. The digits/colon losses
  persist even without detection. Confidence can remain high for incomplete text.
- **Unicode/mixed-script order:** pure Arabic words retain correct logical scalar
  order. A diagnostic spy observed the single existing upstream bidi call:
  `A-12 بابلا` -> `A-12 الباب`, `لصتم :Wi-Fi` -> `Wi-Fi: متصل`,
  `LAB 204ربتخم` -> `LAB 204مختبر`. Some Latin/Arabic block order differs from
  the rendered logical reference within one crop. The adapter adds no bidi pass
  and does not reverse strings. Blind reversal would corrupt correct words.
  English-only recognition was also evaluated on the mixed fixture; it does not
  provide a reliable Arabic substitute. No confidence-based model switching or
  automatic script inference was implemented.

The development sweep compared 12 profiles: baseline; max detector side 960 or
1280; min side 960; lower detection thresholds; unclip ratio 2; max960+unclip2;
half/double image scaling; Otsu binarization; CLAHE; and white padding. Upscaling,
high detection resolution and padding were slower and/or inconsistent. CLAHE
did not improve validation CER. None was enabled by default.

Four supported fixed recognition input shapes were tested: `[3,48,320]`,
`[3,48,640]`, `[3,64,640]`, `[3,48,160]`. Wider shapes sometimes recover `204`
but introduce letter substitutions such as `الخرفة` and damage other text;
mixed-script strings can become less accurate. These recognizer-shape changes
were rejected. No weights or Paddle versions changed.

## Implemented profiles and regression checks

`OCRExtractor(language="ar", arabic_profile="compact")` passes supported
`text_det_limit_side_len=960`, `text_det_limit_type="max"`, and
`text_det_unclip_ratio=2.0` settings to PaddleOCR 3.7.0 `predict()`.
`arabic_profile="binarized"` applies grayscale/Otsu/3-channel conversion using the
already installed OpenCV; dimensions are unchanged. No general frame selection,
quality scoring or teammate preprocessing code was added. Default en/fr/ar
remains untouched, and non-default Arabic profiles are rejected for en/fr.
The CLI accepts `--arabic-profile` with the same three existing JSON keys.

All original 34 unit tests plus new CER/profile/concurrency/error/coordinate
regressions are run with:

```bash
.venv-ocr/bin/python -m unittest discover -s tests -p 'test_ocr.py' -v
```

The original English smoke, standard en/fr/ar smoke, and standard smoke with
each opt-in Arabic profile are rerun with real models and CLI subprocesses.
The strict challenge is also rerun for every profile and deliberately retains
its nonzero exit rather than weakening expected text. Profile outputs are
stored separately, so the default challenge report remains available.

Final verification: **45 OCR unit tests passed** (the original 34 plus 11
regressions). English smoke and standard multilingual smoke for all three
profiles exited 0; each strict challenge exited 1 as recorded above. Confidence,
polygon and JSON checks passed for those real runs. `pip check`,
`git diff --check`, and whitespace checks covering untracked OCR files passed.
The full backend suite was not rerun for this OCR-only change; its dependencies
remain outside `.venv-ocr`. Existing nonfatal sysctl/ccache warnings remain.

## Reproduce and inspect

Set `PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True`,
`PADDLE_PDX_CACHE_HOME="$PWD/.venv-ocr/.paddlex"`, and `HF_HUB_OFFLINE=1` for
model-backed commands. From the repository root:

```bash
.venv-ocr/bin/python -m ocr.arabic_benchmark \
  --profiles baseline max960_unclip2 otsu --repeats 3
.venv-ocr/bin/python -m ocr.arabic_benchmark --split heldout \
  --profiles baseline max960_unclip2 otsu --repeats 3
.venv-ocr/bin/python -m ocr.smoke_test
.venv-ocr/bin/python -m ocr.multilingual_smoke_test
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --arabic-profile compact
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --arabic-profile binarized
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --challenge
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --challenge --arabic-profile compact
.venv-ocr/bin/python -m ocr.multilingual_smoke_test --challenge --arabic-profile binarized
git diff --check
```

Benchmark `max960_unclip2` corresponds to public `compact`; `otsu` corresponds to
`binarized`. `models/ocr/arabic-benchmark/` holds ignored rendered fixtures,
before-source snapshot, full sweep/comparison JSON, per-image expected/actual
strings, polygons, CER counts, timings, hashes, oracle crops, bidi diagnostics,
recognizer-shape results and smoke logs. Validation comparisons are synthetic
and sequential; accuracy on real consented phone frames remains unmeasured.
These experiments completed before milestone publication.

## Readiness evaluation extension — November 13, 2026

The new manifest-driven [evaluation](EVALUATION.md#manifest-evaluation-and-readiness-november-13-2026)
compares all three public profiles on exactly the same **15 synthetic Arabic images**,
including the prior six development/four used-validation pages, four derived
lighting/geometry variants and one new diacritics page. No existing profile/model
settings or default behavior changed. No real-camera data was supplied.

| Profile | Aggregate raw CER | Whitespace WER | Exact images | Median warm seconds |
| --- | ---: | ---: | ---: | ---: |
| default | 35.58% (201/565 chars) | 56.18% (50/89 words) | 3/15 | 0.468 |
| compact | 26.55% (150/565) | 51.69% (46/89) | 4/15 | 0.316 |
| binarized | 22.48% (127/565) | 50.56% (45/89) | 5/15 | 0.462 |

These are actual CPU observations with three timing repetitions per image/profile,
not independent real-world accuracy estimates. Easy standard-text variants share
source text and bias aggregate scores; prior validation already influenced tuning.
All repeated texts were consistent, but neither tuned profile was uniformly better.
Compact regressed on numeric, smaller-font and diacritics pages; binarized regressed
on mixed-script and selected validation/challenge pages. On the previous validation
subset binarized improved CER while worsening WER to 79.17% versus 58.33% default.
The diacritics page failed all profiles (CER 32.43%, 48.65%, 32.43% respectively).

Default remains the compatibility baseline; choose experimental profiles explicitly
only with task-specific evidence, not confidence-based automatic selection. No new
preprocessing or model is justified by these limited synthetic measurements. Refer
to EVALUATION.md for initialization scope, environment, missing-data coverage,
per-split metrics, artifact hashes and the remaining real-camera/detection gaps.
