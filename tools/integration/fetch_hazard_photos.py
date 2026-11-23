"""Public COCO 2017 validation photos for the hazard scenarios (bags on floors/tables, walls, doors).

Candidates are found by full-text search over the human-written COCO captions (Hugging Face
datasets-server, dataset phiyodr/coco2017), then downloaded from images.cocodataset.org into ignored
data/audit/hazards/<group>/ with sources.json (image id, captions, COCO licence id). Captions only
propose candidates: ground truth is assigned afterwards by inspection (labels.json).
(Wikimedia Commons refused automated requests without personal contact details, which were not sent.)
Run once: python -m tools.integration.fetch_hazard_photos
"""
import json
from pathlib import Path
import re
import time

import httpx

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/audit/hazards"
SEARCH = "https://datasets-server.huggingface.co/search"
GROUPS = {
    "bag_floor": ([r"\b(suitcase|luggage|backpack|bag|purse|handbag)s?\b.{0,40}\bon (the|a) floor\b",
                   r"\bfloor\b.{0,30}\b(suitcase|luggage|backpack|bag)s?\b"], ["suitcase floor", "luggage floor", "backpack floor", "bag floor"]),
    "bag_table": ([r"\b(purse|handbag|bag|backpack)s?\b.{0,30}\bon (a|the) (table|desk|counter|bed)\b"],
                  ["purse table", "bag table", "backpack desk", "handbag table"]),
    "door": ([r"\bdoor\b"], ["door hallway", "front door", "open door", "closed door", "doorway"]),
    "wall": ([r"\b(wall|hallway|corridor)\b"], ["white wall", "hallway", "corridor", "brick wall"]),
}
PER_GROUP = 14


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "sources.json"
    sources = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    with httpx.Client(timeout=60, follow_redirects=True) as client:
        for group, (patterns, queries) in GROUPS.items():
            (OUT / group).mkdir(exist_ok=True)
            taken = sum(1 for name in sources if name.startswith(group + "/"))
            for query in queries:
                if taken >= PER_GROUP:
                    break
                for _ in range(8):   # the search index may still be loading (HTTP 500 "index is loading")
                    found = client.get(SEARCH, params={"dataset": "phiyodr/coco2017", "config": "default", "split": "validation",
                                                       "query": query, "offset": 0, "length": 40}).json()
                    if "rows" in found:
                        break
                    time.sleep(20)
                for item in found.get("rows", []):
                    row = item["row"]
                    captions = " | ".join(row["captions"]).lower()
                    name = f"{group}/{row['image_id']:012d}.jpg"
                    if name in sources or not any(re.search(p, captions) for p in patterns):
                        continue
                    data = client.get(row["coco_url"]).content
                    (OUT / name).write_bytes(data)
                    sources[name] = {"image_id": row["image_id"], "coco_url": row["coco_url"], "licence_id": row["license"],
                                     "captions": row["captions"], "query": query}
                    taken += 1
                    if taken >= PER_GROUP:
                        break
            print(group, taken, flush=True)
    path.write_text(json.dumps(sources, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
