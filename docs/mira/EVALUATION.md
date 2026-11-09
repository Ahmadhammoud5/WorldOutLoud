# Evaluation protocol

## Functional behavior

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_mira_core.py' -v
.\.venv\Scripts\python.exe tools/mira/demo.py data/mira/new_demo.sqlite
```

The synthetic demo injects objects/text. Its scores verify plumbing, not real-world accuracy.

## Frame selection
Label frames as sharp/blurred and useful/redundant, including small sign changes, low light and motion. Tune only on development clips; hold out recordings for test. Report blur precision/recall, useful-frame retention recall, duplicate rejection precision, storage reduction, processing latency and missed-sign examples. Evaluate enhancement using downstream OCR/detection quality, not only brightness. Test discarded frames too, since retrieval over retained frames can hide selection losses.

## Detection
Use the same fully annotated consented test images for both models, including empty images. COCO JSON needs images, categories and annotations; each annotation needs id, image_id, category_id, bbox [x,y,width,height], area and iscrowd. Category names must match pretrained labels, e.g. chair. Label every relevant instance. Split related footage by recording to avoid leakage.

```powershell
.\.venv\Scripts\python.exe -m backend.mira benchmark --model yolo26n --annotations dataset/test.json --images dataset/images --device cpu --output results/yolo26n.json
.\.venv\Scripts\python.exe -m backend.mira benchmark --model rfdetr-nano --annotations dataset/test.json --images dataset/images --device cpu --output results/rfdetr-nano.json
```

The evaluator processes all test images without frame rejection. It uses COCO AP with maxDets=100, confidence floor 0.001, three warmup passes, synchronized serial timing, and native model input settings. This compares deployable defaults, not architectures at equal resolution. AP=-1 means an unavailable category/size metric. Record input resolutions, hardware, weight hashes, versions, power mode and CPU/GPU configuration. Use fresh processes and repeat runs to report variability.

Timing includes model preprocessing/postprocessing, excludes decoding/model load. Inference FPS is not live throughput. RAM is sampled after prediction and may miss peaks. Process CPU samples may exceed 100% on multicore and include between-sample work. GPU memory means PyTorch allocated memory, not total VRAM; GPU utilization is not collected. Use a device monitor for total VRAM/utilization.

Use separate test subsets for low light. Small-object AP uses COCO annotation area. Also run live capture with Qwen active on a fixed workload and report capture-to-store latency, dropped frames, Qwen delay, total VRAM and end-to-end FPS. The benchmark does not launch Qwen or simulate that workload.

| Metric | YOLO26n | RF-DETR Nano |
| --- | --- | --- |
| Test images / objects | pending | pending |
| AP50:95 / AP50 | pending | pending |
| Small-object / low-light AP | pending | pending |
| Mean / p95 inference ms | pending | pending |
| Inference FPS | pending | pending |
| RAM / GPU allocation MB | pending | pending |
| Live FPS with Qwen | pending | pending |
| Selected model and reason | pending | pending |

## Retrieval
Prepare 20-30 realistic questions with all relevant stored frame IDs manually judged before examining output. Include time, object, text, combined filters, paraphrases, multilingual questions and no-match cases. IDs depend on the database snapshot. JSON query times use UTC epoch seconds. `examples/mira/retrieval_cases.json` illustrates format and is not a test set for your recordings.

```powershell
.\.venv\Scripts\python.exe -m backend.mira --db data/mira/demo.sqlite evaluate-retrieval data/mira/demo_queries.json --k 1
.\.venv\Scripts\python.exe -m backend.mira evaluate-retrieval dataset/retrieval_queries.json --k 5
```

Report precision@k (always divided by k), recall@k, truncated reciprocal rank (mean is MRR@k), binary nDCG@k and query latency. Scoring rejects no-relevant-frame cases; evaluate false positives and abstention separately on those. Save query judgments and database snapshot identity. Translating a natural question to filters is part of assistant evaluation; this module accepts explicit filters.

For CLIP use a parallel query file with `query: {"text":"somewhere to sit"}`, optional start/end/stream and the same relevant IDs. Run semantic-index, then evaluate-retrieval with --semantic. Measure indexing/load time, memory, query latency and relevance gains. Add semantic search only if the held-out results justify its resource costs. Test multilingual behavior rather than assuming support.

Answer accuracy, voice quality and user feedback need the full team system. Retrieval scores do not establish answer correctness.
