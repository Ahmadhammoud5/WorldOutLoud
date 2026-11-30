"""Synthetic PostgreSQL pipeline demo; all fixture data rolls back."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np
from backend.mira.detectors import Detection
from backend.mira.pipeline import Pipeline
from backend.mira.evaluation import evaluate_retrieval
from backend.mira.retrieval_evaluation import isolated_database


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dsn-env', default='MIRA_EVALUATION_DSN',
                        help='Explicit PostgreSQL DSN environment variable; SQLite paths are unsupported')
    parser.add_argument('--output', default='data/mira/SYNTHETIC_DEMO_RESULTS.json')
    args = parser.parse_args()
    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        parser.error(f'Set {args.dsn_env} to your PostgreSQL test connection; no implicit observation database is used')

    class FixtureDetector:
        name = 'synthetic-fixture-not-model-output'

        def predict(self, image):
            return [Detection('chair', 1., [1., 1., 50., 50.])]

    with isolated_database(dsn) as (db, schema):
        rng = np.random.default_rng(17)
        pipeline = Pipeline(db, detector=FixtureDetector())
        first = pipeline.ingest(rng.integers(0, 256, (240, 320, 3), dtype=np.uint8), 10, 'demo')['id']
        second = pipeline.ingest(rng.integers(0, 256, (240, 320, 3), dtype=np.uint8), 20, 'demo')['id']
        db.enrich(second, ocr_text='Meeting Room 204', caption='Synthetic sign fixture')
        cases = [
            {'name': 'chair', 'query': {'objects': ['chair']}, 'relevant_ids': [second, first]},
            {'name': 'sign', 'query': {'text': 'Room 204'}, 'relevant_ids': [second]},
        ]
        report = evaluate_retrieval(db, cases, k=2)
        report['notes'] = 'Synthetic fixture labels/OCR, not real model accuracy. Isolated PostgreSQL schema rolled back after demo.'
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
