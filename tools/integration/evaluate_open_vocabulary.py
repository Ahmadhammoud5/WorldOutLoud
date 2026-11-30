"""Does open-vocabulary YOLOE-26n (prompt-free) find doors, stairs and boxes on real photos?

Material: openly licensed Wikimedia Commons photos (CC0 / CC BY / CC BY-SA / public
domain; sources and licences in ignored data/audit/commons/sources.json). Image-level
labels were assigned by visual inspection of contact sheets (coarse: "a door is
prominent", "no door at all", "stairs", "corridor without stairs"); they are not
box annotations. Results: data/audit/open-vocabulary-results.json (ignored).
"""
import json
import os
from pathlib import Path
import statistics
import time

os.environ.setdefault("YOLO_OFFLINE", "1")
os.environ.setdefault("YOLO_CONFIG_DIR", "data/runtime/ultralytics")

import cv2  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LABELS = {
    "door": ["005", "010", "014", "015", "019", "023", "043", "058", "075", "077", "078", "081", "083", "092", "103",
             "119", "122", "124", "129", "130"],
    "no_door": ["004", "008", "031", "047", "088", "089", "114", "121", "135", "148", "149", "165"],
    "stairs": ["138", "139", "141", "142", "143", "144", "145", "146", "147", "151", "152", "153", "154", "160", "161",
               "162", "163"],
    "no_stairs": ["012", "024", "085", "096", "097", "100", "101", "123", "132", "133"],
    "boxes": ["166", "167", "168"],
}
GROUPS = {"door": {"door", "doorway", "glass door", "screen door", "elevator door", "bathroom door", "garage door", "shower door"},
          "stairs": {"stair", "stairs", "staircase", "stairwell", "step", "steps", "escalator", "stair rail"},
          "boxes": {"box", "cardboard box", "carton", "crate", "package", "storage box", "shipping box"}}


def main():
    from ultralytics import YOLO
    model = YOLO(str(ROOT / "models/detection/yoloe-26n-seg-pf.pt"))
    report, times = {}, []
    for confidence in (0.25, 0.4):
        rows = {}
        for group, names in LABELS.items():
            for name in names:
                image = cv2.imread(str(ROOT / f"data/audit/commons/images/{name}.jpg"))
                started = time.perf_counter()
                result = model.predict(image, conf=confidence, device="cpu", verbose=False)[0]
                times.append((time.perf_counter() - started) * 1000)
                found = {result.names[int(c)].lower() for c in result.boxes.cls}
                rows[name] = {"label": group, **{g: bool(found & members) for g, members in GROUPS.items()}}
        def rate(group, target):
            names = LABELS[group]
            return f"{sum(rows[n][target] for n in names)}/{len(names)}"
        report[f"conf_{confidence}"] = {
            "door_found_on_door_photos": rate("door", "door"), "door_found_on_no_door_photos": rate("no_door", "door"),
            "stairs_found_on_stairs_photos": rate("stairs", "stairs"),
            "stairs_found_on_corridors_without_stairs": rate("no_stairs", "stairs"),
            "boxes_found_on_box_photos": rate("boxes", "boxes"), "images": rows}
        print(confidence, {k: v for k, v in report[f"conf_{confidence}"].items() if k != "images"})
    report["median_ms"] = round(statistics.median(times), 1)
    (ROOT / "data/audit/open-vocabulary-results.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print("median ms", report["median_ms"])


if __name__ == "__main__":
    main()
