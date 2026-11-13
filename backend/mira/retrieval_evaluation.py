"""Deterministic synthetic PostgreSQL retrieval evaluation, in rollback-only storage."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import statistics
import time
from uuid import uuid4

import cv2
import numpy as np
import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from .database import Database
from .detectors import Detection
from .evaluation import retrieval_metrics


def fixtures():
    """Synthetic records, deliberately unrelated to real detector/OCR accuracy."""
    definitions = [
        (100., 'alpha', ['chair'], 'Room 204', ''),
        (200., 'alpha', ['chair', 'bottle'], 'Exit 100%', ''),
        (200., 'beta', ['bottle'], 'Room 204', ''),
        (300., 'alpha', ['book'], 'Library', ''),
        (400., 'beta', [], '', 'Room 204 caption only'),
        (500., 'alpha', ['chair'], 'Room 205', ''),
    ]
    records = []
    for i, (stamp, stream, labels, ocr, caption) in enumerate(definitions):
        image = np.full((48 + i * 2, 64 + i * 2, 3), 30 + i * 30, dtype=np.uint8)
        records.append({'key': chr(65 + i), 'image': image, 'captured_at': stamp,
                        'stream': stream, 'ocr_text': ocr, 'caption': caption,
                        'source_offset': float(i), 'detector': 'synthetic-fixture',
                        'meta': {'blur_score': 100. + i, 'brightness': 30. + i * 30,
                                 'enhanced': bool(i % 2)},
                        'detections': [Detection(name, .9, [2, 3, 20, 25]) for name in labels]})
    return records


def query_cases():
    # Literal expected keys, independent of the search implementation.
    return [
        ('all_order', {}, ['F', 'E', 'D', 'C', 'B', 'A']),
        ('inclusive_time', {'start': 200., 'end': 300.}, ['D', 'C', 'B']),
        ('exact_time_tie', {'start': 200., 'end': 200.}, ['C', 'B']),
        ('object_case', {'objects': ['CHAIR']}, ['F', 'B', 'A']),
        ('all_objects_and', {'objects': ['chair', 'bottle']}, ['B']),
        ('ocr_case', {'text': 'EXIT'}, ['B']),
        ('ocr_literal_percent', {'text': '%'}, ['B']),
        ('ocr_or_caption', {'text': 'room 204'}, ['E', 'C', 'A']),
        ('caption_only', {'text': 'caption only'}, ['E']),
        ('stream', {'stream': 'beta'}, ['E', 'C']),
        ('combined', {'start': 90., 'end': 210., 'objects': ['chair'],
                       'text': 'room 204', 'stream': 'alpha'}, ['A']),
        ('limited', {'limit': 2}, ['F', 'E']),
        ('no_match', {'text': 'not-present'}, []),
        ('literal_sql_text', {'objects': ["chair' OR 1=1 --"]}, []),
    ]


def score_ids(actual, relevant):
    if len(actual) != len(set(actual)):
        raise ValueError('Duplicate retrieval IDs')
    expected, returned = set(relevant), set(actual)
    tp = len(expected & returned)
    return {'tp': tp, 'fp': len(returned - expected), 'fn': len(expected - returned),
            'precision': tp / len(returned) if returned else None,
            'recall': tp / len(expected) if expected else None,
            'exact_order_match': actual == relevant}


def latency_summary(values):
    return {'samples_ms': values, 'mean_ms': statistics.mean(values),
            'median_ms': statistics.median(values), 'min_ms': min(values),
            'p95_ms': float(np.percentile(values, 95))}


@contextmanager
def isolated_database(dsn):
    """Never call Database.__init__: its DDL would target the default search path.

    Bind unchanged Database methods to our explicitly scoped connection instead.
    All schema, fixture and sequence creation rolls back on success or failure.
    """
    with psycopg.connect(dsn, autocommit=True, row_factory=dict_row,
                         connect_timeout=5, application_name='mira-retrieval-evaluation') as connection:
        with connection.transaction(force_rollback=True):
            connection.execute("SET LOCAL statement_timeout = '10s'")
            connection.execute("SET LOCAL lock_timeout = '3s'")
            schema_name = 'mira_eval_' + uuid4().hex
            connection.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema_name)))
            connection.execute(sql.SQL('SET LOCAL search_path TO {}, pg_catalog').format(
                sql.Identifier(schema_name)))
            schema = Path(__file__).with_name('schema.sql').read_text(encoding='utf-8')
            connection.execute(schema)
            db = Database.__new__(Database)
            db.connection = connection
            yield db, schema_name


def run_cases(db, records, ids, repetitions=20, warmup=3):
    if repetitions < 2 or warmup < 1:
        raise ValueError('Require at least two repetitions and one warm-up')
    queries = []
    for name, query, keys in query_cases():
        expected = [ids[key] for key in keys]
        for _ in range(warmup):
            db.search(**query)
        measurements, scores, returned = [], [], []
        for _ in range(repetitions):
            started = time.perf_counter()
            rows = db.search(**query)
            measurements.append((time.perf_counter() - started) * 1000)
            actual = [row['id'] for row in rows]
            returned.append(actual)
            scores.append(score_ids(actual, expected))
        k = query.get('limit', 20)
        ranked = retrieval_metrics(returned[0], expected, k) if expected else None
        queries.append({'name': name, 'query': query, 'expected_keys': keys,
                        'expected_ids': expected, 'returned_ids_by_repetition': returned,
                        'scores_by_repetition': scores, 'ranked_first_repetition': ranked,
                        'all_repetitions_passed': all(s['exact_order_match'] for s in scores),
                        'latency': latency_summary(measurements)})
    checks = []
    for record in records:
        fid = ids[record['key']]
        rows = db.search(start=record['captured_at'], end=record['captured_at'],
                         stream=record['stream'])
        row = next((r for r in rows if r['id'] == fid), None)
        expected = {key: record[key] for key in ('stream', 'captured_at', 'source_offset',
                                                'detector', 'ocr_text', 'caption')}
        expected.update(width=record['image'].shape[1], height=record['image'].shape[0])
        metadata_ok = row is not None and all(row[k] == v for k, v in expected.items())
        expected_objects = sorted((d.label.casefold(), d.confidence, *d.box) for d in record['detections'])
        actual_objects = sorted((o['label'], o['confidence'], o['x1'], o['y1'], o['x2'], o['y2'])
                                for o in row['objects']) if row else []
        # JPEG is lossy: compare to exactly the same local encode/decode, not source pixels.
        ok, encoded = cv2.imencode('.jpg', record['image'])
        if not ok:
            raise ValueError('Fixture encoding failed')
        expected_image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        times, image_ok = [], True
        for _ in range(warmup):
            db.image(fid)
        for _ in range(repetitions):
            started = time.perf_counter()
            image = db.image(fid)
            times.append((time.perf_counter() - started) * 1000)
            image_ok = image_ok and np.array_equal(image, expected_image)
        # Selection fields not returned by search are checked directly, in isolated storage.
        stored = db.connection.execute('SELECT blur_score, brightness, enhanced FROM frames WHERE id=%s',
                                       (fid,)).fetchone()
        quality_ok = all(stored[k] == v for k, v in record['meta'].items())
        checks.append({'key': record['key'], 'id': fid, 'metadata_correct': metadata_ok,
                       'objects_correct': actual_objects == expected_objects,
                       'quality_metadata_correct': quality_ok, 'image_correct': bool(image_ok),
                       'image_fetch_decode_latency': latency_summary(times)})
    try:
        db.image(max(ids.values()) + 1)
    except KeyError:
        missing_image_ok = True
    else:
        missing_image_ok = False
    return {'queries': queries, 'round_trip_checks': checks,
            'missing_image_raises_key_error': missing_image_ok,
            'all_checks_passed': all(q['all_repetitions_passed'] for q in queries)
            and all(all(r[k] for k in ('metadata_correct', 'objects_correct',
                                       'quality_metadata_correct', 'image_correct')) for r in checks)
            and missing_image_ok}


def evaluate(dsn, repetitions=20, warmup=3):
    if repetitions < 2 or warmup < 1:
        raise ValueError('Require at least two repetitions and one warm-up')
    records = fixtures()
    with isolated_database(dsn) as (db, schema_name):
        ids = {}
        for record in records:
            ids[record['key']] = db.add(**{k: v for k, v in record.items() if k != 'key'})
        results = run_cases(db, records, ids, repetitions, warmup)
        postgres_version = db.connection.info.server_version
    schema_bytes = Path(__file__).with_name('schema.sql').read_bytes()
    return {'schema_version': 1, 'run_utc': datetime.now(timezone.utc).isoformat(),
            'dataset': 'six synthetic frames v1; handcrafted object/OCR fields, no model inference',
            'fixture_ids': ids, 'repetitions': repetitions, 'warmup_calls_per_operation': warmup,
            'isolation': {'schema': schema_name, 'transaction_rolled_back': True,
                          'public_schema_in_search_path': False},
            'schema_sha256': hashlib.sha256(schema_bytes).hexdigest(),
            'platform': platform.platform(), 'python': platform.python_version(),
            'postgres_server_version': postgres_version,
            'versions': {p: version(p) for p in ('psycopg', 'numpy', 'opencv-python')},
            'timing_notes': 'perf_counter around full search call including object subqueries/transport; '
                            'image timing includes fetch/decode. Excludes setup/inserts/warm-up/scoring. '
                            'One connection, one transaction; warm-cache tiny-fixture timings, not production throughput.',
            **results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dsn-env', default='MIRA_EVALUATION_DSN',
                        help='Environment variable containing explicit PostgreSQL connection string')
    parser.add_argument('--repetitions', type=int, default=20)
    parser.add_argument('--warmup', type=int, default=3)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        parser.error(f'Set {args.dsn_env}; no implicit production connection is used')
    try:
        report = evaluate(dsn, args.repetitions, args.warmup)
    except (psycopg.Error, ValueError):
        parser.exit(1, 'Evaluation failed; no report written. Check connection, CREATE privileges and settings.\n')
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(f"all_checks_passed={report['all_checks_passed']}; report={output}")
    if not report['all_checks_passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
