# PostgreSQL multimedia retrieval pilot

`backend.mira.retrieval_evaluation` evaluates existing `Database.add`, `search`
and `image` methods without modifying their interfaces, schema or ingestion code.
No models or private observations are used. Object labels and OCR strings are
handcrafted synthetic database fixtures, not measured detection/OCR results.

## Isolation

Supply an explicit PostgreSQL connection in `MIRA_EVALUATION_DSN`. Prefer a
dedicated test database/role with CREATE-schema permission. There is no implicit
production connection and this module does not load `.env`. The existing
`Database` constructor executes DDL on the default search path, so this evaluator
intentionally bypasses that constructor and attaches a new isolated connection
to the unchanged methods instead.

Each run creates a UUID-named schema inside one `force_rollback=True` transaction,
sets a local search path to that schema and `pg_catalog` (no `public`), and executes
the existing `schema.sql` there. Inserts and searches target only those new tables.
Schema, tables, fixture rows and identity sequences roll back on success/failure;
there are no DELETE, TRUNCATE, prune, database-drop or explicit schema-drop calls.
Real observation tables are never accessed. Normal PostgreSQL connection/DDL/WAL
overhead still occurs. Queries have a 10-second statement timeout and 3-second
lock timeout; connection establishment has a 5-second timeout.

## Fixture and expected searches

Six generated solid-color images have distinct sizes and timestamps in Unix
seconds. These artificial epochs are deliberate, unrelated to real capture dates.

| Key | Time | Stream | Objects | OCR | Caption |
|---|---:|---|---|---|---|
| A | 100 | alpha | chair | Room 204 | empty |
| B | 200 | alpha | chair, bottle | Exit 100% | empty |
| C | 200 | beta | bottle | Room 204 | empty |
| D | 300 | alpha | book | Library | empty |
| E | 400 | beta | none | empty | Room 204 caption only |
| F | 500 | alpha | chair | Room 205 | empty |

Fourteen queries cover inclusive timestamp boundaries, exact timestamp ties,
newest-first order with ID tie-breaking, case-insensitive object labels,
multiple-label AND semantics, OCR text, literal percent, caption matching,
stream scope, combined filters, limits, no-match and SQL-looking literal labels.
Expected key lists are explicitly defined in `query_cases`, separately from SQL.
The current text API searches OCR OR caption; it cannot request OCR-only search.
The `ocr_case` and `ocr_literal_percent` fixtures have no caption matches, allowing
OCR retrieval to be checked without a new interface.

All six records also undergo metadata, object/confidence/box, quality-metadata
and image round-trip checks. Images are compared against the same local JPEG
encode/decode reference, since the database's JPEG encoding is lossy. This tests
stored content, not only dimensions. Missing image lookup must raise KeyError.

## Run

Use the existing environment; no new packages are needed. Set a connection string
for your test PostgreSQL server without committing it or including it in reports.
The module does not create a database or change Docker configuration.

```powershell
# Replace these values with the actual TEST database credentials.
$env:MIRA_EVALUATION_DSN = 'host=127.0.0.1 port=5433 dbname=YOUR_TEST_DB user=YOUR_TEST_USER password=YOUR_TEST_PASSWORD'
.\.venv\Scripts\python.exe -m backend.mira.retrieval_evaluation `
  --repetitions 20 --warmup 3 `
  --output results/retrieval-pilot.json
```

The report includes each query, expected/returned IDs for every repetition,
raw timing samples, mean/median/p95 latency, precision/recall, ordering checks,
image retrieval timing, round-trip checks, package/server versions and schema hash.
No credentials or connection string are exported. `all_checks_passed=false`
produces a report and a nonzero exit status; operational failure produces no new
report. Use distinct output paths for separate runs to avoid stale-report confusion.

## Interpretation

Precision = relevant returned IDs / all returned IDs. Recall = relevant returned
IDs / all relevant IDs. Empty denominators are `null` (not applicable). No-match
queries pass only when the returned list is empty. Exact-order checks verify the
API's ordering as well as set correctness, for every repetition. Limited-query
expectations concern the requested top two results, not all six fixture records.

Existing `retrieval_metrics` is reused for optional first-repetition precision@k,
recall@k, reciprocal rank and NDCG. Its precision@k divides by k even if fewer
results exist; this differs intentionally from returned-result precision. For
example, returning all three relevant chairs gives precision 1 but precision@20
of 3/20. No-match ranked metrics are omitted, rather than pretending recall exists.

Timings use `time.perf_counter` around each full `search` call, including transport,
row materialization and per-frame object subqueries. Image timings include fetch
and decoding. Fixture insertion, schema setup, warm-up and correctness comparisons
are excluded. Repetitions share one connection/transaction and warm caches; with
only six records this is a functional pilot, not production-scale performance or
semantic retrieval quality. Repeat under documented hardware/server/load settings
before comparing deployments. Do not describe mock tests as PostgreSQL performance.

## Automated tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_retrieval_evaluation.py -v
```

These tests need no server and check scoring, empty results, ordering, repeat
timing boundaries, corrupted round trips, and rollback/schema isolation setup.
A real run of the command above is the integration check. PostgreSQL regression
tests now require a separate explicitly configured `MIRA_TEST_DSN` database
ending in `_test`, and use UUID schemas without truncating observation tables.
See [README.md](README.md) for safe integration-test commands.
