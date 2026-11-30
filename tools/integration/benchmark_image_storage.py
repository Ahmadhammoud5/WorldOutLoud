"""PostgreSQL BYTEA vs protected local files for memory images (disposable schema + temp folder).

Same JPEG bytes for both: realistic 1280x720 frames (quality 85) and large 2048x1536 sign
crops. Measures write latency (incl. fsync for files), read latency, session deletion and
on-disk size, for a 10-minute session (new policy ~76 images), one hour (~460) and the old
policy's hour (~3,400). Nothing touches the user's real data. Results: data/audit/image-storage.json.
"""
import json
import os
from pathlib import Path
import shutil
import statistics
import tempfile
import time
from uuid import uuid4

import cv2
import numpy as np
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]


def jpeg(width, height, seed):
    rng = np.random.default_rng(seed)
    base = cv2.resize(rng.integers(0, 255, (height // 16, width // 16, 3), dtype=np.uint8), (width, height))
    noise = rng.normal(0, 6, (height, width, 3))
    return cv2.imencode(".jpg", np.clip(base + noise, 0, 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tobytes()


def stats(values):
    values = sorted(values)
    return {"median_ms": round(statistics.median(values), 2), "p95_ms": round(values[int(0.95 * (len(values) - 1))], 2),
            "max_ms": round(values[-1], 2)}


def main():
    from backend.mira.database import Database
    db = Database()
    schema = "wol_smoke_" + uuid4().hex
    db.connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    db.connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
    db.connection.execute("CREATE TABLE blobs (id bigserial PRIMARY KEY, session text, image bytea)")
    db.connection.execute("CREATE TABLE files (id bigserial PRIMARY KEY, session text, path text, bytes int)")
    folder = Path(tempfile.mkdtemp(prefix="wol-media-"))
    report = {}
    try:
        samples = {"frame_1280x720": [jpeg(1280, 720, i) for i in range(8)],
                   "sign_crop_2048x1536": [jpeg(2048, 1536, 100 + i) for i in range(4)]}
        for name, images in samples.items():
            report[name] = {"jpeg_kib": round(statistics.mean(len(x) for x in images) / 1024, 1)}
        for scenario, count in (("10_min_new_policy", 76), ("1_hour_new_policy", 460), ("1_hour_old_policy", 3400)):
            session = scenario
            row = {}
            for store in ("bytea", "files"):
                writes, reads = [], []
                for i in range(count):
                    data = samples["frame_1280x720"][i % 8] if i % 10 else samples["sign_crop_2048x1536"][i % 4]
                    started = time.perf_counter()
                    if store == "bytea":
                        with db.connection.transaction():
                            db.connection.execute("INSERT INTO blobs (session,image) VALUES (%s,%s)", (session, data))
                    else:
                        target = folder / session / f"{uuid4().hex}.jpg"
                        target.parent.mkdir(exist_ok=True)
                        with open(target, "xb") as out:
                            out.write(data); out.flush(); os.fsync(out.fileno())
                        with db.connection.transaction():
                            db.connection.execute("INSERT INTO files (session,path,bytes) VALUES (%s,%s,%s)",
                                                  (session, target.name, len(data)))
                    writes.append((time.perf_counter() - started) * 1000)
                for i in range(min(count, 60)):
                    started = time.perf_counter()
                    if store == "bytea":
                        bytes(db.connection.execute("SELECT image FROM blobs WHERE session=%s ORDER BY id OFFSET %s LIMIT 1",
                                                    (session, i)).fetchone()["image"])
                    else:
                        name = db.connection.execute("SELECT path FROM files WHERE session=%s ORDER BY id OFFSET %s LIMIT 1",
                                                     (session, i)).fetchone()["path"]
                        (folder / session / name).read_bytes()
                    reads.append((time.perf_counter() - started) * 1000)
                size = db.connection.execute(
                    "SELECT pg_total_relation_size(%s) AS b", (f"{schema}.{'blobs' if store == 'bytea' else 'files'}",)).fetchone()["b"]
                files_size = sum(p.stat().st_size for p in (folder / session).glob("*")) if store == "files" else 0
                started = time.perf_counter()
                table = 'blobs' if store == 'bytea' else 'files'
                try:
                    with db.connection.transaction():
                        db.connection.execute(f"DELETE FROM {table} WHERE session=%s", (session,))
                    delete_ms = round((time.perf_counter() - started) * 1000, 1)
                except Exception as exc:  # e.g. the app's 10 s statement timeout
                    delete_ms = f"failed after {time.perf_counter() - started:.1f} s ({type(exc).__name__})"
                    while db.connection.execute(f"DELETE FROM {table} WHERE id IN (SELECT id FROM {table} WHERE session=%s LIMIT 200)",
                                                (session,)).rowcount:
                        pass
                if store == "files":
                    shutil.rmtree(folder / session)
                row[store] = {"write": stats(writes), "read": stats(reads), "delete_session_ms": delete_ms,
                              "database_mb": round(size / 2**20, 1), "files_mb": round(files_size / 2**20, 1)}
            report[scenario] = row
            print(scenario, json.dumps(row), flush=True)
    finally:
        db.connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        db.close()
        shutil.rmtree(folder, ignore_errors=True)
    (ROOT / "data/audit/image-storage.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k.startswith(("frame", "sign"))}))


if __name__ == "__main__":
    main()
