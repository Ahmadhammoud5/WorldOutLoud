"""Privacy test video (Y4M, 1280x720, 5 fps) from WIDER FACE val with known face boxes.

Segments (3 s each, static): large frontal faces, crowds, profile/atypical pose,
heavy occlusion, extreme lighting, small faces, and a large face next to a
rendered door sign (OCR must still read the sign). Ground truth (face boxes in
video pixels, WIDER attributes) is written next to the video. Ignored outputs:
data/audit/video/privacy-faces.y4m and .json. Public benchmark images, local only.
"""
import json
from pathlib import Path

import cv2
import numpy as np

from tools.integration.evaluate_arabic_ocr import render
from tools.integration.evaluate_privacy import WIDER, annotations

ROOT = Path(__file__).resolve().parents[2]
W, H, FPS, SECONDS = 1280, 720, 5, 3
SIGN = "ROOM 204 COMPUTER LAB"


def letterbox(image, faces):
    h, w = image.shape[:2]
    scale = min(W / w, H / h)
    nw, nh = int(w * scale), int(h * scale)
    canvas = np.full((H, W, 3), 40, np.uint8)
    x0, y0 = (W - nw) // 2, (H - nh) // 2
    canvas[y0:y0 + nh, x0:x0 + nw] = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_AREA)
    boxes = [{"box": [round(x0 + f["box"][0] * scale), round(y0 + f["box"][1] * scale),
                      round(x0 + f["box"][2] * scale), round(y0 + f["box"][3] * scale)],
              "pose": f["pose"], "occl": f["occl"], "illum": f["illum"], "blur": f["blur"]} for f in faces]
    return canvas, boxes


def pick(items, test, count):
    chosen = []
    for name, faces in items:
        if faces and test(faces) and len(chosen) < count:
            chosen.append((name, faces))
    return chosen


def main():
    items = sorted(annotations())
    big = lambda f: f["h"] >= 60
    plan = [("frontal", pick(items, lambda fs: 1 <= len(fs) <= 3 and all(big(f) and f["pose"] == 0 and f["occl"] == 0 for f in fs), 3)),
            ("crowd", pick(items, lambda fs: sum(f["h"] >= 32 for f in fs) >= 6, 2)),
            ("profile", pick(items, lambda fs: any(f["h"] >= 50 and f["pose"] == 1 for f in fs) and len(fs) <= 4, 2)),
            ("occluded", pick(items, lambda fs: any(f["h"] >= 50 and f["occl"] == 2 for f in fs) and len(fs) <= 4, 2)),
            ("lighting", pick(items, lambda fs: any(f["h"] >= 50 and f["illum"] == 1 for f in fs) and len(fs) <= 4, 1)),
            ("small", pick(items, lambda fs: len(fs) >= 5 and all(16 <= f["h"] < 40 for f in fs), 1))]
    segments, frames = [], []
    for category, chosen in plan:
        for name, faces in chosen:
            canvas, boxes = letterbox(cv2.imread(str(WIDER / "WIDER_val/images" / name)), faces)
            segments.append({"category": category, "source": name, "faces": boxes, "sign": None})
            frames.append(canvas)
    # A large face next to a readable door sign: the face must be masked, the sign must stay readable.
    name, faces = pick(items, lambda fs: len(fs) == 1 and fs[0]["h"] >= 90 and fs[0]["pose"] == 0, 1)[0]
    canvas, boxes = letterbox(cv2.imread(str(WIDER / "WIDER_val/images" / name)), faces)
    sign = render([SIGN])[0]
    face = boxes[0]["box"]
    sw = 420; sh = int(sign.shape[0] * sw / sign.shape[1])
    x = face[2] + 30 if face[2] + 30 + sw < W else max(0, face[0] - 30 - sw)
    y = max(0, min(H - sh, face[1]))
    canvas[y:y + sh, x:x + sw] = cv2.resize(sign, (sw, sh), interpolation=cv2.INTER_AREA)
    segments.append({"category": "face_next_to_sign", "source": name, "faces": boxes, "sign": SIGN})
    frames.append(canvas)
    destination = ROOT / "data/audit/video/privacy-faces.y4m"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("wb") as out:
        out.write(f"YUV4MPEG2 W{W} H{H} F{FPS}:1 Ip A1:1 C420jpeg\n".encode())
        for canvas in frames:
            yuv = cv2.cvtColor(canvas, cv2.COLOR_BGR2YUV_I420).tobytes()
            for _ in range(FPS * SECONDS):
                out.write(b"FRAME\n" + yuv)
    thumbs = [cv2.resize(cv2.cvtColor(c, cv2.COLOR_BGR2GRAY), (64, 36)).astype(np.float32).tolist() for c in frames]
    (destination.with_suffix(".json")).write_text(json.dumps({"fps": FPS, "seconds_per_segment": SECONDS,
                                                               "segments": segments, "thumbs": thumbs}), encoding="utf-8")
    print(len(segments), "segments,", sum(len(s["faces"]) for s in segments), "annotated faces ->", destination)


if __name__ == "__main__":
    main()
