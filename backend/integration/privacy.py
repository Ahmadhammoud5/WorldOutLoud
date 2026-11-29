"""Face privacy: obscure faces before a frame is kept, shown, searched or sent to the VLM.

Every live frame is redacted on the integration worker immediately after JPEG
decoding. Only redacted pixels are stored in PostgreSQL, kept as the latest /
current frame, returned by frame APIs, shown in the dashboard preview, read by
OCR or passed to Qwen. The raw decoded array is used in memory only for the
same frame's obstacle detection and is then discarded. Raw pixels therefore
still exist in: the camera client, the TLS upload to this local server, and
the request/decoded buffers in this process for the few milliseconds before
redaction (docs/evaluation/PRIVACY.md).

Two detectors are combined (measured choice, docs/evaluation/PRIVACY.md):

* OpenCV YuNet 2023mar (MIT, 0.23 MB) finds frontal and moderately turned faces.
* YOLO26n-pose (the same family/licence as the existing detector) gives head
  keypoints (nose, eyes, ears) for profiles, partly hidden and blurred faces,
  and is also used to verify that a detected "person" has a body structure.

Masks are an irreversible privacy blur (``blur_regions``), not a cosmetic filter:
every masked box is replaced by a smooth upscale of at most BLUR_CELLS x
BLUR_CELLS colour averages of itself, so no facial detail survives in the box
(a face becomes ~4 averages across). A soft edge fades out only OUTSIDE the box.
If blurring a region fails, that region is filled solid (MASK_COLOUR) instead.
No recognition, identification or face embeddings: only box positions are
computed and nothing about the face is stored. Fail closed: any detector error
raises ``PrivacyError`` and the caller must not persist or expose that frame.

A successful call does NOT guarantee that every face was found (tiny, heavily
occluded or extreme faces can be missed); measured miss rates are documented.
"""
from dataclasses import dataclass, field
import math
from pathlib import Path
import time

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
YUNET_PATH = ROOT / "models" / "privacy" / "face_detection_yunet_2023mar.onnx"
POSE_PATH = ROOT / "models" / "detection" / "yolo26n-pose.pt"

FACE_STRONG = 0.6         # a YuNet score this high is masked on its own; weaker needs a person
FACE_SMALL = 96            # px (mask height incl. margin): weaker detections smaller than this are always masked
FACE_SCORE = 0.3          # YuNet threshold: 0.3 + pose masked 96.6% vs 94.9% at 0.5 of >=32 px WIDER faces (docs/evaluation/PRIVACY.md)
FACE_MARGIN = 0.25        # each side of a YuNet box is widened by this fraction of its size
YUNET_MAX_SIDE = 960      # analysis size: at webcam scale 94.8% vs 94.9% (1280) of >=32 px faces, ~40% less YuNet time
POSE_CONFIDENCE = 0.2     # pose person boxes considered for head masking (privacy errs toward masking)
KEYPOINT_CONFIDENCE = 0.3
HEAD_SCALE = 2.4          # head box side relative to the spread of visible head keypoints
SMALL_PERSON = 100        # px: below this height head keypoints are unreliable -> mask the head band
MASK_COLOUR = (110, 110, 110)   # safe fallback fill when a region cannot be blurred
# Privacy blur (2026-11-26, replaces solid grey boxes; docs/evaluation/PRIVACY.md §10). The box is reduced to at most
# BLUR_CELLS colour averages across its longer side, then smoothly upscaled: a face (the inner ~2/3 of a YuNet box
# after its 25% margins) keeps fewer than 3 averages across, and no deblurring can restore detail that is not in
# the averages. Measured (tools/integration/evaluate_face_blur.py, 300 WIDER images, 4,398 masked regions): YuNet at
# 0.3 still "found a face" inside 17.5% of regions with 6 cells, 13.1% with 5, 8.8% with 4 and 5.6% with 3 (a
# skin-coloured blob, not identity); 4 keeps a natural look. BLUR_FEATHER: width of the fade outside the box.
BLUR_CELLS = 4
# 2026-11-27: 0.15 made each blur ~1.7x the area of the old grey square (a face mask spilled onto a fan beside it);
# the box itself is always fully replaced, only the soft edge outside it is narrower now.
BLUR_FEATHER = 0.05
PERSON_HINT = 0.2         # a detector "person" at this confidence triggers the pose pass
# A pose-model person with no detector person overlapping it is kept (head mask, face corroboration) only from this
# confidence (docs/evaluation/PRIVACY.md §12). None: every pose person >= POSE_CONFIDENCE, the previous behaviour.
POSE_ALONE = 0.4
# A "face" lying inside a confidently detected face-free object (a clock dial, a pizza, a sink) with no
# person evidence around it is that object (docs/evaluation/PRIVACY.md §9). Screens (tv, laptop, cell phone) can show
# real faces and people sit or ride in furniture and vehicles, so those classes never veto a face.
# Measured 2026-11-22 (1,200 WIDER images, 135 object photos): false regions 58 -> 52, images with a false
# mask 30 -> 28, no real face lost in any size/pose/occlusion group (0.35 gave identical results).
OBJECT_VETO_CONFIDENCE = 0.5    # None disables the rule
OBJECT_VETO_CONTAINMENT = 0.7   # share of the face box inside the object box
OBJECT_VETO_CLASSES = frozenset({
    'clock', 'pizza', 'donut', 'cake', 'bowl', 'cup', 'wine glass', 'bottle', 'vase', 'sports ball', 'frisbee',
    'oven', 'microwave', 'toaster', 'sink', 'toilet', 'refrigerator', 'stop sign', 'traffic light', 'parking meter',
    'fire hydrant', 'orange', 'apple', 'banana', 'broccoli', 'carrot', 'sandwich', 'hot dog'}) | frozenset({
    # Animals (2026-11-26 phone report: dog/cat faces and animal pictures were blurred). Same rule: only an
    # uncorroborated face (no person box / head keypoints around it) inside the animal is that animal. Only animals a
    # person does not ride or stand within: with horse/cow/elephant too, 2 real faces of 4,372 (riders) were lost.
    'dog', 'cat', 'bird', 'teddy bear'})
ANIMALS = frozenset({'dog', 'cat', 'bird', 'teddy bear'})
# A weak (< FACE_STRONG), small YuNet "face" with no person evidence: masked only from this score. Below it, on object
# photos, they were mostly round things, logos and drawings (docs/evaluation/PRIVACY.md §11). 0.3 = previous behaviour.
SMALL_WEAK_SCORE = 0.3


class PrivacyError(RuntimeError):
    """Privacy processing failed: the frame must not be stored or exposed."""


@dataclass
class Pose:
    box: tuple            # pixel xyxy
    confidence: float
    keypoints: np.ndarray  # (17, 3) x, y, confidence


@dataclass
class Redaction:
    image: np.ndarray      # redacted copy (the input array is never modified)
    regions: list          # [(x1, y1, x2, y2, source)] pixel boxes that were masked
    poses: list = field(default_factory=list)
    faces: int = 0
    heads: int = 0
    bands: int = 0
    milliseconds: float = 0.0
    pose_ran: bool = False
    # Every proposed face mask: (pixel box, source, score or None, kept). Positions only, no pixels.
    candidates: list = field(default_factory=list)
    # Why each masked region exists, parallel to ``regions``: (score or None, reason).
    reasons: list = field(default_factory=list)

    def summary(self, width, height):
        """JSON-safe description for responses/diagnostics: positions only, never pixels."""
        return {"status": "redacted", "method": "yunet+pose", "regions": len(self.regions),
                "faces": self.faces, "pose_heads": self.heads, "small_person_bands": self.bands,
                "pose_ran": self.pose_ran, "milliseconds": round(self.milliseconds, 1),
                "boxes": [[round(x1 / width, 3), round(y1 / height, 3), round(x2 / width, 3), round(y2 / height, 3)]
                          for x1, y1, x2, y2, _ in self.regions[:12]],
                # Diagnostics: where each proposed mask came from and whether it was used.
                "candidates": [{"source": source, "score": None if score is None else round(score, 2), "kept": kept,
                                "box": [round(box[0] / width, 3), round(box[1] / height, 3),
                                        round(box[2] / width, 3), round(box[3] / height, 3)]}
                               for box, source, score, kept in self.candidates[:16]],
                # Per mask (same order as "boxes"): detector, score and why it was accepted.
                "masks": [{"source": region[4], "score": None if i >= len(self.reasons) or self.reasons[i][0] is None
                           else round(self.reasons[i][0], 2),
                           "reason": self.reasons[i][1] if i < len(self.reasons) else None}
                          for i, region in enumerate(self.regions[:12])]}


def clip_box(box, width, height):
    x1, y1, x2, y2 = box
    return (max(0, int(math.floor(x1))), max(0, int(math.floor(y1))),
            min(width, int(math.ceil(x2))), min(height, int(math.ceil(y2))))


def head_box(pose, width, height):
    """Square head region from visible head keypoints, or None if no head is visible."""
    points = pose.keypoints
    head = points[:5][points[:5, 2] >= KEYPOINT_CONFIDENCE]
    if len(head) == 0:
        return None
    cx, cy = float(head[:, 0].mean()), float(head[:, 1].mean())
    spread = float(np.max(np.ptp(head[:, :2], axis=0))) if len(head) > 1 else 0.0
    shoulders = points[5:7][points[5:7, 2] >= KEYPOINT_CONFIDENCE]
    shoulder = float(abs(shoulders[0, 0] - shoulders[1, 0])) if len(shoulders) == 2 else 0.0
    bw, bh = pose.box[2] - pose.box[0], pose.box[3] - pose.box[1]
    side = max(spread * HEAD_SCALE, shoulder * 0.8, min(bw, bh) * 0.18, 12.0)
    # Keypoints cluster around the eyes/nose; the face extends further down to the chin.
    return clip_box((cx - side / 2, cy - side * 0.55, cx + side / 2, cy + side * 0.6), width, height)


def select_faces(found, poses, person_boxes, width, height, objects=()):
    """Face boxes to mask. ``found``: YuNet [(box, score)] or plain boxes (score 1).

    A score >= FACE_STRONG is masked on its own. A weaker detection (FACE_SCORE..FACE_STRONG),
    which on hard negatives was mostly sockets, plates, pizza, clocks and manholes, is masked
    only when a person corroborates it: its centre lies in the upper part of a pose or detector
    person box, or near pose head keypoints. Measured: docs/evaluation/PRIVACY.md (precision section).
    ``objects``: (pixel box, label, confidence) of every detector object on this frame. With
    OBJECT_VETO_CONFIDENCE set, an uncorroborated detection inside a face-free object is rejected.
    """
    people = [pose.box for pose in poses] + [box for box, confidence in person_boxes if confidence >= PERSON_HINT]
    heads = [pose.keypoints[:5][pose.keypoints[:5, 2] >= KEYPOINT_CONFIDENCE][:, :2] for pose in poses]
    veto_boxes = [] if OBJECT_VETO_CONFIDENCE is None else [
        box for box, label, confidence in objects if label in OBJECT_VETO_CLASSES and confidence >= OBJECT_VETO_CONFIDENCE]
    kept = []
    for item in found:
        box, score = (item, 1.0) if len(item) == 4 else item
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        side = max(box[2] - box[0], box[3] - box[1])
        in_person = any(x1 - side * 0.3 <= cx <= x2 + side * 0.3 and y1 - side <= cy <= y1 + 0.6 * (y2 - y1) + side * 0.3
                        for x1, y1, x2, y2 in people)
        near_head = any(len(points) and float(np.min(np.hypot(points[:, 0] - cx, points[:, 1] - cy))) <= side
                        for points in heads)
        if not (in_person or near_head) and any(_contained(box, other) >= OBJECT_VETO_CONTAINMENT for other in veto_boxes):
            continue  # the "face" is part of a detected clock/pizza/sink... and no person is there
        small = box[3] - box[1] < FACE_SMALL and score >= SMALL_WEAK_SCORE
        if score >= FACE_STRONG or small or in_person or near_head:
            # Strong, or small: small weak detections are mostly real faces in crowds without a
            # detectable body (masking them costs little area); large weak ones need a person.
            kept.append(box)
    return kept


def face_reason(box, score):
    """(score, why select_faces kept this YuNet box) for diagnostics."""
    if score is None or score >= FACE_STRONG:
        return score, "strong face score"
    if box[3] - box[1] < FACE_SMALL:
        return score, "small weak face (always masked)"
    return score, "weak face corroborated by a person"


def plausible_head(pose):
    """Head keypoints backed by face/body structure: >= 2 confident facial points, or a facial
    point plus a shoulder. Pose "heads" on objects were measured to have a single stray point."""
    points = pose.keypoints
    face = int((points[:5, 2] >= KEYPOINT_CONFIDENCE).sum())
    shoulders = int((points[5:7, 2] >= KEYPOINT_CONFIDENCE).sum())
    return face >= 2 or (face >= 1 and shoulders >= 1)


def head_band(box, width, height):
    """Top part of a small person box, where the head is (keypoints are unreliable there)."""
    x1, y1, x2, y2 = box
    band = min((y2 - y1) * 0.35, (x2 - x1) * 1.1)
    pad = (x2 - x1) * 0.1
    return clip_box((x1 - pad, y1 - band * 0.1, x2 + pad, y1 + band), width, height)


class FaceRedactor:
    name = "yunet-2023mar+yolo26n-pose"

    def __init__(self, yunet_path=YUNET_PATH, pose_path=POSE_PATH, pose_model=None):
        if not Path(yunet_path).is_file():
            raise ValueError("Provision models/privacy/face_detection_yunet_2023mar.onnx before enabling face privacy")
        self.yunet = cv2.FaceDetectorYN.create(str(yunet_path), "", (320, 320), FACE_SCORE, 0.3, 5000)
        self.pose = pose_model
        if self.pose is None and pose_path is not None:
            if not Path(pose_path).is_file():
                raise ValueError("Provision models/detection/yolo26n-pose.pt before enabling face privacy")
            from ultralytics import YOLO
            self.pose = YOLO(str(pose_path))

    def faces(self, bgr):
        """Scored YuNet faces [(pixel box, score)]; which ones are masked is decided by select_faces."""
        return self.scored_faces(bgr)

    def scored_faces(self, bgr):
        height, width = bgr.shape[:2]
        scale = min(1.0, YUNET_MAX_SIDE / max(width, height))
        image = bgr if scale == 1.0 else cv2.resize(bgr, (round(width * scale), round(height * scale)),
                                                    interpolation=cv2.INTER_AREA)
        self.yunet.setInputSize((image.shape[1], image.shape[0]))
        _, found = self.yunet.detect(image)
        boxes = []
        for row in (found if found is not None else []):
            x, y, w, h = (float(v) / scale for v in row[:4])
            boxes.append((clip_box((x - w * FACE_MARGIN, y - h * FACE_MARGIN * 1.2,
                                    x + w * (1 + FACE_MARGIN), y + h * (1 + FACE_MARGIN)), width, height), float(row[-1])))
        return boxes

    def poses(self, bgr):
        result = self.pose.predict(bgr, conf=POSE_CONFIDENCE, device="cpu", verbose=False)[0]
        if result.keypoints is None or len(result.boxes) == 0:
            return []
        points = result.keypoints.data.cpu().numpy()
        return [Pose(tuple(float(v) for v in box.xyxy[0].tolist()), float(box.conf.item()), points[index])
                for index, box in enumerate(result.boxes)]

    def redact(self, bgr, person_boxes=(), faces=None, poses=None, objects=()):
        """Return a redacted copy. ``person_boxes``: (pixel box, confidence) from the obstacle detector.

        The pose pass runs on EVERY frame: gating it on the obstacle detector's person boxes
        (>= 0.25) missed a large profile face in the end-to-end run (docs/evaluation/PRIVACY.md). A pose
        head box is skipped when a YuNet face already covers that head (tighter mask, so a sign
        next to the face stays readable). Raises PrivacyError on any failure. ``faces``/``poses``
        may be computed beforehand (in parallel with object detection); that changes nothing
        about what is masked.
        """
        started = time.perf_counter()
        try:
            height, width = bgr.shape[:2]
            found = self.faces(bgr) if faces is None else faces
            heads, bands = 0, 0
            pose_ran = self.pose is not None
            if pose_ran and poses is None:
                poses = self.poses(bgr)
            poses = [pose for pose in (poses or []) if pose.confidence >= POSE_CONFIDENCE]
            if POSE_ALONE is not None:
                # A pose "person" the obstacle detector does not see is human evidence only when the pose model is
                # fairly sure (2026-11-27: fans, shaken or farther away, became low-confidence pose people).
                seen = [box for box, confidence in person_boxes if confidence >= PERSON_HINT]
                poses = [pose for pose in poses if pose.confidence >= POSE_ALONE
                         or any(_overlap(pose.box, box) >= 0.5 for box in seen)]
            regions = [(*box, "face") for box in select_faces(found, poses, person_boxes, width, height, objects)]
            kept_boxes = {tuple(r[:4]) for r in regions}
            candidates, scores = [], {}
            for item in found:
                box, score = (item, None) if len(item) == 4 else item
                candidates.append((box, "yunet", score, tuple(box) in kept_boxes))
                scores[tuple(box)] = score
            reasons = [face_reason(r[:4], scores.get(tuple(r[:4]))) for r in regions]
            if pose_ran:
                animals = [] if OBJECT_VETO_CONFIDENCE is None else [
                    b for b, label, confidence in objects if label in ANIMALS and confidence >= OBJECT_VETO_CONFIDENCE]
                people = [b for b, confidence in person_boxes if confidence >= PERSON_HINT]
                for pose in poses:
                    box = head_box(pose, width, height)
                    if (box is not None and any(_contained(pose.box, a) >= OBJECT_VETO_CONTAINMENT for a in animals)
                            and not any(_overlap(pose.box, p) >= 0.5 for p in people)):
                        # The pose model's "person" lies on a detected animal and the detector sees no person
                        # there: a dog's or cat's head, not a human face.
                        candidates.append((box, "pose_head_on_animal", pose.confidence, False))
                        continue
                    if box is not None and not plausible_head(pose):
                        candidates.append((box, "pose_head", pose.confidence, False))
                        continue  # keypoints on an object (socket, wheel): no head evidence
                    if box is not None:
                        candidates.append((box, "pose_head", pose.confidence, True))
                    if box is not None and any(_overlap(face[:4], box) >= 0.6 and _inside_points(face[:4], pose)
                                               for face in regions if face[4] == "face"):
                        continue  # this head's face is already masked by YuNet's tighter box
                    if box is not None:
                        regions.append((*box, "pose_head")); heads += 1
                        reasons.append((pose.confidence, "head keypoints of a pose person"))
                    elif pose.box[3] - pose.box[1] < SMALL_PERSON:
                        regions.append((*head_band(pose.box, width, height), "small_person")); bands += 1
                        reasons.append((pose.confidence, "small pose person: head band"))
            # Small people the pose model missed: mask their head band too.
            for box, confidence in person_boxes:
                if confidence >= PERSON_HINT and box[3] - box[1] < SMALL_PERSON and not any(_overlap(box, p.box) > 0.5 for p in poses):
                    regions.append((*head_band(box, width, height), "small_person")); bands += 1
                    reasons.append((confidence, "small detector person: head band"))
            output = bgr.copy()
            blur_regions(output, [region[:4] for region in regions])
            return Redaction(output, regions, poses, sum(r[4] == "face" for r in regions), heads, bands,
                             (time.perf_counter() - started) * 1000, pose_ran, candidates, reasons)
        except PrivacyError:
            raise
        except Exception as exc:  # any model/runtime failure: fail closed, type only
            raise PrivacyError(type(exc).__name__) from None


def blur_regions(image, boxes, cells=BLUR_CELLS, feather=BLUR_FEATHER):
    """Irreversibly blur each pixel box (x1, y1, x2, y2) of ``image`` in place; returns the number blurred.

    Inside a box only a smooth function of at most ``cells`` x ``cells`` area averages remains (taken from the
    box and its fade band), so the original detail cannot be recovered. Outside the box the blur fades to the
    original over ``feather`` x the box's longer side, so there is no hard rectangular edge, while the box itself
    is always fully replaced. Boxes are processed in order on the already blurred image, so an overlapping smaller
    box never re-exposes finer detail of a larger one. A box that cannot be blurred is filled with MASK_COLOUR."""
    height, width = image.shape[:2]
    blurred = 0
    for box in boxes:
        x1, y1, x2, y2 = (int(v) for v in box)
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(width, x2), min(height, y2)
        if x2 <= x1 or y2 <= y1:
            continue
        try:
            side = max(x2 - x1, y2 - y1)
            pad = max(2, int(round(side * feather)))
            X1, Y1, X2, Y2 = max(0, x1 - pad), max(0, y1 - pad), min(width, x2 + pad), min(height, y2 + pad)
            roi = image[Y1:Y2, X1:X2]
            cell = side / cells
            cw, ch = max(1, round((X2 - X1) / cell)), max(1, round((Y2 - Y1) / cell))
            small = cv2.resize(roi, (cw, ch), interpolation=cv2.INTER_AREA)   # the only information kept
            # Smooth at 8 px per cell, then one upscale: same look as a full-size Gaussian, at a tiny cost
            # (a full-resolution Gaussian per region was measured at up to 6 s on crowd photos).
            mid = cv2.resize(small, (cw * 8, ch * 8), interpolation=cv2.INTER_LINEAR)
            mid = cv2.GaussianBlur(mid, (0, 0), 5.0, borderType=cv2.BORDER_REPLICATE)
            smooth = cv2.resize(mid, (X2 - X1, Y2 - Y1), interpolation=cv2.INTER_LINEAR)
            # Fade by distance OUTSIDE the box (0 inside): rounded corners, smoothstep from 1 to 0 over ``pad``.
            xs = np.arange(X1, X2, dtype=np.float32)[None, :] + 0.5
            ys = np.arange(Y1, Y2, dtype=np.float32)[:, None] + 0.5
            dx = np.maximum(np.maximum(x1 - xs, xs - x2), 0)
            dy = np.maximum(np.maximum(y1 - ys, ys - y2), 0)
            t = np.clip(np.sqrt(dx * dx + dy * dy) / pad, 0, 1)
            alpha = (1 - t * t * (3 - 2 * t))[..., None]
            mixed = smooth.astype(np.float32) * alpha + roi.astype(np.float32) * (1 - alpha)
            image[Y1:Y2, X1:X2] = np.clip(mixed + 0.5, 0, 255).astype(np.uint8)
            image[y1:y2, x1:x2] = smooth[y1 - Y1:y2 - Y1, x1 - X1:x2 - X1]   # the box: no original pixel survives
            blurred += 1
        except Exception:   # safe fallback: never leave a region unprotected
            image[y1:y2, x1:x2] = MASK_COLOUR
    return blurred


def _inside_points(box, pose):
    """All visible eye/nose keypoints of this pose lie inside the face box."""
    points = pose.keypoints[:3][pose.keypoints[:3, 2] >= KEYPOINT_CONFIDENCE]
    return len(points) > 0 and all(box[0] <= x <= box[2] and box[1] <= y <= box[3] for x, y, _ in points)


def _contained(inner, outer):
    """Share of the ``inner`` box's area that lies inside ``outer``."""
    ix = max(0.0, min(inner[2], outer[2]) - max(inner[0], outer[0]))
    iy = max(0.0, min(inner[3], outer[3]) - max(inner[1], outer[1]))
    area = (inner[2] - inner[0]) * (inner[3] - inner[1])
    return ix * iy / area if area > 0 else 0.0


def _overlap(a, b):
    """Intersection over the smaller box."""
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / smaller if smaller > 0 else 0.0


def encode_jpeg(bgr, quality=85):
    """Re-encode redacted pixels (this also drops any EXIF/GPS metadata of the upload)."""
    ok, encoded = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise PrivacyError("JPEG encoding failed")
    return encoded.tobytes()
