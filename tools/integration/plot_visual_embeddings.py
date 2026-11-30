"""Charts for docs/evaluation/VISUAL_EMBEDDINGS.md from the measured result files (SVG, committed; PNG/JPG are git-ignored).

Inputs (ignored, produced by the evaluation/benchmark tools): data/audit/visual-retrieval-results.json and
data/audit/latency/<label>.json + resource samples given with --resources DIR. Only measured values are drawn.
Run with the detection runtime on the path (matplotlib): python -m tools.integration.plot_visual_embeddings ...
"""
import argparse
import json
from pathlib import Path
import statistics

import matplotlib
matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs/images"
INK, MUTED, GRID = "#1f2933", "#6b7280", "#e5e7eb"
COLOURS = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#dc2626"]
plt.rcParams.update({"font.size": 10, "axes.edgecolor": MUTED, "axes.labelcolor": INK, "xtick.color": INK,
                     "ytick.color": INK, "axes.spines.top": False, "axes.spines.right": False, "svg.fonttype": "none"})


def save(fig, name):
    OUT.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(OUT / name, format="svg")
    plt.close(fig)
    print("wrote", OUT / name)


def bars(ax, groups, series, values, ylabel, fmt="{:.2f}", ylim=None):
    width = 0.8 / len(series)
    for s, name in enumerate(series):
        xs = [g + (s - (len(series) - 1) / 2) * width for g in range(len(groups))]
        ax.bar(xs, values[s], width * 0.92, label=name, color=COLOURS[s % len(COLOURS)])
        for x, v in zip(xs, values[s]):
            if v is not None:
                ax.text(x, v, fmt.format(v), ha="center", va="bottom", fontsize=8, color=INK)
    ax.set_xticks(range(len(groups)), groups)
    ax.set_ylabel(ylabel)
    ax.yaxis.grid(True, color=GRID)
    ax.set_axisbelow(True)
    if ylim:
        ax.set_ylim(*ylim)
    ax.legend(frameon=False, fontsize=8)


def retrieval(results):
    summary = results["summary"]
    methods = [("object", "Object search (YOLO labels)"), ("text_e5", "Text semantic (E5)"),
               ("image:clip_int8_views:multilingual", "Image embeddings (CLIP)"),
               ("hybrid:clip_int8_views:multilingual", "Hybrid (production)")]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, metric, title in ((axes[0], "top1", "Top-1"), (axes[1], "hit@5", "Recall@5")):
        values = [[summary[f"{m}|{lang}|test|question"].get(metric, 0) for lang in ("en", "fr", "ar")] for m, _ in methods]
        bars(ax, ["English", "French", "Arabic"], [n for _, n in methods], values, title, ylim=(0, 1.1))
        ax.set_title(f"Text → image, test questions: {title}", fontsize=10)
    save(fig, "visual-retrieval-quality.svg")
    fig, ax = plt.subplots(figsize=(6, 3.4))
    i2i = results["image_to_image"]
    keys = [("object_jaccard", "Objects in common"), ("clip_int8_views", "CLIP int8 (selected)"), ("clip_fp32_views", "CLIP fp32"),
            ("mobileclip_s0_fp32_views", "MobileCLIP-S0 fp32")]
    bars(ax, ["Top-1", "Recall@3", "Recall@5"], [n for _, n in keys],
         [[i2i[k]["top1"], i2i[k]["hit@3"], i2i[k]["hit@5"]] for k, _ in keys], "share of queries", ylim=(0, 1.1))
    ax.set_title(f"Image → image ({results['image_to_image_queries']} query images)", fontsize=10)
    save(fig, "visual-image-to-image.svg")
    fig, ax = plt.subplots(figsize=(6, 3.2))
    lat = results["latency"]
    keys = [("embed_clip_int8_center_ms", "CLIP int8, 1 crop"), ("embed_clip_int8_views_ms", "CLIP int8, 2 views (selected)"),
            ("embed_clip_fp32_views_ms", "CLIP fp32, 2 views"), ("embed_mobileclip_s0_fp32_views_ms", "MobileCLIP-S0 fp32, 2 views")]
    vals = [lat[k]["median"] for k, _ in keys]
    ax.barh([n for _, n in keys], vals, color=COLOURS[0])
    for y, v in enumerate(vals):
        ax.text(v, y, f" {v:.0f} ms", va="center", fontsize=8)
    ax.set_xlabel("embedding time per stored frame, median (1 CPU thread)")
    ax.xaxis.grid(True, color=GRID)
    save(fig, "visual-embedding-latency.svg")


def system(labels, names, resources):
    rows = []
    for label in labels:
        data = json.loads((ROOT / f"data/audit/latency/{label}.json").read_text(encoding="utf-8"))
        res = json.loads((Path(resources) / f"resources-{label}.json").read_text())["rows"]
        ok = [r for r in data["rows"] if "error" not in r]
        rows.append({"first": statistics.median(r["speech_end_to_first_sentence_s"] for r in ok),
                     "server": data["frames"]["server_ms"]["median"], "server95": data["frames"]["server_ms"]["p95"],
                     "rate": data["frames"]["analysed_per_s"],
                     "ram": statistics.median(s["avail_mb"] for s in res), "backend": statistics.median(s["backend_mb"] for s in res if s["backend_mb"]),
                     "cpu": statistics.median(s["cpu"] for s in res)})
    fig, axes = plt.subplots(1, 4, figsize=(12, 3.4))
    for ax, key, title, fmt in ((axes[0], "first", "First spoken sentence (s, median)", "{:.2f}"),
                                (axes[1], "server", "Server time per frame (ms, median)", "{:.0f}"),
                                (axes[2], "backend", "Backend RAM (MB, median)", "{:.0f}"),
                                (axes[3], "ram", "Free system RAM (MB, median)", "{:.0f}")):
        vals = [r[key] for r in rows]
        ax.bar(range(len(rows)), vals, color=[COLOURS[0] if "off" in l or "base" in l else COLOURS[1] for l in labels])
        for x, v in enumerate(vals):
            ax.text(x, v, fmt.format(v), ha="center", va="bottom", fontsize=8)
        ax.set_xticks(range(len(rows)), names, rotation=30, ha="right", fontsize=8)
        ax.set_title(title, fontsize=9)
        ax.yaxis.grid(True, color=GRID)
        ax.set_axisbelow(True)
    save(fig, "visual-system-before-after.svg")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", nargs="*", default=[])
    parser.add_argument("--names", nargs="*", default=[])
    parser.add_argument("--resources", default="")
    args = parser.parse_args()
    retrieval(json.loads((ROOT / "data/audit/visual-retrieval-results.json").read_text(encoding="utf-8")))
    if args.labels:
        system(args.labels, args.names or args.labels, args.resources)


if __name__ == "__main__":
    main()
