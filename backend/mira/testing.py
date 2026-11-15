"""Opt-in test storage: committed fixtures only in a dedicated *_test database.

Never imports credentials from .env as a connection source. Only the UUID schema
created by this context may be dropped; observation schemas are never searched.
"""

from contextlib import contextmanager
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from .database import Database


def test_dsn():
    dsn = os.environ.get('MIRA_TEST_DSN')
    if not dsn:
        raise ValueError('Set MIRA_TEST_DSN to an explicit dedicated *_test database')
    params = conninfo_to_dict(dsn)
    name = params.get('dbname', '')
    configured = os.environ.get('POSTGRES_DB', 'worldoutloud')
    env = Path(__file__).resolve().parents[2] / '.env'
    local_name = None
    if env.exists():
        for line in env.read_text(encoding='utf-8').splitlines():
            if line.strip() and not line.lstrip().startswith('#') and '=' in line:
                key, value = line.split('=', 1)
                if key.strip() == 'POSTGRES_DB':
                    local_name = value.strip()
    if not name.endswith('_test') or name in {configured, local_name}:
        raise ValueError('MIRA_TEST_DSN must explicitly name a separate *_test database, not POSTGRES_DB')
    return dsn


@contextmanager
def test_databases():
    """Yield a factory for independent Database connections into one new schema."""
    dsn = test_dsn()  # Fail before any connection or DDL if not explicitly isolated.
    real_connect = psycopg.connect
    name = 'mira_test_' + uuid4().hex
    opened = []
    with real_connect(dsn, autocommit=True, connect_timeout=5) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(name)))
        try:
            def factory():
                def connect(**kwargs):
                    # Exercise production constructor/autocommit/schema setup, but
                    # substitute an explicitly approved test target/search path.
                    return real_connect(
                        dsn, autocommit=kwargs['autocommit'], row_factory=kwargs['row_factory'],
                        connect_timeout=kwargs['connect_timeout'],
                        options=f'-c search_path={name},pg_catalog -c statement_timeout=10000 -c lock_timeout=3000')
                with patch('backend.mira.database.psycopg.connect', side_effect=connect):
                    db = Database()
                opened.append(db)
                return db
            yield factory
        finally:
            for db in opened:
                db.close()
            # name is internally generated, quoted, and never caller supplied.
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(name)))
