import os
import sys
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
import psycopg
from psycopg.pq import TransactionStatus

from backend.mira.database import Database
from backend.mira.detectors import Detection
from backend.mira.semantic import SemanticSearch
from backend.mira.testing import test_databases, test_dsn


class SetupSafetyTests(unittest.TestCase):
    def test_constructor_uses_autocommit_and_timeouts(self):
        connection = MagicMock()
        with patch('backend.mira.database.psycopg.connect', return_value=connection) as connect:
            db = Database()
        self.assertTrue(connect.call_args.kwargs['autocommit'])
        self.assertEqual(connect.call_args.kwargs['connect_timeout'], 5)
        self.assertIn('statement_timeout', connect.call_args.kwargs['options'])
        db.close()

    def test_missing_or_default_test_target_rejected_before_connect(self):
        for dsn in ('', 'dbname=worldoutloud', 'dbname=postgres', 'host=localhost'):
            with patch.dict(os.environ, {'MIRA_TEST_DSN': dsn}):
                with self.assertRaises(ValueError):
                    test_dsn()
        with patch.dict(os.environ, {'MIRA_TEST_DSN': 'dbname=observations_test',
                                     'POSTGRES_DB': 'observations_test'}):
            with self.assertRaises(ValueError):
                test_dsn()

    def test_semantic_disabled_without_models_or_database(self):
        with self.assertRaisesRegex(NotImplementedError, 'disabled'):
            SemanticSearch(None)

    def test_isolated_storage_requires_explicit_test_target_before_connecting(self):
        with patch.dict(os.environ, {'MIRA_TEST_DSN': ''}):
            with patch('backend.mira.testing.psycopg.connect') as connect:
                with self.assertRaisesRegex(ValueError, 'MIRA_TEST_DSN'):
                    with test_databases():
                        self.fail('Unconfigured test storage must not open')
                connect.assert_not_called()

    def test_cli_uses_postgres_database_name(self):
        from backend.mira.__main__ import main
        with patch.object(sys, 'argv', ['mira', '--db', 'chosen_test', 'search']):
            with patch('backend.mira.__main__.Database') as database:
                database.return_value.search.return_value = []
                with patch('builtins.print'):
                    main()
                database.assert_called_once_with(dbname='chosen_test')
                database.return_value.close.assert_called_once()

    def test_cli_rejects_semantic_and_sqlite_before_connecting(self):
        from backend.mira.__main__ import main
        for args in (['semantic-index'], ['semantic-search', '--text', 'chair'],
                     ['--db', 'data/mira.sqlite', 'search']):
            with patch.object(sys, 'argv', ['mira', *args]):
                with patch('backend.mira.__main__.Database') as database:
                    with patch('sys.stderr'):
                        with self.assertRaises(SystemExit) as error:
                            main()
                    self.assertEqual(error.exception.code, 2)
                    database.assert_not_called()


@unittest.skipUnless(os.environ.get('MIRA_TEST_DSN'), 'Dedicated MIRA_TEST_DSN is required')
class PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.storage = test_databases()
        self.factory = self.storage.__enter__()
        self.addCleanup(self.storage.__exit__, None, None, None)
        self.db = self.factory()
        self.image = np.full((32, 48, 3), 100, dtype=np.uint8)
        self.meta = {'blur_score': 100., 'brightness': 100., 'enhanced': False}

    def add(self, caption='initial'):
        return self.db.add(self.image, 100., 'synthetic', self.meta, caption=caption)

    def test_read_then_add_survives_close_and_second_connection(self):
        self.assertEqual(self.db.search(), [])
        self.assertEqual(self.db.connection.info.transaction_status, TransactionStatus.IDLE)
        fid = self.add()
        self.db.image(fid)
        self.assertEqual(self.db.connection.info.transaction_status, TransactionStatus.IDLE)
        second = self.factory()
        self.assertEqual(second.search(text='initial')[0]['id'], fid)
        self.db.close()
        self.assertEqual(second.search(text='initial')[0]['id'], fid)

    def test_caption_and_ocr_update_persist_after_reads_and_close(self):
        fid = self.add()
        self.db.search()
        self.db.image(fid)
        self.db.enrich(fid, ocr_text='Room 204', caption='Updated caption')
        second = self.factory()
        self.assertEqual(second.search(text='updated caption')[0]['id'], fid)
        self.db.close()
        row = second.search(text='room 204')[0]
        self.assertEqual(row['caption'], 'Updated caption')
        self.assertEqual(second.search(text='initial'), [])

    def test_failed_write_rolls_back_atomically_and_recovers(self):
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.db.add(self.image, 100., 'synthetic', self.meta,
                        [Detection('chair', 1.5, [1, 1, 10, 10])])
        self.assertEqual(self.factory().search(), [])
        self.add()
        self.assertEqual(len(self.factory().search()), 1)

    def test_explicit_caller_transaction_still_owns_rollback(self):
        second = self.factory()
        with self.db.connection.transaction(force_rollback=True):
            self.add('not committed')
            self.assertEqual(second.search(), [])
        self.assertEqual(self.db.search(), [])


if __name__ == '__main__':
    unittest.main()
