"""Visual retrieval evaluation: object search vs text search vs image embeddings vs hybrid (2026-11-28).

Material (local, ignored, never committed): openly licensed Wikimedia Commons photos fetched by
``fetch_commons_samples --set visual-retrieval`` (colour/state pairs, objects outside COCO, multi-object scenes)
plus the existing face-privacy hard negatives (fans, clocks, plates, lamps...) as distractors. Every image is
face-redacted by the production FaceRedactor before anything is embedded, exactly as stored keyframes are.
Image tags (checked by eye on contact sheets) are in ``visual_retrieval_labels.json``; queries and expected
tags were written before any result was seen (``visual_retrieval_queries.json``).

Methods, all over the same collection:
* object   - YOLO26n labels of each image (memory threshold 0.5), the query's COCO labels (no colours/states);
* text     - multilingual-E5 query vs a text description of each image (its YOLO labels), i.e. what text-only
             semantic search could do on frames without signs;
* image    - CLIP text -> image cosine (the variant under test);
* hybrid   - image similarity plus a bonus for frames whose stored YOLO labels match the query
             (backend/integration/memory.py ``visual_scores``, the production rule).

Run (launcher environment, so the detection runtime is importable):
  python -m tools.integration.evaluate_visual_retrieval --sheets          # contact sheets for labelling
  python -m tools.integration.evaluate_visual_retrieval                   # all variants, results JSON
Results: data/audit/visual-retrieval-results.json (ignored).
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/audit/visual-retrieval"
NEGATIVES = ROOT / "data/audit/negatives/images"
NEGATIVE_KINDS = ("fan", "clock", "plate", "lamp", "mirror", "ball", "pizza", "socket", "manhole", "button")
LABELS = Path(__file__).with_name("visual_retrieval_labels.json")
QUERIES = Path(__file__).with_name("visual_retrieval_queries.json")
CACHE = DATA / "cache.npz"
OUT = ROOT / "data/audit/visual-retrieval-results.json"
LANGUAGES = ("en", "fr", "ar")


def collection():
    """Relative names of every evaluation image (downloaded set + chosen negatives)."""
    names = sorted(str(p.relative_to(DATA)).replace("\\", "/") for p in DATA.glob("*/*.jpg"))
    names += sorted("negatives/" + p.name for kind in NEGATIVE_KINDS for p in NEGATIVES.glob(f"{kind}*.jpg"))
    return names


def load(name):
    path = NEGATIVES / name.split("/", 1)[1] if name.startswith("negatives/") else DATA / name
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError(name)
    if max(image.shape[:2]) > 1280:   # stored keyframes are at most 1280 px wide (Mira's selector)
        scale = 1280 / max(image.shape[:2])
        image = cv2.resize(image, (round(image.shape[1] * scale), round(image.shape[0] * scale)), interpolation=cv2.INTER_AREA)
    return image


def sheets():
    names = collection()
    out = DATA / "sheets"
    out.mkdir(exist_ok=True)
    for page in range(0, len(names), 20):
        tiles = []
        for index, name in enumerate(names[page:page + 20]):
            tile = cv2.resize(load(name), (320, 240), interpolation=cv2.INTER_AREA)
            cv2.rectangle(tile, (0, 0), (320, 22), (0, 0, 0), -1)
            cv2.putText(tile, f"{page + index}: {name[-28:]}", (4, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
            tiles.append(tile)
        while len(tiles) % 5:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i + 5]) for i in range(0, len(tiles), 5)]
        cv2.imwrite(str(out / f"sheet_{page // 20:02d}.jpg"), np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 80])
    print(f"{len(names)} images, sheets in {out}")


# --- Embeddings of the redacted collection -----------------------------------------------------------------------
def prepare(names):
    """Redacted pixels, YOLO labels and every model's vectors, cached (the slow part)."""
    from backend.integration import image_embeddings as ie
    from backend.integration.embeddings import TextEmbedder
    from backend.integration.privacy import FaceRedactor
    from backend.mira.detectors import Detector
    cached = dict(np.load(CACHE, allow_pickle=True)) if CACHE.exists() else {}
    if cached.get("names") is not None and list(cached["names"]) == names:
        return {k: (v.item() if v.dtype == object and v.shape == () else v) for k, v in cached.items()}
    detector, redactor = Detector("yolo26n", device="cpu", confidence=0.25), FaceRedactor()
    variants = candidate_encoders()
    e5 = TextEmbedder()
    store = {name: [] for name in variants}
    timing = {name: [] for name in variants}
    objects, descriptions, regions = [], [], 0
    for name in names:
        bgr = load(name)
        found = detector.predict(bgr)
        persons = [(d.box, float(d.confidence)) for d in found if d.label == "person"]
        safe = redactor.redact(bgr, persons, objects=[(d.box, d.label, float(d.confidence)) for d in found if d.label != "person"])
        regions += len(getattr(safe, "boxes", []) or [])
        image = safe.image
        labels = sorted({d.label for d in found if float(d.confidence) >= 0.5})
        objects.append(labels)
        descriptions.append("objects: " + (", ".join(labels) if labels else "nothing detected"))
        for variant, (encode, _) in variants.items():
            started = time.perf_counter()
            store[variant].append(encode(image))
            timing[variant].append((time.perf_counter() - started) * 1000)
    data = {"names": np.array(names, dtype=object), "objects": np.array(objects, dtype=object),
            "e5": e5.embed(descriptions, "passage"), "timing": np.array(timing, dtype=object),
            "redacted_regions": regions}
    for variant in variants:
        data["img_" + variant] = np.stack(store[variant])
    np.savez(CACHE, **data)
    data["timing"] = timing
    return data


def candidate_encoders():
    """Image-side variants: name -> (encode(bgr) -> vector, text side id). Only provisioned ones."""
    import onnxruntime
    from backend.integration import image_embeddings as ie
    variants = {}

    def session(path):
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads, options.inter_op_num_threads = 1, 1
        return onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])

    def clip(path, mode):
        model = session(path)

        def encode(bgr):
            if mode == "views":
                rgb = ie.views(bgr)
            else:
                h, w = bgr.shape[:2]
                if mode == "center":
                    scale = ie.SIZE / min(h, w)
                    small = cv2.resize(bgr, (max(ie.SIZE, round(w * scale)), max(ie.SIZE, round(h * scale))), interpolation=cv2.INTER_AREA)
                    y, x = (small.shape[0] - ie.SIZE) // 2, (small.shape[1] - ie.SIZE) // 2
                    small = small[y:y + ie.SIZE, x:x + ie.SIZE]
                else:   # squash
                    small = cv2.resize(bgr, (ie.SIZE, ie.SIZE), interpolation=cv2.INTER_AREA)
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)[None]
            return ie.frame_vector(model.run(None, {"pixel_values": ie.tensor(rgb)})[0])
        return encode

    if ie.IMAGE_MODEL.is_file():
        for mode in ("views", "center", "squash"):
            variants[f"clip_int8_{mode}"] = (clip(ie.IMAGE_MODEL, mode), "clip")
    fp32 = ie.CLIP_DIR / "vision_model.onnx"
    if fp32.is_file():
        variants["clip_fp32_views"] = (clip(fp32, "views"), "clip")
    for quality in ("vision_model", "vision_model_quantized"):
        mobile = ROOT / f"models/embeddings/mobileclip-s0/{quality}.onnx"
        if mobile.is_file():
            variants[f"mobileclip_s0_{'fp32' if quality == 'vision_model' else 'int8'}_views"] = (mobile_encoder(session(mobile)), "mobileclip")
    return variants


def mobile_encoder(model):
    """MobileCLIP-S0 (Xenova export: its own config marks the vision tower fp32-only)."""
    from backend.integration import image_embeddings as ie
    if True:
        name = model.get_inputs()[0].name

        def encode_mobile(bgr):
            # MobileCLIP-S0 export: 256 px, no mean/std normalisation (preprocessor_config.json); same square views.
            import cv2 as _cv2
            h, w = bgr.shape[:2]
            side, longer = min(h, w), max(h, w)
            offsets = [0] if longer <= 1.15 * side else [0, longer - side]
            crops = []
            for o in offsets:
                crop = bgr[:, o:o + side] if w >= h else bgr[o:o + side, :]
                crops.append(_cv2.cvtColor(_cv2.resize(crop, (256, 256), interpolation=_cv2.INTER_AREA), _cv2.COLOR_BGR2RGB))
            x = (np.stack(crops).astype(np.float32) / 255.0).transpose(0, 3, 1, 2).copy()
            return ie.frame_vector(model.run(None, {name: x})[0])
        return encode_mobile


def text_encoders():
    """Query-side encoders: name -> encode(text, language)."""
    import onnxruntime
    from tokenizers import Tokenizer
    from backend.integration import image_embeddings as ie
    encoders = {}
    shared = ie.TextEncoder(threads=2)
    english = ie.CLIP_DIR / "text_model_quantized.onnx"
    if english.is_file():   # research comparison only: CLIP's own (English-only) text tower, not used in production
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        clip_text = onnxruntime.InferenceSession(str(english), options, providers=["CPUExecutionProvider"])
        clip_tokens = Tokenizer.from_file(str(ie.CLIP_DIR / "tokenizer.json"))
        clip_tokens.enable_truncation(77)
        encoders["clip_en"] = lambda text, language: ie.normalized(
            clip_text.run(None, {"input_ids": np.array([clip_tokens.encode(text).ids], np.int64)})[0][0])
    if ie.MULTI_MODEL.is_file():
        encoders["multilingual"] = lambda text, language: shared.encode(text, language)
    mobile = ROOT / "models/embeddings/mobileclip-s0/text_model_quantized.onnx"
    if mobile.is_file():
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        model = onnxruntime.InferenceSession(str(mobile), options, providers=["CPUExecutionProvider"])
        tokenizer = Tokenizer.from_file(str(mobile.with_name("tokenizer.json")))
        shape = model.get_inputs()[0].shape

        def encode_mobile(text, language):
            ids = tokenizer.encode(text).ids[:77]
            ids = ids + [0] * (77 - len(ids))   # this export's position table is fixed at 77 tokens
            return ie.normalized(model.run(None, {model.get_inputs()[0].name: np.array([ids], np.int64)})[0][0])
        encoders["mobileclip_text"] = encode_mobile
    return encoders


# --- Scoring -----------------------------------------------------------------------------------------------------
def metrics(rankings, relevants, scores=None, threshold=None):
    """Top-1, hit@3, hit@5, MRR over queries that have relevant images; abstention on absent ones."""
    present = [(r, rel) for r, rel in zip(rankings, relevants) if rel]
    absent = [i for i, rel in enumerate(relevants) if not rel]
    out = {"queries": len(present)}
    if present:
        out["top1"] = sum(r[0] in rel for r, rel in present if r) / len(present)
        for k in (3, 5):
            out[f"hit@{k}"] = sum(bool(set(r[:k]) & rel) for r, rel in present) / len(present)
        out["mrr"] = sum(next((1 / (i + 1) for i, x in enumerate(r) if x in rel), 0) for r, rel in present) / len(present)
    if scores is not None and threshold is not None:
        out["absent_queries"] = len(absent)
        out["absent_correctly_unanswered"] = sum(scores[i] < threshold for i in absent)
        out["present_wrongly_unanswered"] = sum(scores[i] < threshold for i, rel in enumerate(relevants) if rel)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sheets", action="store_true")
    args = parser.parse_args()
    if args.sheets:
        return sheets()
    from backend.integration import image_embeddings as ie
    from backend.integration.embeddings import TextEmbedder
    from backend.integration.memory import query_labels, visual_query, visual_scores
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    tags, excluded = labels["images"], set(labels["exclude"])
    names = [n for n in collection() if n in tags and n not in excluded]
    data = prepare(names)
    queries = json.loads(QUERIES.read_text(encoding="utf-8"))["queries"]
    rel = [{i for i, n in enumerate(names) if q["tags"] and set(q["tags"]) <= set(tags[n])} for q in queries]
    objects = [set(o) for o in data["objects"]]
    e5 = TextEmbedder()
    texts = text_encoders()
    results = {"collection": len(names), "redacted_regions": int(data["redacted_regions"]), "queries": len(queries),
               "relevant_per_query": {q["id"]: len(r) for q, r in zip(queries, rel)}, "methods": {}, "latency": {}}
    for variant in [k[4:] for k in data if k.startswith("img_")]:
        ms = sorted(data["timing"][variant])
        results["latency"][f"embed_{variant}_ms"] = {"median": round(statistics.median(ms), 1), "p95": round(ms[int(0.95 * len(ms)) - 1], 1)}

    for qi, query in enumerate(queries):
        for language in LANGUAGES:
            for form, text in zip(("phrase", "question"), query[language]):
                phrase = visual_query(text, language) if form == "question" else text
                labels = query_labels(phrase)
                # object search: frames with ALL requested COCO labels; no label -> nothing
                if labels:
                    hits = [i for i, o in enumerate(objects) if set(labels) <= o]
                    ranking = sorted(hits, key=lambda i: (-len(objects[i]), i))
                else:
                    ranking = []
                add(results, "object", language, query, form, ranking, rel[qi], 1.0 if ranking else 0.0)
                started = time.perf_counter()
                qv = e5.embed([phrase], "query")[0]
                e5ms = (time.perf_counter() - started) * 1000
                s = data["e5"] @ qv
                add(results, "text_e5", language, query, form, list(np.argsort(-s)), rel[qi], float(s.max()), e5ms)
                for tname, encode in texts.items():
                    started = time.perf_counter()
                    tv = encode(phrase, language)
                    tms = (time.perf_counter() - started) * 1000
                    for variant in [k[4:] for k in data if k.startswith("img_")]:
                        if (tname == "mobileclip_text") != variant.startswith("mobileclip"):
                            continue
                        matrix = data["img_" + variant]
                        started = time.perf_counter()
                        sims = matrix @ tv
                        rank_ms = (time.perf_counter() - started) * 1000
                        add(results, f"image:{variant}:{tname}", language, query, form, list(np.argsort(-sims)), rel[qi],
                            float(sims.max()), tms, rank_ms)
                        hybrid = visual_scores(sims, [sorted(o) for o in objects], labels)
                        add(results, f"hybrid:{variant}:{tname}", language, query, form, list(np.argsort(-hybrid)), rel[qi],
                            float(hybrid.max()), tms, rank_ms)
    summarise(results, queries)
    # image -> image: each downloaded image that really shows its search subject (by its labels) against all others;
    # relevant = every other image labelled with that subject (any folder: the same chair can be in two searches).
    subject = {"potted_plant": ("plant",), "laptop_and_cup": ("laptop", "cup")}
    pairs = []
    for i, name in enumerate(names):
        folder = name.split("/")[0]
        if folder == "negatives":
            continue
        want = set(subject.get(folder, (folder,)))
        if want <= set(tags[name]):
            pairs.append((i, {j for j, other in enumerate(names) if j != i and want <= set(tags[other])}))
    results["image_to_image_queries"] = len(pairs)
    for variant in [k[4:] for k in data if k.startswith("img_")]:
        matrix = data["img_" + variant]
        rankings = []
        for i, _ in pairs:
            sims = matrix @ matrix[i]
            sims[i] = -9
            rankings.append(list(np.argsort(-sims)))
        results.setdefault("image_to_image", {})[variant] = metrics(rankings, [r for _, r in pairs])
    rankings = []
    for i, _ in pairs:
        jac = np.array([len(objects[i] & o) / max(1, len(objects[i] | o)) if j != i else -9 for j, o in enumerate(objects)])
        rankings.append(list(np.argsort(-jac, kind="stable")))
    results.setdefault("image_to_image", {})["object_jaccard"] = metrics(rankings, [r for _, r in pairs])
    OUT.write_text(json.dumps(results, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in results.items() if k != "methods"}, indent=1, ensure_ascii=False))


def add(results, method, language, query, form, ranking, relevant_set, top, text_ms=None, rank_ms=None):
    key = f"{method}|{language}|{query['split']}|{form}"
    entry = results["methods"].setdefault(key, {"rankings": [], "relevant": [], "top_scores": [], "ids": [],
                                                "text_ms": [], "rank_ms": []})
    entry["rankings"].append([int(x) for x in ranking[:10]])
    entry["relevant"].append(sorted(int(x) for x in relevant_set))
    entry["top_scores"].append(round(top, 4))
    entry["ids"].append(query["id"])
    if text_ms is not None:
        entry["text_ms"].append(round(text_ms, 2))
    if rank_ms is not None:
        entry["rank_ms"].append(round(rank_ms, 3))


def summarise(results, queries):
    from backend.integration.memory import VISUAL_ACCEPT
    table = {}
    for key, entry in results["methods"].items():
        method, language, split, form = key.split("|")
        threshold = VISUAL_ACCEPT.get(method.split(":")[-1]) if method.startswith(("image", "hybrid")) else None
        if method in ("object",):
            threshold = 0.5
        m = metrics(entry["rankings"], [set(r) for r in entry["relevant"]], entry["top_scores"], threshold)
        if entry["text_ms"]:
            m["text_ms_median"] = round(statistics.median(entry["text_ms"]), 2)
        if entry["rank_ms"]:
            m["rank_ms_median"] = round(statistics.median(entry["rank_ms"]), 3)
        # failures for the report
        m["misses"] = [qid for qid, r, rel in zip(entry["ids"], entry["rankings"], entry["relevant"]) if rel and (not r or r[0] not in rel)]
        table[key] = m
    results["summary"] = table


if __name__ == "__main__":
    main()
