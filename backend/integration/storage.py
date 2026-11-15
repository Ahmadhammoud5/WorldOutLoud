"""Session-scoped extensions to Mira's storage; no alternate retrieval engine."""

import json
from pathlib import Path

from backend.images import MAX_IMAGE_BYTES
from backend.mira.database import Database


class SessionDatabase(Database):
    def __init__(self):
        super().__init__()
        try:
            self.connection.execute(Path(__file__).with_name("schema.sql").read_text())
        except BaseException:
            self.close()
            raise

    def encoded(self, stream, frame_id):
        # Bound BYTEA in PostgreSQL before materializing it in Python.
        row = self.connection.execute(
            "SELECT CASE WHEN octet_length(image) <= %s THEN image END AS image "
            "FROM frames WHERE stream = %s AND id = %s",
            (MAX_IMAGE_BYTES, stream, frame_id),
        ).fetchone()
        if row is None:
            return None
        if row["image"] is None:
            raise ValueError("Stored image exceeds evidence limit")
        return bytes(row["image"])

    def delete_session(self, session_id):
        with self.connection.transaction():
            self.connection.execute("DELETE FROM frames WHERE stream = %s", (session_id,))
            self.connection.execute("DELETE FROM wol_sessions WHERE id = %s", (session_id,))

    def evidence(self, frame_id):
        row = self.connection.execute(
            "SELECT payload FROM wol_ocr WHERE frame_id = %s", (frame_id,)
        ).fetchone()
        return row["payload"] if row else None

    def save_evidence(self, frame_id, evidence):
        self.connection.execute("INSERT INTO wol_ocr VALUES (%s, %s::jsonb)",
                                (frame_id, json.dumps(evidence, ensure_ascii=False, allow_nan=False)))

    def prune_memory(self,sid,limit=100):
        """Bound total frames, preserving evidence cited by the bounded Q&A history."""
        protected=self.connection.execute(
            'SELECT count(DISTINCT frame_id) AS n FROM wol_questions WHERE session_id=%s AND frame_id IS NOT NULL',
            (sid,)).fetchone()['n']
        return {row['id'] for row in self.connection.execute(
            'DELETE FROM frames WHERE id IN (SELECT id FROM frames WHERE stream=%s AND id NOT IN '
            '(SELECT frame_id FROM wol_questions WHERE session_id=%s AND frame_id IS NOT NULL) '
            'ORDER BY captured_at DESC,id DESC OFFSET %s) RETURNING id',
            (sid,sid,max(0,limit-protected))).fetchall()}
