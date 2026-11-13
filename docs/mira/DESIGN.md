# Mira module design and integration limits

Decoded BGR frame + epoch capture time -> OpenCV resize/quality/duplicate gates
-> optional CLAHE -> detector/OCR callback -> PostgreSQL transaction -> retrieval.
No live streaming endpoint, question parser, caption generator or async FastAPI
frame-provider adapter is supplied. Ahmad owns backend composition; Karim owns OCR
and transport. Coordinate the shared contracts in docs/ASSISTANT_API.md first.

## Storage and retrieval

frames stores JPEG BYTEA and metadata; objects stores labels/confidence/boxes;
embeddings remains reserved, but semantic retrieval is explicitly disabled.
Foreign keys cascade dependent rows when authorized retention deletes a frame.
Time, stream/time and label/frame indexes support exact structured filtering.
OCR/caption search is a literal lowercase substring scan, not Unicode casefold
or semantic search. Multiple labels mean AND; time boundaries are inclusive.

Autocommit prevents reads from leaving implicit transactions. Explicit write
transactions keep pixels, labels and caption updates atomic; caller-owned outer
transactions intentionally control durability. Use a worker-owned connection and
one selector per camera stream. Offload blocking calls; agree cancellation, source
identity, authorized retrieval scope, freshness and retention before integration.
Connection/query timeouts are configured; operational failures must propagate.

## Frame selection limits

Blur is measured before enhancement. Duplicate detection compares only the last
accepted image using dHash and thumbnail difference, with a sharp-frame heartbeat.
Small text changes may be missed. Thresholds require camera-specific evaluation;
CLAHE cannot reconstruct missing detail. Rejecting frames can harm later retrieval,
so evaluate useful-frame retention independently from search correctness.

## Status and remaining work

The fixed-threshold detection evaluator and isolated PostgreSQL retrieval evaluator
are available. Local pilot reports are preliminary and ignored. Semantic commands
raise a helpful error until a PostgreSQL implementation is tested. No navigation
safety or identity inference is provided. Historical evidence cannot establish
current surroundings. Standalone demo, full integration handoff and publishing
remain separate user-approved phases.
