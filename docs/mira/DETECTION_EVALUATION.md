# CPU object-detection accuracy evaluation

This evaluates the existing `Detector` wrapper for YOLO26n and RF-DETR Nano.
It does not use PostgreSQL, the ingestion pipeline, or COCO mAP dependencies.
The existing `evaluation.py` COCO benchmark remains available for mAP; the
metrics here describe one confidence operating point, not average precision.
No real annotations or accuracy results are supplied.

## Label five images

1. Put five consented images in `data/detection-eval/images/` (already ignored).
   Use JPEG/PNG with pixels physically upright, without EXIF orientation rotation.
   Use varied scenes and include a negative image if appropriate. Five images
   provide a pilot evaluation, not a statistically reliable accuracy estimate.
2. Open each original image in an editor that displays pixel coordinates.
   Record its exact width and height. Do not resize after labeling.
3. Label every visible instance in the models' common COCO class vocabulary.
   Use the detector class spelling (for example `person`, `chair`, `cell phone`);
   matching ignores capitalization and surrounding whitespace only. Do not infer
   hidden objects or use model output as ground truth. Agree an occlusion policy
   before labeling; use tight boxes around the visible extent consistently.
4. Write `data/detection-eval/annotations.json` in the format below, with one
   image entry per file (five entries). `objects: []` explicitly means no objects
   from the evaluated vocabulary are present. Do not use it for unlabeled images.
   Boxes are `[x_min, y_min, x_max, y_max]` in original-image pixels, measured
   from the top-left, with exclusive right/bottom edges: width is `x_max-x_min`.
5. Review every box and class manually, ideally with a second person. Fully label
   the common vocabulary: all predictions count, so an omitted real object would
   incorrectly become a false positive. Keep the files and annotations fixed
   while comparing models. Store annotations locally with the private images.

Schema illustration only, **not an annotation to evaluate** (replace all strings
in angle brackets with your own measurements and labels; dimensions are numbers):

```text
{
  "version": 1,
  "images": [
    {
      "file": "<filename relative to images directory>",
      "width": <measured width>,
      "height": <measured height>,
      "objects": [
        {"label": "<COCO class>", "box": [<left>, <top>, <right>, <bottom>]}
      ]
    }
  ]
}
```

## Run

Use your existing environment with the two already tested detector packages and
locally provisioned weights. No new dependencies are required by this evaluator.
The unchanged Detector constructors use the libraries' default weight locations;
verify these are populated before running, since those libraries may download
missing checkpoints. The evaluator itself does not provision weights. Run from
the same repository working directory used for your successful detector tests.

```powershell
.\.venv\Scripts\python.exe -m backend.mira.detection_evaluation `
  --annotations data/detection-eval/annotations.json `
  --images data/detection-eval/images `
  --confidence 0.50 --warmup 3 `
  --output results/detection-eval.json
```

Both models run sequentially on CPU with identical original-resolution BGR image
copies. No quality selection, deduplication, resizing, or enhancement is applied
externally. Each model retains its native internal resize/normalization and the
existing wrapper's color conversion. Identical external inputs do not imply
identical internal transforms. This evaluates the existing model configurations.

The timer surrounds `Detector.predict` only, including its internal transforms
and postprocessing. It excludes decoding, copying, scoring, model construction,
and warm-up. Construction and warm-up times are recorded separately. Lazy
initialization during early predictions belongs to warm-up. Each image has one
measured call per model; repeat the command for timing variability. Run without
other heavy workloads. The JSON records versions, platform, input hashes, every
prediction, matches, per-image counts/times, and aggregate metrics. Preserve the
exact local checkpoints and record their hashes alongside the report; package
versions alone do not identify checkpoint contents. No bitwise determinism or
hardware-independent timing is promised.

## Read the report

Predictions at or above the confidence threshold are sorted by descending
confidence (ties retain output order). Each takes the highest-IoU unmatched
ground-truth box of the same class if IoU is at least 0.50. Ground-truth ties
use annotation order. Each prediction and object can match once. This is greedy
matching, not global maximum matching. Duplicate and wrong-class predictions
count as FP; a wrong class also leaves the corresponding true object as FN.

- TP: correctly matched detections; FP: unmatched retained predictions;
  FN: unmatched ground-truth objects.
- Precision = TP / (TP + FP): how many reported objects were correct.
- Recall = TP / (TP + FN): how many labeled objects were found.
- F1 = 2TP / (2TP + FP + FN): balances precision and recall.
- Mean IoU: average overlap of TP pairs only, not a penalty for missing objects.
  `null` means there were no matched pairs.

Aggregate metrics sum counts across images (micro averages). Aggregate mean IoU
averages all matched pairs. Undefined precision/recall/F1 denominators return
zero by convention. An image with no predictions contributes all its objects as
FN. An empty negative image contributes zero counts; false alarms on it are FP.
Compare the two `models[].summary` objects together with inference time and raw
counts. Use the same confidence threshold and dataset for both; choose thresholds
before inspecting test results. These metrics are not COCO mAP or safety evidence.

Synthetic automated verification, requiring no models or database:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_detection_evaluation.py -v
```

Keep private images/annotations under ignored `data/` and reports under ignored
`results/`. Do not add weights, private media, or `.env` to Git.
