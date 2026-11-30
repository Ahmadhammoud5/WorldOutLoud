"""Visual-memory acceptance run: a simulated 10-minute corridor walk past door signs.

Real components: face redaction, YOLO26n, Mira's frame selection and rolling storage,
PaddleOCR (local subprocess), door detection, multilingual-E5 embeddings and
PostgreSQL (a disposable UUID schema, dropped afterwards). The clock is simulated
so a 10-minute walk runs in minutes; the 10 s before and during each door are
paced in real time so the background OCR queue behaves as it would live.

SYNTHETIC MATERIAL: openly licensed Commons door/corridor photos (ignored
data/audit/commons) with signs rendered by Windows GDI+ (real Arabic shaping) and
composited with perspective, blur and JPEG. Not a real-camera result.

Compared on the same stored data: Mira/session frame lookup (previous `choose`),
event memory without embeddings (lexical) and event memory with embeddings (hybrid).
Run (launcher environment): python -m tools.integration.evaluate_memory [--languages en,fr,ar]
Results: data/audit/memory-results.json (ignored).
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import time
from uuid import uuid4

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from psycopg import sql  # noqa: E402

from backend.integration.events import fold  # noqa: E402
from backend.integration.memory import (_folded_question, choose, memory_answer, rank_events,  # noqa: E402
                                        specific_terms)
from backend.integration.service import IntegrationSettings, SessionWorker  # noqa: E402
from backend.integration.storage import SessionDatabase  # noqa: E402
from ocr.metrics import character_errors  # noqa: E402
from tools.integration.evaluate_arabic_ocr import render  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
W, H = 1280, 720
DOOR_TIMES = [20, 100, 180, 300, 420, 520]
END = 600
# Door photo per sign: signs 0 and 1 share the SAME door photo (similar-looking doors, different text).
DOORS = ["014", "014", "124", "019", "077", "122"]
CORRIDORS = ["012", "024", "085", "100", "101", "123", "132", "133", "096", "097"]
SIGNS = {
    "en": ["ROOM 204 COMPUTER LAB", "ROOM 206 PHYSICS LAB", "EXIT", "LIBRARY", "ROOM 118 OFFICE", "STAFF ONLY"],
    "fr": ["SALLE 112 BIBLIOTHÈQUE", "SALLE 114 INFORMATIQUE", "SORTIE", "SECRÉTARIAT", "SALLE 210 PHYSIQUE", "ACCUEIL"],
    "ar": ["غرفة ٢٠٤ مختبر الحاسوب", "غرفة ٢٠٦ مختبر الفيزياء", "مخرج", "المكتبة", "غرفة ١١٨ الإدارة", "قاعة المحاضرات"],
}
# (asked at simulated second, question, expected sign index | None = not recorded | "ambiguous" | set of acceptable)
QUESTIONS = {
    "en": [(30, "What did the last door say?", 0),
           (190, "What was written on the door we just passed?", 2),
           (480, "What did the door from three minutes ago say?", 3),
           (600, "What did the last door say?", 5),
           (600, "And the door before that?", 4),
           (600, "What was written on the door from five minutes ago?", 3),
           (600, "What was written on the door from ten minutes ago?", 0),
           (600, "Which room was the computer lab?", 0),
           (600, "What did the sign for room 206 say?", 1),
           (600, "What did the exit sign say earlier?", 2),
           (600, "What did the door of room 999 say?", None),
           (600, "What was written on the door we passed earlier?", "ambiguous"),
           (600, "What sign did I pass between three and five minutes ago?", {3, 4}),
           (600, "What signs did we pass?", "list")],
    "fr": [(30, "Qu'est-ce qui était écrit sur la dernière porte ?", 0),
           (190, "Qu'est-ce qui était écrit sur la porte que je viens de passer ?", 2),
           (480, "Que disait la porte d'il y a trois minutes ?", 3),
           (600, "Que disait la dernière porte ?", 5),
           (600, "Et la porte d'avant celle-là ?", 4),
           (600, "Qu'est-ce qui était écrit sur la porte il y a cinq minutes ?", 3),
           (600, "Qu'est-ce qui était écrit sur la porte il y a dix minutes ?", 0),
           (600, "Quelle salle était la salle informatique ?", 1),
           (600, "Que disait le panneau de la salle 112 ?", 0),
           (600, "Que disait le panneau de sortie tout à l'heure ?", 2),
           (600, "Que disait la porte de la salle 999 ?", None),
           (600, "Qu'est-ce qui était écrit sur la porte précédente ?", 5),
           (600, "Quel panneau ai-je vu entre trois et cinq minutes ?", {3, 4}),
           (600, "Quels panneaux avons-nous vus ?", "list")],
    "ar": [(30, "شو كان مكتوب عآخر باب؟", 0),
           (190, "شو كان مكتوب عالباب اللي مرقنا من عنده هلأ قبل شوي؟", 2),
           (480, "شو كان مكتوب عالباب من تلات دقايق؟", 3),
           (600, "شو كان مكتوب على آخر باب؟", 5),
           (600, "واللي قبله؟", 4),
           (600, "شو كان مكتوب عالباب اللي مرقنا من عنده قبل خمس دقايق؟", 3),
           (600, "شو كان مكتوب عالباب قبل عشر دقايق؟", 0),
           (600, "وين كان مختبر الحاسوب؟ شو كان مكتوب عالباب؟", 0),
           (600, "شو كان مكتوب على باب الغرفة ٢٠٦؟", 1),
           (600, "شو كانت لافتة المخرج؟", 2),
           (600, "شو كان مكتوب على باب الغرفة ٩٩٩؟", None),
           (600, "شو كان مكتوب عالباب اللي مرقنا من عنده؟", "ambiguous"),
           (600, "أي لافتة شفت بين تلات وخمس دقايق؟", {3, 4}),
           (600, "شو اللافتات اللي شفناها؟", "list")],
}


# Held-out phrasings written AFTER ranking was tuned on QUESTIONS (never used for tuning).
HELD_OUT = {
    "en": [(40, "Tell me what that sign on the door said.", 0),
           (200, "Read me the most recent door sign.", 2),
           (600, "Which door had the library?", 3),
           (600, "What did the door say about eight minutes ago?", 1),
           (600, "Repeat the sign from room 118.", 4),
           (600, "What was on the door right before the office?", 3),
           (600, "Where was the way out sign? What did it say?", 2),
           (600, "What did the sign on room 555 say?", None)],
    "fr": [(40, "Qu'est-ce qu'indiquait le panneau de la porte ?", 0),
           (200, "Lis-moi le dernier panneau de porte.", 2),
           (600, "Quelle porte était le secrétariat ?", 3),
           (600, "Que disait la porte il y a environ huit minutes ?", 1),
           (600, "Répète le panneau de la salle 210.", 4),
           (600, "Où était la bibliothèque ?", 0),
           (600, "Que disait la sortie ?", 2),
           (600, "Que disait le panneau de la salle 555 ?", None)],
    "ar": [(40, "شو كان مكتوب على هاللافتة عالباب؟", 0),
           (200, "اقرالي آخر لافتة باب شفناها", 2),
           (600, "وين كانت المكتبة؟", 3),
           (600, "شو كان مكتوب عالباب من تقريبا تمن دقايق؟", 1),
           (600, "وين كانت قاعة المحاضرات؟", 5),
           (600, "شو كانت لافتة الطوارئ أو المخرج؟", 2),
           (600, "شو كان مكتوب على باب الغرفة ٥٥٥؟", None)],
}


def frame_of(image):
    h, w = image.shape[:2]
    if w / h > W / H:
        nw = int(h * W / H); image = image[:, (w - nw) // 2:(w - nw) // 2 + nw]
    else:
        nh = int(w * H / W); image = image[(h - nh) // 2:(h - nh) // 2 + nh]
    return cv2.resize(image, (W, H), interpolation=cv2.INTER_AREA)


def photo(name):
    return frame_of(cv2.imread(str(ROOT / f"data/audit/commons/images/{name}.jpg")))


def with_sign(door, sign, width=0.26, centre=(0.5, 0.33), seed=0):
    rng = np.random.default_rng(seed)
    frame = door.copy()
    sw = int(W * width); sh = int(sign.shape[0] * sw / sign.shape[1])
    small = cv2.resize(sign, (sw, sh), interpolation=cv2.INTER_AREA)
    x, y = int(centre[0] * W - sw / 2), int(centre[1] * H - sh / 2)
    src = np.float32([[0, 0], [sw, 0], [sw, sh], [0, sh]])
    d = rng.uniform(0, 0.06, 4) * sw
    dst = np.float32([[x + d[0], y], [x + sw - d[1], y + d[2] * 0.3], [x + sw, y + sh], [x, y + sh - d[3] * 0.3]])
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(small, matrix, (W, H))
    mask = cv2.warpPerspective(np.full((sh, sw), 255, np.uint8), matrix, (W, H)) > 0
    frame[mask] = warped[mask]
    return frame


def zoom(frame, scale, shift=0.0):
    cw, ch = W / scale, H / scale
    x = (W - cw) / 2 + shift * W; y = (H - ch) / 2
    x = min(max(0, x), W - cw)
    return cv2.resize(frame[int(y):int(y + ch), int(x):int(x + cw)], (W, H), interpolation=cv2.INTER_LINEAR)


def camera(frame, seed):
    """Light motion blur/noise and browser-like JPEG q80."""
    rng = np.random.default_rng(seed)
    frame = cv2.GaussianBlur(frame, (0, 0), 0.7)
    frame = np.clip(frame.astype(np.int16) + rng.normal(0, 3, frame.shape).astype(np.int16), 0, 255).astype(np.uint8)
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()


def timeline(language, signs):
    """Yield (simulated second, jpeg bytes, paced, sign index or None)."""
    doors = {t: index for index, t in enumerate(DOOR_TIMES)}
    t, step = 1.0, 0.5
    while t < END - 2:
        door = next((s for s in DOOR_TIMES if s <= t < s + 4), None)
        if door is not None:
            index = doors[door]
            progress = (t - door) / 4
            frame = zoom(with_sign(photo(DOORS[index]), signs[index], seed=index), 1.0 + 0.3 * progress)
            yield t, camera(frame, int(t * 10)), True, index
        else:
            corridor = photo(CORRIDORS[int(t // 30) % len(CORRIDORS)])
            phase = (t % 30) / 30
            paced = any(s - 10 <= t < s for s in DOOR_TIMES)
            yield t, camera(zoom(corridor, 1.0 + 0.4 * phase, shift=0.02 * np.sin(t)), int(t * 10)), paced, None
        t += step


def distinctive(sign):
    """Room number if the sign has one, else its last word (folded)."""
    folded = fold(sign)
    digits = "".join(ch for ch in folded if ch.isdigit())
    return digits or folded.split()[-1]


def correct(expected, choice, ambiguous, ids):
    if expected is None:
        return choice is None
    if expected == "ambiguous":
        return ambiguous
    if choice is None:
        return False
    allowed = expected if isinstance(expected, set) else {expected}
    return ids.get(choice["id"]) in allowed and (isinstance(expected, set) or not ambiguous)


def run_language(language, schema):
    class IsolatedDatabase(SessionDatabase):
        def __init__(self):
            super().__init__()
            self.connection.execute(sql.SQL("SET search_path TO {}").format(sql.Identifier(schema)))
            self.connection.execute((ROOT / "backend/mira/schema.sql").read_text())
            self.connection.execute((ROOT / "backend/integration/schema.sql").read_text())

    signs = SIGNS[language]
    images = render(signs)
    clock = {"now": 1_000_000.0}
    start = clock["now"]
    worker = SessionWorker(IntegrationSettings("k" * 32), database_factory=IsolatedDatabase, clock=lambda: clock["now"])
    report = {"language": language, "signs": signs}
    try:
        session = worker.create(language)
        sid, token = session["id"], session["token"]
        stats = {"frames": 0, "stored": 0, "door_frames": 0, "door_frames_stored": 0, "ingest_ms": []}
        sequence = 0
        for t, data, paced, sign in timeline(language, [images[i] for i in range(len(signs))]):
            began = time.perf_counter()
            clock["now"] = start + t + 0.1
            sequence += 1
            outcome = worker.ingest(sid, token, data, sequence, start + t)
            stats["ingest_ms"].append((time.perf_counter() - began) * 1000)
            stats["frames"] += 1; stats["stored"] += bool(outcome.get("stored"))
            if sign is not None:
                stats["door_frames"] += 1; stats["door_frames_stored"] += bool(outcome.get("stored"))
            if paced:
                time.sleep(max(0.0, 0.5 - (time.perf_counter() - began)))
        for _, _, future in list(worker.ocr_pending):
            future.result(timeout=60)
        worker.drain_ocr()
        events = worker.events(sid, token)
        rows = worker.frames(sid, token, limit=100)
        ids = {}
        report["events"] = []
        for event in sorted(events, key=lambda e: e["first_seen"]):
            target = min(range(len(signs)), key=lambda i: abs(event["first_seen"] - (start + DOOR_TIMES[i])))
            if abs(event["first_seen"] - (start + DOOR_TIMES[target])) <= 6:
                ids[event["id"]] = target
            report["events"].append({"text": event["text"], "confidence": round(event["confidence"], 3),
                                     "kind": event["kind"], "door": event["details"]["door"],
                                     "seconds": round(event["first_seen"] - start, 1), "sign": ids.get(event["id"])})
        report["ocr"] = []
        for index, sign in enumerate(signs):
            mine = [e for e in events if ids.get(e["id"]) == index]
            best = max(mine, key=lambda e: e["confidence"], default=None)
            got = best["text"] if best else ""
            errors = character_errors(sign, got)
            report["ocr"].append({"sign": sign, "recorded": got, "cer": round(errors["edits"] / max(1, errors["characters"]), 3),
                                  "exact": fold(got).replace(" ", "") == fold(sign).replace(" ", "")})
        report["storage"] = {"frames_sent": stats["frames"], "frames_stored_total": stats["stored"],
                             "frames_retained_at_end": len(rows), "door_frames": stats["door_frames"],
                             "door_frames_stored": stats["door_frames_stored"], "events": len(events),
                             "median_ingest_ms": round(statistics.median(stats["ingest_ms"]), 1),
                             "p95_ingest_ms": round(float(np.percentile(stats["ingest_ms"], 95)), 1)}
        memory = worker.memory_stats.get(sid, {})
        size = worker.db.connection.execute("SELECT coalesce(sum(octet_length(image)),0) AS b, count(*) AS n FROM frames").fetchone()
        report["storage"].update({
            "candidates": memory.get("candidates"), "saved_with_text": memory.get("saved_with_text"),
            "saved_keyframes": memory.get("saved_keyframes"), "not_saved": memory.get("not_saved"),
            "text_retries": memory.get("text_retries", 0),
            "bytes_written": memory.get("bytes_written"),
            "save_ms_median": round(statistics.median(memory["write_ms"]), 1) if memory.get("write_ms") else None,
            "save_ms_max": max(memory["write_ms"]) if memory.get("write_ms") else None,
            "image_bytes_retained": size["b"], "frames_in_db": size["n"]})
        from backend.integration import embeddings
        embedder = embeddings.shared()
        results = {"frames_lookup": 0, "events_lexical": 0, "events_hybrid": 0}
        report["questions"] = []
        anchor = None
        for asked, question, expected in QUESTIONS[language]:
            now = start + asked
            clock["now"] = now
            visible = [e for e in events if e["first_seen"] <= now]
            if expected == "list":
                # "What signs did we pass?" lists every recorded event: correct if every sign shown so far is in it.
                from backend.integration.memory import list_answer, list_intent
                shown = {i for i, t in enumerate(DOOR_TIMES) if t <= asked}
                listed = {ids.get(e["id"]) for e in visible}
                ok = list_intent(question) and shown <= listed
                outcome = {"asked_at": asked, "question": question, "expected": "list", "frames_lookup": False,
                           "events_lexical": ok, "events_hybrid": ok, "answer": list_answer(visible, language, now) if visible else "NOT RECORDED",
                           "reasons": ["list"]}
                for key in results:
                    results[key] += bool(outcome[key])
                report["questions"].append(outcome)
                continue
            vector = embedder.embed([question], "query")[0] if embedder and specific_terms(_folded_question(question)) else None
            lexical = rank_events(visible, question, now, anchor=anchor)
            hybrid = rank_events(visible, question, now, anchor=anchor, query_vector=vector)
            frames_rows = [r for r in rows if r["captured_at"] <= now]
            frame = choose(frames_rows, question, now)
            # The pre-change lookup answers from one frame's OCR text; it is correct if that frame shows the expected sign.
            frame_ok = (frame is None) if expected is None else (
                frame is not None and expected != "ambiguous" and any(
                    distinctive(signs[i]) in fold(frame.get("ocr_text", "")) for i in
                    (expected if isinstance(expected, set) else {expected})))
            outcome = {"asked_at": asked, "question": question, "expected": sorted(expected) if isinstance(expected, set) else expected,
                       "frames_lookup": frame_ok,
                       "events_lexical": correct(expected, lexical["choice"], lexical["ambiguous"], ids),
                       "events_hybrid": correct(expected, hybrid["choice"], hybrid["ambiguous"], ids),
                       "answer": (memory_answer(hybrid["choice"], language, now) if hybrid["choice"] and not hybrid["ambiguous"]
                                  else "AMBIGUOUS: " + ", ".join(e["text"] for e in [hybrid["choice"], *hybrid["alternatives"]])
                                  if hybrid["choice"] else "NOT RECORDED"),
                       "reasons": hybrid["reasons"]}
            for key in results:
                results[key] += bool(outcome[key])
            report["questions"].append(outcome)
            if hybrid["choice"] is not None and not hybrid["ambiguous"]:
                anchor = hybrid["choice"]["id"]
        report["accuracy"] = {key: f"{value}/{len(QUESTIONS[language])}" for key, value in results.items()}
        # Recorded events (OCR text, times, vectors) so ranking changes can be re-scored offline (--rerank).
        (ROOT / f"data/audit/memory-events-{language}.json").write_text(json.dumps(
            {"start": start, "ids": {str(k): v for k, v in ids.items()},
             "events": [{**{k: v for k, v in e.items() if k != "vector"},
                         "vector": None if e["vector"] is None else e["vector"].tolist()} for e in events]},
            ensure_ascii=False, default=str), encoding="utf-8")
        worker.delete(sid)
        remaining = worker.db.connection.execute("SELECT (SELECT count(*) FROM frames) AS f, (SELECT count(*) FROM wol_events) AS e").fetchone()
        report["after_stop_live"] = {"frames": remaining["f"], "events": remaining["e"]}
    finally:
        worker.close()
    return report


def rerank(language, questions=None, semantic=True):
    """Re-score the questions on the events recorded by the last full run (no OCR/models re-run)."""
    questions = questions or QUESTIONS[language]
    from backend.integration import embeddings
    saved = json.loads((ROOT / f"data/audit/memory-events-{language}.json").read_text(encoding="utf-8"))
    start, ids = saved["start"], {int(k): v for k, v in saved["ids"].items()}
    events = [{**e, "vector": None if e["vector"] is None else np.array(e["vector"], np.float32)} for e in saved["events"]]
    embedder, anchor, hits, rows = embeddings.shared(), None, 0, []
    for asked, question, expected in questions:
        now = start + asked
        visible = [e for e in events if e["first_seen"] <= now]
        vector = (embedder.embed([question], "query")[0] if semantic and embedder
                  and specific_terms(_folded_question(question)) else None)
        ranked = rank_events(visible, question, now, anchor=anchor, query_vector=vector)
        ok = correct(expected, ranked["choice"], ranked["ambiguous"], ids)
        hits += ok
        rows.append((ok, asked, question, ranked["choice"] and ranked["choice"]["text"], ranked["ambiguous"], ranked["reasons"]))
        if ranked["choice"] is not None and not ranked["ambiguous"]:
            anchor = ranked["choice"]["id"]
    return hits, rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--languages", default="en,fr,ar")
    parser.add_argument("--rerank", action="store_true", help="Re-score saved events only")
    args = parser.parse_args()
    if args.rerank:
        summary = {}
        for language in args.languages.split(","):
            for name, questions in (("tuned", QUESTIONS[language]), ("held_out", HELD_OUT[language])):
                lexical, _ = rerank(language, questions, semantic=False)
                hits, rows = rerank(language, questions)
                summary[f"{language}_{name}"] = {"hybrid": f"{hits}/{len(rows)}", "lexical": f"{lexical}/{len(rows)}"}
                print(language, name, "hybrid", f"{hits}/{len(rows)}", "lexical", f"{lexical}/{len(rows)}")
                for row in rows:
                    if not row[0]:
                        print("  MISS", row[1:])
        (ROOT / "data/audit/memory-rerank.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
        return
    admin = SessionDatabase.__new__(SessionDatabase)
    from backend.mira.database import Database
    Database.__init__(admin)
    reports = {}
    for language in args.languages.split(","):
        schema = "wol_smoke_" + uuid4().hex
        admin.connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            reports[language] = run_language(language, schema)
            print(language, reports[language]["accuracy"], reports[language]["storage"], flush=True)
            for row in reports[language]["ocr"]:
                print("  OCR", row, flush=True)
        finally:
            admin.connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
    admin.close()
    output = ROOT / "data/audit/memory-results.json"
    previous = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    previous.update(reports)
    output.write_text(json.dumps(previous, indent=1, ensure_ascii=False, default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
