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

    JPEG_QUALITY = 85  # Mira's add() uses OpenCV's default 95; 85 measured ~45% smaller, OCR reads pixels

    def add(self, image, captured_at, stream, meta, detections=(), detector="none", ocr_text="", caption="",
            source_offset=None):
        """Mira's insert, with the integration's JPEG quality; records the bytes written."""
        import cv2
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, self.JPEG_QUALITY])
        if not ok:
            raise ValueError("JPEG encoding failed")
        self.last_bytes = len(encoded)
        with self.connection.transaction():
            frame_id = self.connection.execute(
                "INSERT INTO frames (stream, captured_at, source_offset, image, width, height, blur_score, brightness,"
                " enhanced, detector, caption, ocr_text) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
                (stream, captured_at, source_offset, encoded.tobytes(), image.shape[1], image.shape[0],
                 meta["blur_score"], meta["brightness"], bool(meta["enhanced"]), detector, caption, ocr_text)
            ).fetchone()["id"]
            for detection in detections:
                self.connection.execute(
                    "INSERT INTO objects (frame_id, label, confidence, x1, y1, x2, y2) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (frame_id, detection.label.casefold(), detection.confidence, *detection.box))
        return frame_id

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
        """Bound ordinary frames, preserving evidence cited by the bounded Q&A history and the
        bounded sign events (EVENT_LIMIT per session), so signs stay retrievable for the session
        even when many ordinary frames arrive. Everything is still deleted with the session."""
        protected=self.connection.execute(
            'SELECT count(*) AS n FROM (SELECT frame_id FROM wol_questions WHERE session_id=%s AND frame_id IS NOT NULL '
            'UNION SELECT frame_id FROM wol_events WHERE session_id=%s) kept',
            (sid,sid)).fetchone()['n']
        return {row['id'] for row in self.connection.execute(
            'DELETE FROM frames WHERE id IN (SELECT id FROM frames WHERE stream=%s AND id NOT IN '
            '(SELECT frame_id FROM wol_questions WHERE session_id=%s AND frame_id IS NOT NULL) '
            'AND id NOT IN (SELECT frame_id FROM wol_events WHERE session_id=%s) '
            'ORDER BY captured_at DESC,id DESC OFFSET %s) RETURNING id',
            (sid,sid,sid,max(0,limit-protected))).fetchall()}

    def trim_events(self,sid,limit):
        """Keep the newest ``limit`` events; released frames become ordinary (prunable) memory."""
        self.connection.execute(
            'DELETE FROM wol_events WHERE session_id=%s AND id NOT IN '
            '(SELECT id FROM wol_events WHERE session_id=%s ORDER BY last_seen DESC,id DESC LIMIT %s)',
            (sid,sid,limit))
