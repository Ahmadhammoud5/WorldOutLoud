"""Real-time pipeline benchmark: replay a Y4M scenario through the real SessionWorker.

Real components: face privacy (YuNet + pose), YOLO26n, camera motion, awareness, Mira's
selection/storage in a disposable PostgreSQL schema, background PaddleOCR, door detection
and embeddings. Frames are offered at 2 per second in real time; like the browser client,
the next frame is taken only after the previous one was answered (no backlog), so a slow
pipeline lowers the achieved frame rate. ``--sequential`` re-creates the previous execution
(models one after another) for a before/after comparison on identical input.

Run (launcher environment): python -m tools.integration.benchmark_pipeline --video FILE [--sequential]
Output: per-stage median/p95/max, achieved frames/s, warning times, CPU/RAM/VRAM.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import subprocess
import threading
import time
from uuid import uuid4

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from psycopg import sql  # noqa: E402

from backend.integration.service import IntegrationSettings, SessionWorker  # noqa: E402
from backend.integration.storage import SessionDatabase  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def y4m_frames(path, fps_out=2.0):
    """(seconds, BGR) at fps_out from a 4:2:0 Y4M file."""
    with open(path, "rb") as source:
        header = source.readline().decode().split()
        width = int(next(p[1:] for p in header if p.startswith("W")))
        height = int(next(p[1:] for p in header if p.startswith("H")))
        num, den = next(p[1:] for p in header if p.startswith("F")).split(":")
        fps = int(num) / int(den)
        size = width * height * 3 // 2
        index, step = 0, max(1, round(fps / fps_out))
        while True:
            line = source.readline()
            if not line:
                return
            data = source.read(size)
            if len(data) < size:
                return
            if index % step == 0:
                yuv = np.frombuffer(data, np.uint8).reshape(height * 3 // 2, width)
                yield index / fps, cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR_I420)
            index += 1


def stats(values):
    values = sorted(values)
    if not values:
        return None
    return {"median": round(statistics.median(values), 1), "p95": round(values[int(0.95 * (len(values) - 1))], 1),
            "max": round(values[-1], 1)}


class Usage:
    """Process CPU/RAM and GPU memory sampled every 0.5 s."""
    def __init__(self):
        import psutil
        self.process, self.cpu, self.ram, self.vram = psutil.Process(), [], [], []
        self.stop = threading.Event()
        self.process.cpu_percent(None)
        self.thread = threading.Thread(target=self.run, daemon=True); self.thread.start()

    def run(self):
        while not self.stop.wait(0.5):
            self.cpu.append(self.process.cpu_percent(None) / os.cpu_count())
            self.ram.append(self.process.memory_info().rss / 2**20)
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout.split(",")
                self.vram.append((float(out[0]), float(out[1])))
            except Exception:
                pass

    def finish(self):
        self.stop.set(); self.thread.join(2)
        return {"process_cpu_percent_of_machine": stats(self.cpu), "process_rss_mb": stats(self.ram),
                "gpu_memory_used_mb": stats([v[0] for v in self.vram]), "gpu_utilization_percent": stats([v[1] for v in self.vram])}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video", type=Path, required=True)
    parser.add_argument("--sequential", action="store_true", help="previous execution: models one after another")
    parser.add_argument("--seconds", type=float, default=60)
    parser.add_argument("--language", default="en")
    args = parser.parse_args()
    from backend.mira.database import Database
    admin = Database()
    schema = "wol_smoke_" + uuid4().hex
    admin.connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))

    class IsolatedDatabase(SessionDatabase):
        def __init__(self):
            super().__init__()
            self.connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            self.connection.execute((ROOT / "backend/mira/schema.sql").read_text())
            self.connection.execute((ROOT / "backend/integration/schema.sql").read_text())

    worker = SessionWorker(IntegrationSettings("k" * 32), database_factory=IsolatedDatabase)
    try:
        if args.sequential:
            worker.fast_pool.shutdown(); worker.fast_pool = None
        session = worker.create(args.language)
        sid, token = session["id"], session["token"]
        frames = list(y4m_frames(args.video))
        stages, totals, gaps, alerts, sequence = {}, [], [], [], 0
        usage = Usage()
        started = time.perf_counter(); previous = None
        while time.perf_counter() - started < args.seconds:
            elapsed = time.perf_counter() - started
            # The freshest frame of the (looping) video at this moment, like a live camera.
            position = elapsed % (frames[-1][0] + 0.5)
            _, frame = min(frames, key=lambda item: abs(item[0] - position))
            data = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()
            sequence += 1
            begin = time.perf_counter()
            result = worker.ingest(sid, token, data, sequence, time.time(), "unknown")
            total = (time.perf_counter() - begin) * 1000
            totals.append(total)
            for name, value in (result.get("timings_ms") or {}).items():
                stages.setdefault(name, []).append(value)
            for alert in result["awareness"].get("alerts", []):
                alerts.append({"t": round(time.perf_counter() - started, 2), "video_t": round(position, 2), "text": alert["text"]})
            if previous is not None:
                gaps.append((begin - previous) * 1000)
            previous = begin
            time.sleep(max(0.0, 0.5 - (time.perf_counter() - begin)))  # client pacing from sample start
        duration = time.perf_counter() - started
        report = {"video": args.video.name, "mode": "sequential (before)" if args.sequential else "parallel (after)",
                  "frames": len(totals), "achieved_fps": round(len(totals) / duration, 2),
                  "ingest_total_ms": stats(totals), "frame_interval_ms": stats(gaps),
                  "stages_ms": {name: stats(values) for name, values in stages.items()},
                  "ocr_jobs_pending_at_end": len(worker.ocr_pending), "alerts": alerts, **usage.finish()}
        worker.delete(sid)
    finally:
        worker.close()
        admin.connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
        admin.close()
    print(json.dumps(report, indent=1, ensure_ascii=False))
    out = ROOT / f"data/audit/pipeline-{args.video.stem}-{'sequential' if args.sequential else 'parallel'}.json"
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
