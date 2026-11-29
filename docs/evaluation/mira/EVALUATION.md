# Mira evaluation entry points

## Safe functional checks

Run from the repository root in the existing environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

PostgreSQL tests skip without MIRA_TEST_DSN. For committed-write, caption persistence,
retention and independent-connection checks, explicitly configure a separate `_test`
database as described in [README.md](README.md). Each test owns a new schema and
cleans up only that schema. No default observation table is truncated or reset.

## Standalone synthetic demonstration (run in Phase 3)

Set MIRA_EVALUATION_DSN to an explicit PostgreSQL test connection. No database is
created by the script; all fixture storage lives in a rollback-only UUID schema.

```powershell
.\.venv\Scripts\python.exe tools/mira/demo.py --output data/mira/SYNTHETIC_DEMO_RESULTS.json
```

This injects synthetic detections/OCR and exercises Pipeline/Database; it is not
model accuracy. Importing the script has no effects. Old positional SQLite paths
are unsupported and produce an argument error.

## Detection

[DETECTION_EVALUATION.md](DETECTION_EVALUATION.md) documents fixed-IoU CPU evaluation,
manual ground truth, confidence settings, timing and JSON reports. Never score
unapproved/incomplete labels. One-image pilot results are not general accuracy.

The optional COCO mAP benchmark requires requirements/mira/coco.txt and real,
fully labeled COCO-format annotations. Provision dependencies/weights separately:

```powershell
.\.venv\Scripts\python.exe -m backend.mira benchmark --model yolo26n --annotations data/coco/test.json --images data/coco/images --device cpu --output results/yolo26n-coco.json
```

This reports AP50:95/AP50 and resource samples using native model transforms, not
identical internal model resolutions. Inference excludes decoding/model loading;
FPS is inference-only. Keep annotations and weights fixed and repeat measurements.

## Retrieval

[RETRIEVAL_EVALUATION.md](RETRIEVAL_EVALUATION.md) documents deterministic PostgreSQL
fixtures, repeated timings, exact expected results and no-match handling. Synthetic
retrieval correctness is not semantic relevance or production-scale performance.
Structured evaluation of approved real recordings is separately available via:

```powershell
.\.venv\Scripts\python.exe -m backend.mira --db YOUR_AUTHORIZED_DATABASE evaluate-retrieval data/retrieval_queries.json --k 5
```

That legacy ranked utility rejects no-relevant-frame cases and divides precision@k
by k. Use the isolated evaluator for explicit no-match checks. Semantic options are
disabled; no implicit CLIP fallback occurs.

## Remaining measurements

Evaluate frame usefulness/blur and duplicate filtering on held-out recordings,
including discarded frames, small text changes and low light. Compare downstream
OCR/detection before/after enhancement. Measure Qwen coexistence, device ingestion,
storage growth and representative concurrent workloads separately. Full answer
accuracy, accessibility and user feedback require the integrated team system.
