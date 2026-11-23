"""Per-segment frame-pipeline report for a moving-camera replay (make_motion_video.py + live_session_replay.mjs).

For each kind of camera movement (still, slow pan, fast pan, walking, roll, approach) it reports what happened to
the samples: uploaded, analysed (200), lost (429 busy / 503 failed / network), quality verdicts (blur, motion blur,
dark, plain), memory decisions, round trip and server time per stage, and the supervisor preview (frames shown
per second, frames HELD back). Prerecorded-video evidence only, not an iPhone measurement.

Usage: python -m tools.integration.score_motion_replay data/audit/live-replay-<label>.json [more.json ...]
"""
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def segment_of(meta, frame):
    t = (frame % meta["frames"]) / meta["fps"]
    for seg in meta["segments"]:
        if seg["start"] <= t < seg["end"]:
            return seg["kind"]
    return "?"


def pct(values, q):
    if not values:
        return None
    values = sorted(values)
    return round(values[min(len(values) - 1, int(q * len(values)))])


def report(path):
    run = json.loads(Path(path).read_text(encoding="utf-8"))
    meta = json.loads((ROOT / f"data/audit/video/{run['video']['name']}.json").read_text(encoding="utf-8"))
    rows = defaultdict(lambda: {"uploads": 0, "ok": 0, "status": Counter(), "issue": Counter(), "reason": Counter(),
                                "rtt": [], "server": [], "stages": defaultdict(list), "limited": 0})
    last = []   # (time, segment) of each upload, to place preview samples
    for u in run.get("uploads", []):
        seg = segment_of(meta, u["source"]["frame"]) if u.get("source") else "?"
        last.append((u["t"], seg))
        row = rows[seg]
        row["uploads"] += 1
        row["status"][u.get("status", u.get("error", "pending"))] += 1
        if u.get("status") == 200:
            row["ok"] += 1
            row["issue"][u.get("issue") or "usable"] += 1
            row["reason"][str(u.get("reason"))] += 1
            if u.get("done"):
                row["rtt"].append(u["done"] - u["t"])
            if u.get("server_ms") is not None:
                row["server"].append(u["server_ms"])
            for stage, ms in (u.get("timings") or {}).items():
                row["stages"][stage].append(ms)
            row["limited"] += bool(u.get("limited"))
    preview = defaultdict(lambda: {"fps": [], "held": [], "mosaic": []})
    for p in run.get("preview", []):
        seg = next((s for t, s in reversed(last) if t <= p["t"]), None)
        if seg and p.get("fps") is not None:
            preview[seg]["fps"].append(p["fps"]); preview[seg]["held"].append(p["held"] or 0); preview[seg]["mosaic"].append(p.get("mosaic") or 0)
    span = (run["uploads"][-1]["t"] - run["uploads"][0]["t"]) / 1000 if run.get("uploads") else 0
    print(f"\n== {Path(path).name}: {len(run.get('uploads', []))} uploads in {span:.0f} s "
          f"({len(run.get('uploads', [])) / max(span, 1):.2f}/s), browser main thread {run.get('browser', {}).get('main_thread_busy_pct')}%")
    for seg in ["still", "pan_slow", "pan_fast", "walking", "roll", "approach", "?"]:
        if seg not in rows:
            continue
        r = rows[seg]
        lost = r["uploads"] - r["ok"]
        stages = {k: statistics.median(v) for k, v in r["stages"].items() if k != "total"}
        top = ", ".join(f"{k} {v:.0f}" for k, v in sorted(stages.items(), key=lambda kv: -kv[1])[:4])
        pv = preview.get(seg)
        print(f"{seg:9} uploads {r['uploads']:3} lost {lost:2} {dict(r['status'])} | quality {dict(r['issue'])} | "
              f"rtt p50 {pct(r['rtt'], .5)} p90 {pct(r['rtt'], .9)} ms | server p50 {pct(r['server'], .5)} ms ({top}) | "
              f"preview {round(statistics.mean(pv['fps']), 1) if pv else '-'} fps, held {round(statistics.mean(pv['held']), 1) if pv else '-'}/s, mosaic {round(statistics.mean(pv['mosaic']), 1) if pv else '-'}/s"
              f" | limited {r['limited']} | memory {dict(r['reason'].most_common(3))}")
    if run.get("outage") and run.get("started_perf_ms") is not None:
        cut = run["started_perf_ms"] + run["outage"]["at_s"] * 1000
        back = cut + run["outage"]["for_s"] * 1000
        failed = [u for u in run["uploads"] if cut <= u["t"] <= back + 6000 and u.get("status") != 200]
        first_ok = next((u for u in run["uploads"] if u["t"] >= back and u.get("status") == 200), None)
        print(f"network outage {run['outage']['for_s']} s: {len(failed)} uploads failed/timed out; first analysed frame "
              f"{(first_ok['done'] - back) / 1000:.1f} s after the network returned" if first_ok else "never recovered")
    res = run.get("resources", {})
    backend = [p["cpu"] for p in res.get("process", []) if p["name"].startswith("python")]
    print(f"laptop: backend CPU p50 {pct(backend, .5)}% p90 {pct(backend, .9)}% | free RAM min {min(res.get('free_ram_mb') or [0])} MB"
          f" | GPU util p50 {pct([g['util'] for g in res.get('gpu', [])], .5)}%")


if __name__ == "__main__":
    for name in sys.argv[1:]:
        report(name)
