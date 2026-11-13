import unittest
from unittest.mock import MagicMock, patch

import cv2

from backend.mira.retrieval_evaluation import (
    fixtures, isolated_database, query_cases, run_cases, score_ids,
)


class RetrievalEvaluationTests(unittest.TestCase):
    def test_precision_recall_and_order(self):
        score = score_ids([1, 3], [1, 2])
        self.assertEqual((score['tp'], score['fp'], score['fn']), (1, 1, 1))
        self.assertEqual(score['precision'], .5)
        self.assertEqual(score['recall'], .5)
        self.assertFalse(score['exact_order_match'])
        self.assertFalse(score_ids([2, 1], [1, 2])['exact_order_match'])

    def test_empty_and_duplicate_results(self):
        self.assertIsNone(score_ids([], [1])['precision'])
        self.assertEqual(score_ids([], [1])['recall'], 0)
        self.assertIsNone(score_ids([1], [])['recall'])
        self.assertEqual(score_ids([1], [])['precision'], 0)
        self.assertTrue(score_ids([], [])['exact_order_match'])
        with self.assertRaises(ValueError):
            score_ids([1, 1], [1])

    def make_fake(self, corrupt=False):
        records = fixtures()
        ids = {r['key']: i + 1 for i, r in enumerate(records)}
        db = MagicMock()
        rows = {}
        images = {}
        for r in records:
            fid = ids[r['key']]
            rows[fid] = {k: r[k] for k in ('stream', 'captured_at', 'source_offset',
                                          'detector', 'ocr_text', 'caption')}
            rows[fid].update(id=fid, width=r['image'].shape[1], height=r['image'].shape[0],
                             objects=[dict(zip(('label', 'confidence', 'x1', 'y1', 'x2', 'y2'),
                                               (d.label, d.confidence, *d.box))) for d in r['detections']])
            _, encoded = cv2.imencode('.jpg', r['image'])
            images[fid] = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        cases = {str(query): keys for _, query, keys in query_cases()}

        def search(**query):
            if str(query) in cases:
                keys = cases[str(query)]
                return [rows[ids[k]] for k in keys]
            # Metadata reads are exact timestamp+stream selections.
            return [row for row in rows.values() if row['captured_at'] == query['start']
                    and row['stream'] == query['stream']]

        db.search.side_effect = search
        db.image.side_effect = lambda fid: images[fid]  # raises KeyError for missing
        db.connection.execute.side_effect = lambda query, params: MagicMock(
            **{'fetchone.return_value': records[params[0] - 1]['meta']})
        if corrupt:
            rows[1]['ocr_text'] = 'wrong'
            images[1] = images[2]
        return db, records, ids

    def test_repetitions_timing_and_round_trips(self):
        db, records, ids = self.make_fake()
        with patch('backend.mira.retrieval_evaluation.time.perf_counter',
                   side_effect=iter(range(1000))):
            report = run_cases(db, records, ids, repetitions=2, warmup=1)
        self.assertTrue(report['all_checks_passed'])
        self.assertEqual(len(report['queries']), 14)
        for query in report['queries']:
            self.assertEqual(query['latency']['samples_ms'], [1000., 1000.])
            self.assertEqual(len(query['scores_by_repetition']), 2)
        self.assertEqual(db.image.call_count, 6 * 3 + 1)

    def test_corrupt_metadata_and_image_fail_report(self):
        db, records, ids = self.make_fake(corrupt=True)
        report = run_cases(db, records, ids, repetitions=2, warmup=1)
        self.assertFalse(report['all_checks_passed'])
        self.assertFalse(report['round_trip_checks'][0]['metadata_correct'])
        self.assertFalse(report['round_trip_checks'][0]['image_correct'])

    def test_invalid_repetition_settings(self):
        for repetitions, warmup in ((1, 1), (2, 0)):
            with self.assertRaises(ValueError):
                run_cases(None, [], {}, repetitions, warmup)

    def test_isolation_uses_rollback_and_no_database_constructor(self):
        connection = MagicMock()
        with patch('backend.mira.retrieval_evaluation.psycopg.connect') as connect:
            connect.return_value.__enter__.return_value = connection
            with patch('backend.mira.retrieval_evaluation.Database.__init__',
                       side_effect=AssertionError('must not initialize default schema')):
                with self.assertRaisesRegex(RuntimeError, 'fixture failure'):
                    with isolated_database('explicit test dsn') as (db, name):
                        self.assertIs(db.connection, connection)
                        self.assertTrue(name.startswith('mira_eval_'))
                        raise RuntimeError('fixture failure')
        connection.transaction.assert_called_once_with(force_rollback=True)
        commands = [str(call.args[0]) for call in connection.execute.call_args_list]
        self.assertTrue(any('CREATE SCHEMA' in command for command in commands))
        self.assertTrue(any('SET LOCAL search_path' in command for command in commands))
        self.assertFalse(any('TRUNCATE' in command or 'DELETE FROM' in command for command in commands))


if __name__ == '__main__':
    unittest.main()
