"""Proactive obstacle awareness from live YOLO detections (no VLM in the loop).

Integration-only, per session, executed on the serialized worker for every
quality-checked live frame (~30 ms YOLO26n CPU at 1280x720 on the target laptop).
Design, thresholds and measurements: docs/OBSTACLE_AWARENESS.md.

What it can and cannot say:
* It reports *observed* obstacle-like COCO objects in the central/lower part of
  the image, confirmed in >=2 of the last 3 usable frames of this stream.
* "Ahead" only when the user declared the camera faces the walking direction;
  otherwise positions are relative to the camera view.
* A "person" is named only when the pose model finds a body structure in the
  same box (head + shoulders, shoulders + hips, ...). Hands, arms and objects
  held near the camera are often labelled "person" by the detector; they are
  never announced as a person. A large unverified box in the centre becomes the
  factual "something is very close to the camera" instead.
* "Getting closer" = the same verified, uncut box grew steadily over three
  frames while the measured camera motion was steady (motion.py). It is NOT a
  distance and never claims who moved (user or object).
* It never says a path is clear or safe. Nothing detected means nothing detected.
* Stalled streams and unusable (black/dark/blurred) frames never reuse earlier
  detections; they report limited awareness instead.
* COCO has no door, box, wall, stairs, step, curb or drop-off class: those are
  NOT detected by this layer.
"""
from collections import deque
from dataclasses import dataclass, field

# Obstacle-like COCO classes: (English noun, French indefinite, Arabic noun).
LABELS = {
    'person': ('Person', 'Une personne', 'شخص'),
    'chair': ('Chair', 'Une chaise', 'كرسي'),
    'couch': ('Couch', 'Un canapé', 'كنبة'),
    'bench': ('Bench', 'Un banc', 'مقعد'),
    'dining table': ('Table', 'Une table', 'طاولة'),
    'bed': ('Bed', 'Un lit', 'تخت'),
    'potted plant': ('Plant', 'Une plante', 'نبتة'),
    'suitcase': ('Suitcase', 'Une valise', 'شنطة سفر'),
    'backpack': ('Bag', 'Un sac', 'شنطة'),
    'bicycle': ('Bicycle', 'Un vélo', 'بسكليت'),
    'motorcycle': ('Motorcycle', 'Une moto', 'موتو'),
    'car': ('Car', 'Une voiture', 'سيارة'),
    'bus': ('Bus', 'Un bus', 'باص'),
    'truck': ('Truck', 'Un camion', 'شاحنة'),
    'dog': ('Dog', 'Un chien', 'كلب'),
    'cat': ('Cat', 'Un chat', 'بسة'),
    'toilet': ('Toilet', 'Des toilettes', 'تواليت'),
    'refrigerator': ('Refrigerator', 'Un réfrigérateur', 'براد'),
    'fire hydrant': ('Fire hydrant', "Une bouche d'incendie", 'حنفية إطفاء'),
}
LANG_INDEX = {'en': 0, 'fr': 1, 'ar': 2}
FR_DEFINITE = {'Une personne': 'La personne', 'Une chaise': 'La chaise', 'Un canapé': 'Le canapé', 'Un banc': 'Le banc',
               'Une table': 'La table', 'Un lit': 'Le lit', 'Une plante': 'La plante', 'Une valise': 'La valise', 'Un sac': 'Le sac',
               'Un vélo': 'Le vélo', 'Une moto': 'La moto', 'Une voiture': 'La voiture', 'Un bus': 'Le bus', 'Un camion': 'Le camion',
               'Un chien': 'Le chien', 'Un chat': 'Le chat', 'Des toilettes': 'Les toilettes', 'Un réfrigérateur': 'Le réfrigérateur',
               "Une bouche d'incendie": "La bouche d'incendie"}
AR_FEMININE = {'طاولة', 'نبتة', 'شنطة سفر', 'شنطة', 'سيارة', 'شاحنة', 'بسة', 'كنبة', 'حنفية إطفاء'}
# Per-class confidence floors for awareness (memory/OCR keep the detector's 0.5).
# Lower than 0.5 because real webcam chairs/tables/people often score 0.3-0.5 (a clearly
# visible person on the real C270 webcam scored 0.40-0.43); temporal
# confirmation (2 of 3 frames) is what keeps single-frame false positives out.
MIN_CONFIDENCE = {'person': 0.35, 'chair': 0.30, 'couch': 0.35, 'dining table': 0.35, 'bed': 0.40,
                  'potted plant': 0.35, 'bench': 0.35, 'suitcase': 0.35, 'backpack': 0.35}
DEFAULT_CONFIDENCE = 0.40
DETECT_CONFIDENCE = 0.25  # raw detector floor for the awareness pass

BAND = (0.25, 0.75)       # central band of the image width
LOWER_EDGE = 0.50         # box reaches the lower half of the image ...
LARGE_AREA = 0.08         # ... or covers >= 8% of it
CONFIRM_HITS, CONFIRM_FRAMES = 2, 3
TRACK_TTL = 2.5           # s without a match before a track is dropped
STALE_GAP = 2.5           # s between usable frames that resets all tracks
REID_SECONDS = 10.0       # a lost track re-found within this time is the SAME object
REID_IOU = 0.2
REID_SHIFT = 0.25         # max centre movement (image fraction) for a re-found, similar-sized box
CLOSER_RATIO = 1.4        # box area growth since announcement that suggests approach
MATCH_IOU = 0.3
NEAR_FIELD = 0.6          # any obstacle box covering this much of the image: "something very close"
NEAR_UNVERIFIED = 0.25    # an unverified "person" this large in the centre: "something very close"
NEAR_COOLDOWN = 8.0       # s: "something very close" is a state; not repeated while it persists
EDGE = 0.01               # a box this close to the left/right/top border is cut off (growth unreliable)
KEYPOINT_VISIBLE = 0.5
# Body-part groups used to verify a detected person (COCO keypoint indices).
BODY_GROUPS = {'head': (0, 1, 2, 3, 4), 'shoulders': (5, 6), 'hips': (11, 12), 'legs': (13, 14, 15, 16)}

PHRASES = {
    'en': {'forward': {'center': 'Careful, {a} is in the center ahead.', 'left': 'Careful, {a} is ahead on the left.',
                       'right': 'Careful, {a} is ahead on the right.'},
           'view': {'center': 'Careful, {a} is in the center of the camera view.', 'left': 'Careful, {a} is on the left of the camera view.',
                    'right': 'Careful, {a} is on the right of the camera view.'},
           'closer': 'Careful, the {noun} appears to be getting closer.'},
    'fr': {'forward': {'center': 'Attention, {a} se trouve juste devant.', 'left': 'Attention, {a} se trouve devant, à gauche.',
                       'right': 'Attention, {a} se trouve devant, à droite.'},
           'view': {'center': "Attention, {a} au centre de l'image.", 'left': "Attention, {a} à gauche de l'image.",
                    'right': "Attention, {a} à droite de l'image."},
           'closer': 'Attention, {the} semble se rapprocher.', 'closer_plural': 'Attention, {the} semblent se rapprocher.'},
    'ar': {'forward': {'center': 'انتبه، في {a} قدامك.', 'left': 'انتبه، في {a} قدامك عاليسار.', 'right': 'انتبه، في {a} قدامك عاليمين.'},
           'view': {'center': 'انتبه، في {a} بنص الصورة.', 'left': 'انتبه، في {a} عيسار الصورة.', 'right': 'انتبه، في {a} عيمين الصورة.'},
           'closer': {False: 'انتبه، ال{a} عم يقرب على ما يبدو.', True: 'انتبه، ال{a} عم تقرب على ما يبدو.'}},
}
# Large unidentified/unverified box: factual, no class name, no movement claim.
NEAR_PHRASES = {'en': 'Careful, something is very close to the camera.',
                'fr': 'Attention, quelque chose est très près de la caméra.',
                'ar': 'انتبه، في شي كتير قريب من الكاميرا.'}


def normalized_box(box, width, height):
    x1, y1, x2, y2 = box
    return (max(0.0, x1 / width), max(0.0, y1 / height), min(1.0, x2 / width), min(1.0, y2 / height))


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def in_path(box):
    """Likely forward area: central band of the image and the lower half (or large)."""
    x1, y1, x2, y2 = box
    centre = (x1 + x2) / 2
    overlap = max(0.0, min(x2, BAND[1]) - max(x1, BAND[0]))
    area = (x2 - x1) * (y2 - y1)
    central = BAND[0] <= centre <= BAND[1] or overlap >= 0.08
    return central and (y2 >= LOWER_EDGE or area >= LARGE_AREA)


def direction(box):
    centre = (box[0] + box[2]) / 2
    return 'left' if centre < 0.40 else 'right' if centre > 0.60 else 'center'


def verify_person(box, poses):
    """'verified' when a pose in the same box shows >= 2 body-part groups and >= 4 keypoints.

    ``box``: pixel xyxy. ``poses``: objects with ``box`` (pixel xyxy) and ``keypoints``
    (17 x [x, y, confidence]). A hand/arm close to the camera yields at most wrist/elbow
    keypoints (no groups) and is reported 'no_body_structure'.
    """
    best = None
    for pose in poses:
        overlap = _overlap_smaller(box, pose.box)
        if overlap >= 0.6 and (best is None or overlap > best[0]):
            best = (overlap, pose)
    if best is None:
        return 'no_pose'
    visible = [float(c) >= KEYPOINT_VISIBLE for c in best[1].keypoints[:, 2]]
    groups = sum(any(visible[i] for i in members) for members in BODY_GROUPS.values())
    return 'verified' if groups >= 2 and sum(visible) >= 4 else 'no_body_structure'


def _overlap_smaller(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return ix * iy / smaller if smaller > 0 else 0.0


def truncated(box):
    """Cut off by the left, right or top border (the bottom is normal for floor objects)."""
    return box[0] <= EDGE or box[2] >= 1 - EDGE or box[1] <= EDGE


def central(box):
    x1, _, x2, _ = box
    return BAND[0] <= (x1 + x2) / 2 <= BAND[1] or max(0.0, min(x2, BAND[1]) - max(x1, BAND[0])) >= 0.08


def phrase(label, where, language, forward, closer=False):
    language = language if language in PHRASES else 'en'
    if label == 'near':
        return NEAR_PHRASES[language]
    noun = LABELS[label][LANG_INDEX[language]]
    words = PHRASES[language]
    if language == 'en':
        a = ('an ' if noun[0].lower() in 'aeiou' else 'a ') + noun.lower()
        return words['closer'].format(noun=noun.lower()) if closer else words['forward' if forward else 'view'][where].format(a=a)
    if language == 'fr':
        a = noun[0].lower() + noun[1:]
        if closer:
            definite = FR_DEFINITE[noun]
            template = words['closer_plural'] if definite.startswith('Les ') else words['closer']
            return template.format(the=definite[0].lower() + definite[1:])
        return words['forward' if forward else 'view'][where].format(a=a)
    if closer:
        return words['closer'][noun in AR_FEMININE].format(a=noun)
    return words['forward' if forward else 'view'][where].format(a=noun)


@dataclass
class Track:
    id: int
    label: str
    box: tuple
    last_seen: float
    hits: deque = field(default_factory=lambda: deque(maxlen=CONFIRM_FRAMES))
    areas: deque = field(default_factory=lambda: deque(maxlen=4))
    announced_area: float | None = None
    approach_announced: bool = False
    # (area, camera steady, box cut off) per matched frame, for the "getting closer" decision
    history: deque = field(default_factory=lambda: deque(maxlen=4))


def area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


class AwarenessTracker:
    """Per-session tracker. Not thread-safe; the integration worker serializes calls."""

    def __init__(self):
        self.tracks: list[Track] = []
        self.lost: list[Track] = []  # recently lost, already-announced tracks (re-identification)
        self.next_track = 1
        self.next_alert = 1
        self.last_frame: float | None = None
        self.stats = {'usable': 0, 'unusable': 0, 'alerts': 0}
        self.near_seen: float | None = None   # last frame with a near-field candidate
        self.near_announced: float | None = None

    def reset(self):
        self.tracks.clear()
        self.lost.clear()
        self.last_frame = None
        self.near_seen = self.near_announced = None

    def unusable(self, captured_at, issue):
        """Black/dark/blurred frame: no observation; tracks age out instead of persisting."""
        self.stats['unusable'] += 1
        self._expire(captured_at)
        return {'status': 'unavailable', 'reason': issue, 'obstacles': [], 'alerts': [], 'candidates': [], 'stats': dict(self.stats)}

    def _expire(self, now):
        keep = []
        for track in self.tracks:
            if now - track.last_seen <= TRACK_TTL:
                keep.append(track)
            elif track.announced_area is not None:
                self.lost.append(track)
        self.tracks = keep
        self.lost = [t for t in self.lost if now - t.last_seen <= REID_SECONDS]

    def _reidentify(self, label, box):
        """Same object briefly lost (occlusion, flicker, camera pan): inherit its announcement.

        Overlapping boxes, or a similar-sized box of the same class whose centre moved less
        than a quarter of the image (the camera panned). A same-class object elsewhere or of a
        clearly different size is a NEW obstacle and is announced.
        """
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for old in self.lost:
            if old.label != label:
                continue
            ox, oy = (old.box[0] + old.box[2]) / 2, (old.box[1] + old.box[3]) / 2
            ratio = area(box) / max(area(old.box), 1e-6)
            if iou(old.box, box) >= REID_IOU or (((cx - ox) ** 2 + (cy - oy) ** 2) ** 0.5 <= REID_SHIFT and 0.5 <= ratio <= 2.0):
                self.lost.remove(old)
                return old
        return None

    def update(self, detections, width, height, captured_at, language='en', forward=False, poses=None, motion=None):
        """One usable frame. ``poses``: pose-model people for this frame (None = pose unavailable,
        persons are then accepted on detector confidence alone). ``motion``: CameraMotion.update()
        for this frame (None = unknown: no "getting closer" claims)."""
        from backend.integration.motion import steady as camera_steady
        if self.last_frame is not None and captured_at - self.last_frame > STALE_GAP:
            self.reset()  # stalled stream: earlier detections describe an old scene
        self.last_frame = captured_at
        self.stats['usable'] += 1
        self._expire(captured_at)
        steady = camera_steady(motion)
        # A frame whose camera motion could not be measured may be a cut/fast turn: only strict
        # overlap continues a track then (a containment match would join two different scenes).
        containment = motion is None or bool(motion.get('reliable'))
        if motion and motion.get('reliable'):
            # Follow a camera pan: expected track positions move with the background.
            dx, dy = motion.get('dx', 0.0), motion.get('dy', 0.0)
            for track in self.tracks:
                x1, y1, x2, y2 = track.box
                track.box = (x1 + dx, y1 + dy, x2 + dx, y2 + dy)
        candidates, relevant = [], []
        for detection in sorted(detections, key=lambda d: -float(d.confidence)):
            box = normalized_box(detection.box, width, height)
            confidence = float(detection.confidence)
            size = area(box)
            entry = {'label': detection.label, 'confidence': round(confidence, 2), 'position': direction(box),
                     'box': [round(v, 3) for v in box]}
            kind = detection.label
            if detection.label not in LABELS:
                entry['decision'] = 'not_obstacle_class'
            elif confidence < MIN_CONFIDENCE.get(detection.label, DEFAULT_CONFIDENCE):
                entry['decision'] = 'low_confidence'
            else:
                verified = False
                if detection.label == 'person' and poses is not None:
                    entry['verification'] = verify_person(detection.box, poses)
                    verified = entry['verification'] == 'verified'
                    if not verified:
                        kind = 'near' if size >= NEAR_UNVERIFIED and central(box) else None
                if kind is not None and kind != 'near' and not verified and size >= NEAR_FIELD and central(box):
                    kind = 'near'  # fills the view: close-up classification is unreliable (a verified person keeps its name)
                if kind is None:
                    entry['decision'] = 'person_not_verified'
                    self.stats['person_not_verified'] = self.stats.get('person_not_verified', 0) + 1
                elif kind != 'near' and not in_path(box):
                    entry['decision'] = 'outside_forward_area'
                else:
                    entry['decision'] = 'candidate'
                    entry['kind'] = 'near_field' if kind == 'near' else 'named'
                    relevant.append((kind, box, confidence, entry))
            candidates.append(entry)
        matched = set()
        for track in self.tracks:
            track.hits.append(False)
        for label, box, confidence, entry in relevant:
            threshold = 0.2 if label == 'near' else MATCH_IOU
            # IoU, or one box mostly inside the other: a quickly growing (approaching) box keeps its track.
            options = [t for t in self.tracks if t.label == label and t.id not in matched and
                       (iou(t.box, box) >= threshold or (containment and _overlap_smaller(t.box, box) >= 0.7))]
            track = max(options, key=lambda t: (iou(t.box, box), _overlap_smaller(t.box, box)), default=None)
            if track is None:
                track = Track(self.next_track, label, box, captured_at)
                self.next_track += 1
                previous = self._reidentify(label, box)
                if previous is not None:  # same object reappearing: keep its announcement
                    track.announced_area, track.approach_announced = previous.announced_area, previous.approach_announced
                    track.hits.extend([True, False])
                track.hits.append(False)
                self.tracks.append(track)
            track.box, track.last_seen = box, captured_at
            track.hits[-1] = True
            track.areas.append(area(box))
            track.history.append((area(box), steady, truncated(box)))
            matched.add(track.id)
            entry['track'] = track.id
        obstacles, due = [], []
        for track in self.tracks:
            if track.id not in matched:
                continue
            entry = next(c for c in candidates if c.get('track') == track.id)
            if sum(track.hits) < CONFIRM_HITS:
                entry['decision'] = f'confirming {sum(track.hits)}/{CONFIRM_HITS}'
                continue
            where = direction(track.box)
            obstacles.append({'label': track.label, 'direction': where, 'track': track.id,
                              'kind': 'near_field' if track.label == 'near' else 'named'})
            closer, why = self._closer(track)
            if why:
                entry['growth'] = why
            if track.label == 'near' and track.announced_area is None and self.near_announced is not None \
                    and self.near_seen is not None and captured_at - self.near_announced <= NEAR_COOLDOWN:
                # Same close-up situation continuing (its box grows and jumps, so tracks are unstable).
                track.announced_area = area(track.box)
                entry['decision'] = 'already_announced'
            elif track.announced_area is None or closer:
                due.append((track, where, closer, entry))
            else:
                entry['decision'] = 'already_announced'
        # Important first: approaching, then very close, then centre, then larger boxes. At most
        # two are delivered per frame; the rest stay unannounced and are delivered on later frames
        # (a warning is never marked announced unless it was actually sent).
        due.sort(key=lambda item: (not item[2], item[0].label != 'near', item[1] != 'center', -area(item[0].box)))
        alerts, texts = [], set()
        for track, where, closer, entry in due:
            text = phrase(track.label, where, language, forward, closer)
            if text in texts:  # same sentence twice in one frame (e.g. two chairs): say it once
                track.announced_area = area(track.box); track.approach_announced |= closer
                entry['decision'] = 'merged_with_identical_warning'
                continue
            if len(alerts) == 2:
                entry['decision'] = 'queued_next_frame'
                continue
            texts.add(text)
            track.approach_announced |= closer
            track.announced_area = area(track.box)
            entry['decision'] = 'alert_closer' if closer else 'alert'
            if track.label == 'near':
                self.near_announced = captured_at
            alerts.append({'id': self.next_alert, 'label': track.label, 'direction': where,
                           'facing': 'forward' if forward else 'unknown', 'closer': closer,
                           'kind': 'near_field' if track.label == 'near' else 'named',
                           'text': text, 'language': language})
            self.next_alert += 1
            self.stats['alerts'] += 1
        if any(t.label == 'near' for t in self.tracks if t.id in matched):
            self.near_seen = captured_at
        elif self.near_seen is not None and captured_at - self.near_seen > NEAR_COOLDOWN:
            self.near_announced = None  # the close-up situation ended: a new one is announced again
        camera = None
        if motion is not None:
            camera = {'steady': steady, 'reliable': bool(motion.get('reliable')), 'reason': motion.get('reason'),
                      **{key: motion[key] for key in ('shift', 'scale', 'rotation_deg') if key in motion}}
        return {'status': 'active', 'reason': None, 'facing': 'forward' if forward else 'unknown',
                'obstacles': obstacles, 'alerts': alerts, 'candidates': candidates[:8], 'stats': dict(self.stats),
                'camera': camera, 'person_check': 'pose' if poses is not None else 'detector_only'}

    def _closer(self, track):
        """(closer?, why growth was not interpreted). Never for near-field boxes.

        Requires an announced, named track whose last three matched frames grew steadily to
        >= CLOSER_RATIO x the announced size, with the camera measured steady and the box not
        cut off by the image border (a cut-off box grows as it enters the view).
        """
        if track.label == 'near' or track.announced_area is None or track.approach_announced:
            return False, None
        recent = list(track.history)[-3:]
        areas = [item[0] for item in recent]
        if len(recent) < 3 or min(areas[-2:]) < CLOSER_RATIO * track.announced_area:
            return False, None
        if not all(item[1] for item in recent):
            return False, 'not_interpreted_camera_moving_or_unknown'
        if any(item[2] for item in recent):
            return False, 'not_interpreted_box_cut_off'
        if not (areas[0] <= areas[1] * 1.05 and areas[1] <= areas[2] * 1.05) or areas[2] < 1.2 * areas[0]:
            # Growth must happen DURING the steady frames (a scene cut makes a box larger at once).
            return False, 'not_interpreted_inconsistent'
        return True, None


# Fixed, server-owned phrases the client may request by key (never client text).
NOTICES = {
    'test': {'en': 'Warning sound test. This is not an obstacle warning.',
             'fr': "Test du son d'alerte. Ce n'est pas une alerte d'obstacle.",
             'ar': 'تجربة صوت التنبيه. هذا ليس تنبيهًا لوجود عائق.'},
    'limited_dark': {'en': 'Obstacle awareness is limited: the camera view is too dark.',
                     'fr': "Détection d'obstacles limitée : l'image est trop sombre.",
                     'ar': 'كشف العوائق محدود: الصورة معتمة جدًا.'},
    'limited_blur': {'en': 'Obstacle awareness is limited: the camera view is blurred.',
                     'fr': "Détection d'obstacles limitée : l'image est floue.",
                     'ar': 'كشف العوائق محدود: الصورة غير واضحة.'},
    'limited_stalled': {'en': 'Obstacle awareness is paused: no new camera images.',
                        'fr': "Détection d'obstacles en pause : plus d'images de la caméra.",
                        'ar': 'كشف العوائق متوقف: لا توجد صور جديدة من الكاميرا.'},
    'restored': {'en': 'Obstacle awareness restored.', 'fr': "Détection d'obstacles rétablie.", 'ar': 'عاد كشف العوائق للعمل.'},
}
