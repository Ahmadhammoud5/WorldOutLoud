# Design and responsibilities

## Scope and flow
Mira owns OpenCV selection, detector comparison, database design, search and evaluation. Other members own camera transport, OCR engine, Qwen/VLM, speech, mobile app and dashboard.

Phone decoder -> BGR image plus capture time -> resize -> blur/interval/duplicate gates -> optional CLAHE -> detector plus OCR callback -> SQLite transaction -> retrieval -> assistant evidence.

Sharpness is measured before contrast enhancement. Duplicate rejection uses the last accepted frame; a 15-second heartbeat preserves some temporal coverage of unchanged scenes. There is no semantic importance classifier. Small or local text changes require testing and threshold tuning.

## Data model
frames (1) -> objects (many); frames (1) -> embeddings (zero or one).

Frames store JPEG bytes, UTC time, stream ID, recording offset, dimensions, quality scores, enhancement status, detector name, OCR text and caption. Objects store labels, confidence and xyxy boxes in processed-image coordinates. Embeddings record model identity, float32 vector bytes and dimensions. Foreign keys cascade deletion. Pixel data and metadata use one transaction.

SQLite avoids a separate database service. JPEG BLOBs prevent orphaned image files; measure storage and write performance before scaling. Each worker owns a connection; the server integration must manage serialized writes and retries. Source authentication and transport security belong to server integration.

## Retrieval decisions
Time/object filters are indexed. Object names use exact casefolded labels; multiple labels must appear in the same frame. Text uses literal Unicode casefolded substring matching over OCR and captions. Results are newest first. The assistant translates questions to explicit filters and uses retrieved images as evidence. Correct SQL does not establish semantic relevance.

CLIP is optional and uses cosine similarity between normalized image/text vectors, with time and stream filters. It does not automatically fall back from SQL; the assistant chooses the retrieval method. Benchmark matched query sets before deciding to deploy it. Multilingual relevance requires specific testing.

## Presentation outline
1. Explain why storing every camera frame is wasteful.
2. Demonstrate blurred, repeated and dark frame handling.
3. Show tables and one frame with objects, text and time.
4. Retrieve a sign by text/time and a chair by object.
5. Present measured detector accuracy/latency/resource tradeoffs.
6. Compare basic and semantic retrieval failures/successes.
7. Explain integration boundaries and limitations.

## Experimental work remaining
Collect consented footage, split by recording to avoid leakage, calibrate thresholds, annotate test images, run both detectors, test alongside Qwen, connect OCR, judge retrieval questions and report failures. The brief requires no face recognition, uncertainty in answers and deletion of old frames. The prune command must be scheduled by the server team.
