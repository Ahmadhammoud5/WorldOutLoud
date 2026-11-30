"""Fetch a few openly licensed REAL photos from Wikimedia Commons for local evaluation (never committed).

Used for the white-wall / plain-surface and bottle-label evaluations (2026-11-23): plain walls, ceilings,
blank paper, doors, textured walls and product labels photographed by people with real cameras. Only files
whose licence is CC0, public domain, CC BY or CC BY-SA are kept; the source page and licence of each file
are written to sources.json beside the images. No model is downloaded.

Usage: python -m tools.integration.fetch_commons_samples [--per-query 8] [--out data/audit/real-surfaces]
"""
import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://commons.wikimedia.org/w/api.php"
AGENT = "WorldOutLoud-evaluation/1.0 (university accessibility research; local evaluation only)"
QUERIES = {
    "plain_wall": ["plain white wall", "white painted wall interior", "blank white wall room"],
    "ceiling": ["white ceiling interior", "plain ceiling room"],
    "paper": ["blank sheet of white paper", "white paper sheet"],
    "door_closed": ["white door closed interior", "closed white door"],
    "textured_wall": ["brick wall interior", "tiled wall bathroom"],
    "bottle_label": ["mineral water bottle label", "water bottle label close-up", "bottle label text"],
}
# Face-privacy false positives (2026-11-26 phone report: animals, drawings, logos and circles were blurred).
# Photos showing a person are excluded by evaluate_face_negatives (detector + inspection), not here.
FACE_NEGATIVE_QUERIES = {
    "dog": ["dog portrait close-up", "dog face"],
    "cat": ["cat face close-up", "cat portrait"],
    "animal_drawing": ["cartoon animal drawing", "animal face illustration"],
    "logo": ["company logo sign", "round logo emblem"],
    "smiley": ["smiley face icon", "emoji yellow face"],
    "round_sign": ["round road sign", "circle symbol sign"],
    # 2026-11-27 phone report: an electric fan was blurred (the existing negatives are ceiling fans).
    "electric_fan": ["electric desk fan", "standing electric fan", "table fan front view", "oscillating fan"],
}
# Visual (image-embedding) retrieval evaluation (2026-11-28): pairs that differ in colour, state or
# arrangement, objects that YOLO's COCO classes do not cover, and multi-object scenes. Labels are
# checked by eye afterwards (tools/integration/evaluate_visual_retrieval.py keeps the expected results).
VISUAL_QUERIES = {
    "red_chair": ["red chair", "red armchair"],
    "blue_chair": ["blue chair", "blue armchair"],
    "wooden_chair": ["wooden chair", "wooden dining chair"],
    "white_car": ["white car parked", "white car street"],
    "black_car": ["black car parked", "black car street"],
    "open_door": ["open door interior", "door ajar room"],
    "closed_door": ["closed wooden door", "closed door hallway"],
    "bottle_on_table": ["bottle on table", "water bottle on a table"],
    "empty_table": ["empty wooden table", "empty table room"],
    "fire_extinguisher": ["fire extinguisher on wall", "fire extinguisher"],
    "trash_bin": ["trash can street", "rubbish bin"],
    "potted_plant": ["potted plant indoor", "houseplant pot"],
    "laptop_and_cup": ["laptop and coffee cup on desk", "laptop coffee mug desk"],
    "bicycle": ["bicycle parked", "bicycle against wall"],
}
FREE = ("cc0", "public domain", "pd", "cc by", "cc-by")


def get(params):
    url = API + "?" + urllib.parse.urlencode({**params, "format": "json"})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=30) as reply:
        return json.load(reply)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-query", type=int, default=8)
    parser.add_argument("--out", default="data/audit/real-surfaces")
    parser.add_argument("--set", choices=("surfaces", "face-negatives", "visual-retrieval"), default="surfaces")
    parser.add_argument("--only", nargs="*", help="fetch only these categories of the set")
    args = parser.parse_args()
    out = Path(args.out)
    sources_path = out / "sources.json"
    sources = json.loads(sources_path.read_text(encoding="utf-8")) if sources_path.exists() else {}
    sets = {"surfaces": QUERIES, "face-negatives": FACE_NEGATIVE_QUERIES, "visual-retrieval": VISUAL_QUERIES}
    for category, queries in sets[args.set].items():
        if args.only and category not in args.only:
            continue
        folder = out / category
        folder.mkdir(parents=True, exist_ok=True)
        for query in queries:
            found = get({"action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap",
                         "gsrnamespace": 6, "gsrlimit": args.per_query * 2, "prop": "imageinfo",
                         "iiprop": "url|extmetadata|mime", "iiurlwidth": 960})
            kept = 0
            for page in (found.get("query") or {}).get("pages", {}).values():
                info = (page.get("imageinfo") or [{}])[0]
                licence = ((info.get("extmetadata") or {}).get("LicenseShortName") or {}).get("value", "")
                if info.get("mime") not in ("image/jpeg", "image/png") or not licence.lower().startswith(FREE):
                    continue
                name = f"{category}/{page['pageid']}.jpg"
                if name not in sources:
                    request = urllib.request.Request(info.get("thumburl") or info["url"], headers={"User-Agent": AGENT})
                    for attempt in range(4):   # Commons rate-limits thumbnail bursts (HTTP 429): back off
                        try:
                            with urllib.request.urlopen(request, timeout=60) as reply:
                                (out / name).write_bytes(reply.read())
                            break
                        except urllib.error.HTTPError as error:
                            if error.code != 429 or attempt == 3:
                                raise
                            time.sleep(15 * (attempt + 1))
                    sources[name] = {"query": query, "title": page.get("title"), "licence": licence,
                                     "source": info.get("descriptionurl")}
                    sources_path.write_text(json.dumps(sources, indent=1, ensure_ascii=False), encoding="utf-8")
                    time.sleep(12)
                kept += 1
                if kept >= args.per_query:
                    break
            print(f"{category}: {query!r} -> {kept}")
    sources_path.write_text(json.dumps(sources, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
