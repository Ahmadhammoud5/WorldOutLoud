"""What the supervisor actually sees: false face masks and face coverage in the REAL preview.

1. ``make``: a frame-numbered MJPEG camera file (1280x720, Chrome plays MJPEG at 30 fps) of
   real faces (WIDER FACE val: frontal, profile, occluded, small, crowd) followed by hard
   negatives without people (openly licensed Commons photos of clocks, plates, wheels, sockets,
   lamps, fans, door knobs, pizza, mirrors...; data/audit/negatives) and face-like artworks.
   Each picture is held still, then panned (about 15% of the width per second) like a turning
   head, so stale server regions after camera motion are part of the test.
   The frame number is a 15-block barcode in the bottom 16 pixel rows.
2. ``analyse``: scores browser samples (preview canvas masks, read in Chrome by verify_local
   --mask-audit) and the redacted JPEGs saved in PostgreSQL against the ground truth.

Outputs (ignored): data/audit/video/mask-audit.mjpeg and .json. Public benchmark images only.
"""
import argparse
import base64
import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
W, H, FPS, ZOOM = 1280, 720, 30, 1.15
BITS, BLOCK, STRIP = 14, 20, 16
VIDEO = ROOT / "data/audit/video/mask-audit.mjpeg"
NEGATIVES = ROOT / "data/audit/negatives/images"
MASK = 110
CELL = 8  # browser samples are 160x90: one value per 8x8 block
# Masks are a privacy blur since 2026-11-26 (solid grey only as a fallback): a block counts as masked when its fine
# detail is gone. Same rule in the browser sampler (verify_local MASK_AUDIT): mean |4-neighbour Laplacian| of grey.
SMOOTH = 1.5


def smooth_blocks(image, cell=CELL):
    """Boolean grid (one value per ``cell`` x ``cell`` block): almost no fine detail left (blurred or solid)."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    lap = np.abs(cv2.Laplacian(gray, cv2.CV_32F, ksize=1))
    h, w = gray.shape[0] // cell, gray.shape[1] // cell
    return lap[:h * cell, :w * cell].reshape(h, cell, w, cell).mean(axis=(1, 3)) < SMOOTH


def barcode(frame, index):
    bits = [(index >> b) & 1 for b in range(BITS)]
    bits.append(sum(bits) % 2)  # parity
    frame[H - STRIP:, : (BITS + 1) * BLOCK] = 0
    for b, bit in enumerate(bits):
        frame[H - STRIP:, b * BLOCK:(b + 1) * BLOCK] = 255 if bit else 0


def read_barcode(rgb_row):
    """``rgb_row``: values at the centre of each block (len BITS+1). Returns index or None."""
    # Every block must be clearly black or white: a mask over the strip reads as grey (110), which
    # would otherwise decode as frame 0 with valid parity.
    if any(60 < v < 200 for v in rgb_row):
        return None
    bits = [1 if v > 128 else 0 for v in rgb_row]
    if sum(bits[:BITS]) % 2 != bits[BITS]:
        return None
    return sum(bit << b for b, bit in enumerate(bits[:BITS]))


def letterbox(image, cover):
    h, w = image.shape[:2]
    scale = (max if cover else min)(W / w, H / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
    canvas = np.full((H, W, 3), 40, np.uint8)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    sx, sy = max(0, -x0), max(0, -y0)
    canvas[max(0, y0):max(0, y0) + min(nh, H), max(0, x0):max(0, x0) + min(nw, W)] = resized[sy:sy + min(nh, H), sx:sx + min(nw, W)]
    return canvas, scale, x0, y0


def frame_view(base, offset):
    """The picture zoomed by ZOOM and cropped at horizontal ``offset`` (camera pan)."""
    big = cv2.resize(base, (int(W * ZOOM), int(H * ZOOM)), interpolation=cv2.INTER_LINEAR)
    oy = (big.shape[0] - H) // 2
    return big[oy:oy + H, offset:offset + W].copy(), oy


def plan_items():
    from tools.integration.evaluate_privacy import WIDER, annotations
    from tools.integration.evaluate_face_precision import EXCLUDED, FACE_LIKE
    items = sorted(annotations())

    def pick(test, count):
        return [(n, f) for n, f in items if f and test(f)][:count]
    big = lambda f: f["h"] >= 50
    faces = []
    for category, chosen in [
            ("frontal", pick(lambda fs: 1 <= len(fs) <= 3 and all(big(f) and f["pose"] == 0 and f["occl"] == 0 for f in fs), 4)),
            ("profile", pick(lambda fs: any(big(f) and f["pose"] == 1 for f in fs) and len(fs) <= 4, 4)),
            ("occluded", pick(lambda fs: any(big(f) and f["occl"] == 2 for f in fs) and len(fs) <= 4, 3)),
            ("small", pick(lambda fs: len(fs) >= 5 and all(16 <= f["h"] < 40 for f in fs), 2)),
            ("crowd", pick(lambda fs: sum(f["h"] >= 32 for f in fs) >= 6, 2))]:
        faces += [{"category": category, "path": str(WIDER / "WIDER_val/images" / n), "source": n,
                   "faces": [list(f["box"]) + [f["pose"], f["occl"]] for f in fs]} for n, fs in chosen]
    negatives, face_like, per_kind = [], [], {}
    for path in sorted(NEGATIVES.glob("*.jpg")):
        if path.stem in EXCLUDED:
            continue
        kind = path.stem.rsplit("_", 1)[0]
        if path.stem.startswith(FACE_LIKE):
            if len(face_like) < 6:
                face_like.append({"category": "face_like", "kind": kind, "path": str(path), "source": path.name, "faces": []})
            continue
        if per_kind.get(kind, 0) < 5:
            per_kind[kind] = per_kind.get(kind, 0) + 1
            negatives.append({"category": "negative", "kind": kind, "path": str(path), "source": path.name, "faces": []})
    return faces, negatives, face_like


def make():
    faces, negatives, face_like = plan_items()
    timeline, index = [], 0
    pan = int(W * ZOOM) - W
    VIDEO.parent.mkdir(parents=True, exist_ok=True)
    with VIDEO.open("wb") as out:
        for item in faces + negatives + face_like:
            seconds = 2.0 if item["category"] not in ("negative", "face_like") else 1.5
            total = int(seconds * FPS); still = total // 3
            image = cv2.imread(item["path"])
            base, scale, x0, y0 = letterbox(image, cover=item["category"] in ("negative", "face_like"))
            start = index
            for i in range(total):
                offset = 0 if i < still else int(round(pan * (i - still) / (total - still - 1)))
                view, _ = frame_view(base, offset)
                barcode(view, index)
                out.write(cv2.imencode(".jpg", view, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
                index += 1
            timeline.append({**{k: v for k, v in item.items() if k != "path"}, "start": start, "frames": total, "still": still,
                             "scale": scale, "x0": x0, "y0": y0})
    VIDEO.with_suffix(".json").write_text(json.dumps({"fps": FPS, "zoom": ZOOM, "pan": pan, "frames": index,
                                                       "timeline": timeline}), encoding="utf-8")
    print(index, "frames", round(index / FPS, 1), "s,", len(faces), "face pictures,", len(negatives), "negatives,",
          len(face_like), "face-like ->", VIDEO, round(VIDEO.stat().st_size / 2**20), "MB")


class Truth:
    def __init__(self, path=VIDEO.with_suffix(".json")):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.pan, self.frames, self.timeline = data["pan"], data["frames"], data["timeline"]
        self.bases = {}

    def item(self, index):
        for item in self.timeline:
            if item["start"] <= index < item["start"] + item["frames"]:
                return item
        return None

    def offset(self, item, index):
        i = index - item["start"]
        return 0 if i < item["still"] else int(round(self.pan * (i - item["still"]) / (item["frames"] - item["still"] - 1)))

    def faces(self, item, index):
        """Ground-truth face boxes in displayed pixels for this frame."""
        offset, oy = self.offset(item, index), (int(H * ZOOM) - H) // 2
        boxes = []
        for x1, y1, x2, y2, pose, occl in item["faces"]:
            sx = lambda v: (item["x0"] + v * item["scale"]) * ZOOM - offset
            sy = lambda v: (item["y0"] + v * item["scale"]) * ZOOM - oy
            box = [sx(x1), sy(y1), sx(x2), sy(y2)]
            if box[2] > 0 and box[0] < W and box[3] > 0 and box[1] < H - STRIP:
                boxes.append({"box": box, "pose": pose, "occl": occl, "height": box[3] - box[1]})
        return boxes

    def original(self, item, index):
        if item["source"] not in self.bases:
            negative = item["category"] in ("negative", "face_like")
            path = NEGATIVES / item["source"] if negative else ROOT / "data/audit/wider/WIDER_val/images" / item["source"]
            self.bases = {item["source"]: letterbox(cv2.imread(str(path)), cover=negative)[0]}
        return frame_view(self.bases[item["source"]], self.offset(item, index))[0]


def unpack(sample):
    bits = np.unpackbits(np.frombuffer(base64.b64decode(sample["mask"]), np.uint8))[: 160 * 90]
    return bits.reshape(90, 160).astype(bool)


def score_mask(truth, item, index, masked, cell):
    """masked: boolean grid (cell px per value). Returns face rows and false-mask share."""
    original = truth.original(item, index)
    grid_h, grid_w = masked.shape
    # Cells that were already smooth in the original (sky, walls, smooth skin) cannot tell a mask apart: excluded
    # everywhere, also from face coverage (a smooth cheek must not count as masked).
    ambiguous = cv2.resize(smooth_blocks(original, CELL).astype(np.uint8), (grid_w, grid_h), interpolation=cv2.INTER_NEAREST) > 0
    allowed = np.zeros_like(masked)
    rows = []
    for face in truth.faces(item, index):
        x1, y1, x2, y2 = face["box"]
        w, h = x2 - x1, y2 - y1
        # Generous allowance around a real face (masks are padded for privacy): 60% each side.
        ax1, ay1, ax2, ay2 = [int(np.clip(v / cell, 0, lim)) for v, lim in
                              ((x1 - 0.6 * w, grid_w), (y1 - 0.8 * h, grid_h), (x2 + 0.6 * w, grid_w), (y2 + 0.6 * h, grid_h))]
        allowed[ay1:ay2 + 1, ax1:ax2 + 1] = True
        fx1, fy1, fx2, fy2 = [int(np.clip(round(v / cell), 0, lim - 1)) for v, lim in ((x1, grid_w), (y1, grid_h), (x2, grid_w), (y2, grid_h))]
        region = masked[fy1:max(fy1 + 1, fy2), fx1:max(fx1 + 1, fx2)]
        clear = ~ambiguous[fy1:max(fy1 + 1, fy2), fx1:max(fx1 + 1, fx2)]
        region = region[clear] if clear.any() else region
        rows.append({"height": round(face["height"]), "pose": face["pose"], "occl": face["occl"],
                     "coverage": float(region.mean()) if region.size else 0.0})
    usable = ~ambiguous
    false = masked & ~allowed & usable
    return rows, float(false.sum()) / max(1, int(usable.sum()))


def summarise(rows, false_shares, categories):
    def rate(selected):
        return f"{sum(r['coverage'] >= 0.7 for r in selected)}/{len(selected)}" if selected else "0/0"
    sized = [r for r in rows if r["height"] >= 32]
    by = {}
    for category in sorted(set(categories)):
        shares = [s for s, c in zip(false_shares, categories) if c == category]
        by[category] = {"samples": len(shares), "mean_false_mask_pct": round(100 * float(np.mean(shares)), 2) if shares else None,
                        "samples_with_false_mask_over_1pct": sum(s > 0.01 for s in shares)}
    return {"faces_protected_ge_32px": rate(sized), "faces_protected_lt_32px": rate([r for r in rows if r["height"] < 32]),
            "profile_ge_32px": rate([r for r in sized if r["pose"] == 1]), "occluded_ge_32px": rate([r for r in sized if r["occl"] == 2]),
            "false_mask_by_category": by}


def analyse_browser(truth, samples):
    rows, shares, categories, sources, unread, not_live = [], [], [], {}, 0, 0
    for sample in samples:
        if not sample.get("live"):
            not_live += 1; continue
        # Older samples carry a decoded index only; 0 there may be a masked strip, so it is dropped.
        index = read_barcode(sample["bar"]) if "bar" in sample else (sample.get("index") or None)
        item = truth.item(index) if index is not None else None
        if item is None:
            unread += 1; continue
        face_rows, share = score_mask(truth, item, index, unpack(sample), W / 160)
        rows += face_rows; shares.append(share); categories.append(item["category"])
        if item["category"] in ("negative", "face_like"):
            for mask in sample.get("masks", []):
                kind = mask["s"]; x1, y1, x2, y2 = mask["b"]
                area = max(0, min(x2, 1) - max(x1, 0)) * max(0, min(y2, 1) - max(y1, 0))
                entry = sources.setdefault(f'{item["category"]}:{kind}', {"masks": 0, "area_pct_sum": 0.0})
                entry["masks"] += 1; entry["area_pct_sum"] += 100 * area
    negatives = sum(c == "negative" for c in categories)
    for entry in sources.values():
        entry["mean_area_pct_per_negative_sample"] = round(entry.pop("area_pct_sum") / max(1, negatives), 2)
    fps = [s["fps"] for s in samples if s.get("live") and s.get("fps")]
    return {"samples": len(samples), "scored": len(shares), "barcode_unreadable": unread, "not_live": not_live,
            "preview_fps_median": float(np.median(fps)) if fps else None,
            "preview_fps_p10": float(np.percentile(fps, 10)) if fps else None,
            **summarise(rows, shares, categories), "false_masks_by_source_on_negatives": sources}


def analyse_stored(truth, images):
    """Redacted JPEGs saved in PostgreSQL (what memory search and the VLM see)."""
    rows, shares, categories, unread = [], [], [], 0
    for data in images:
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            continue
        if image.shape[1] != W:
            image = cv2.resize(image, (W, H))
        centre = image[H - STRIP // 2, [b * BLOCK + BLOCK // 2 for b in range(BITS + 1)]].mean(axis=1)
        index = read_barcode(centre)
        item = truth.item(index) if index is not None else None
        if item is None:
            unread += 1; continue
        # Blurred or solid: fine detail gone (JPEG noise of a stored frame stays below the threshold).
        grid = smooth_blocks(image, CELL)
        face_rows, share = score_mask(truth, item, index, grid, W / 160)
        rows += face_rows; shares.append(share); categories.append(item["category"])
    return {"stored_frames": len(images), "scored": len(shares), "barcode_unreadable": unread, **summarise(rows, shares, categories)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["make"])
    parser.parse_args()
    make()


if __name__ == "__main__":
    main()
