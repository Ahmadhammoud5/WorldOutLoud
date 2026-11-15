
import os
from pathlib import Path

import cv2
import numpy as np
import psycopg
from psycopg.rows import dict_row


class Database:
    def __init__(self, path=None, dbname=None):
        # "path" is retained for interface compatibility.
        # PostgreSQL uses connection settings instead of a SQLite file.
        if path is not None:
            raise ValueError(
                "PostgreSQL uses connection settings, not a SQLite path"
            )

        settings = {}

        env_file = Path(__file__).resolve().parents[2] / ".env"

        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    settings[key.strip()] = value.strip()

        def setting(name, default=None):
            return os.environ.get(name, settings.get(name, default))

        self.connection = psycopg.connect(
            host=setting("POSTGRES_HOST", "127.0.0.1"),
            port=int(setting("POSTGRES_PORT", "5433")),
            dbname=dbname or setting("POSTGRES_DB", "worldoutloud"),
            user=setting("POSTGRES_USER", "worldoutloud"),
            password=setting("POSTGRES_PASSWORD"),
            row_factory=dict_row,
            # Reads must not own transactions that later writes accidentally join.
            # Explicit caller transactions still control their final commit.
            autocommit=True,
            connect_timeout=5,
            options="-c statement_timeout=10000 -c lock_timeout=3000",
        )

        schema = Path(__file__).with_name("schema.sql").read_text(
            encoding="utf-8"
        )

        try:
            with self.connection.transaction():
                self.connection.execute(schema)
        except Exception:
            self.connection.close()
            raise

    def close(self):
        self.connection.close()

    def add(
        self,
        image,
        captured_at,
        stream,
        meta,
        detections=(),
        detector="none",
        ocr_text="",
        caption="",
        source_offset=None,
    ):
        ok, encoded = cv2.imencode(".jpg", image)

        if not ok:
            raise ValueError("JPEG encoding failed")

        with self.connection.transaction():
            cursor = self.connection.execute(
                """
                INSERT INTO frames (
                    stream, captured_at, source_offset,
                    image, width, height,
                    blur_score, brightness, enhanced,
                    detector, caption, ocr_text
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                (
                    stream,
                    captured_at,
                    source_offset,
                    encoded.tobytes(),
                    image.shape[1],
                    image.shape[0],
                    meta["blur_score"],
                    meta["brightness"],
                    bool(meta["enhanced"]),
                    detector,
                    caption,
                    ocr_text,
                ),
            )

            frame_id = cursor.fetchone()["id"]

            for detection in detections:
                self.connection.execute(
                    """
                    INSERT INTO objects (
                        frame_id, label, confidence,
                        x1, y1, x2, y2
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        frame_id,
                        detection.label.casefold(),
                        detection.confidence,
                        *detection.box,
                    ),
                )

        return frame_id

    def search(
        self,
        start=None,
        end=None,
        objects=(),
        text="",
        stream=None,
        limit=20,
    ):
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be 1..1000")

        clauses = []
        params = []

        if start is not None:
            clauses.append("f.captured_at >= %s")
            params.append(start)

        if end is not None:
            clauses.append("f.captured_at <= %s")
            params.append(end)

        if stream is not None:
            clauses.append("f.stream = %s")
            params.append(stream)

        for label in objects:
            clauses.append(
                """
                EXISTS (
                    SELECT 1 FROM objects o
                    WHERE o.frame_id = f.id
                    AND o.label = %s
                )
                """
            )
            params.append(label.casefold())

        if text:
            clauses.append(
                """
                (
                    POSITION(%s IN LOWER(f.ocr_text)) > 0
                    OR POSITION(%s IN LOWER(f.caption)) > 0
                )
                """
            )
            params.extend([text.lower(), text.lower()])

        where = " WHERE " + " AND ".join(clauses) if clauses else ""

        query = (
            """
            SELECT
                f.id, f.stream, f.captured_at,
                f.source_offset, f.width, f.height,
                f.detector, f.ocr_text, f.caption
            FROM frames f
            """
            + where
            + """
            ORDER BY f.captured_at DESC, f.id DESC
            LIMIT %s
            """
        )

        rows = self.connection.execute(
            query, [*params, limit]
        ).fetchall()

        results = []

        for row in rows:
            item = dict(row)

            item["objects"] = self.connection.execute(
                """
                SELECT
                    label, confidence, x1, y1, x2, y2
                FROM objects
                WHERE frame_id = %s
                """,
                (row["id"],),
            ).fetchall()

            results.append(item)

        return results

    def image(self, frame_id):
        row = self.connection.execute(
            "SELECT image FROM frames WHERE id = %s",
            (frame_id,),
        ).fetchone()

        if row is None:
            raise KeyError(frame_id)

        encoded = np.frombuffer(bytes(row["image"]), np.uint8)
        return cv2.imdecode(encoded, cv2.IMREAD_COLOR)

    def enrich(self, frame_id, ocr_text=None, caption=None):
        with self.connection.transaction():
            for column, value in (
                ("ocr_text", ocr_text),
                ("caption", caption),
            ):
                if value is not None:
                    cursor = self.connection.execute(
                        f"UPDATE frames SET {column} = %s WHERE id = %s",
                        (value, frame_id),
                    )

                    if cursor.rowcount != 1:
                        raise KeyError(frame_id)

    def prune(self, before):
        with self.connection.transaction():
            cursor = self.connection.execute(
                "DELETE FROM frames WHERE captured_at < %s",
                (before,),
            )
            return cursor.rowcount
