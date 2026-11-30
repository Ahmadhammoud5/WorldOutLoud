"""Proactive obstacle awareness from live YOLO detections (no VLM in the loop).

Integration-only, per session, executed on the serialized worker for every
quality-checked live frame (~30 ms YOLO26n CPU at 1280x720 on the target laptop).
Design, thresholds and measurements: docs/evaluation/OBSTACLE_AWARENESS.md.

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
# Arabic is simple Modern Standard Arabic, like the VLM's answers and the interface: one register
# per conversation, and Piper's MSA diacritizer pronounces it (see docs/evaluation/PRODUCT_ACCEPTANCE.md).
LABELS = {
    'person': ('Person', 'Une personne', 'شخص'),
    'chair': ('Chair', 'Une chaise', 'كرسي'),
    'couch': ('Couch', 'Un canapé', 'أريكة'),
    'bench': ('Bench', 'Un banc', 'مقعد'),
    'dining table': ('Table', 'Une table', 'طاولة'),
    'bed': ('Bed', 'Un lit', 'سرير'),
    'potted plant': ('Plant', 'Une plante', 'نبتة'),
    'suitcase': ('Suitcase', 'Une valise', 'حقيبة سفر'),
    'backpack': ('Bag', 'Un sac', 'حقيبة'),
    'handbag': ('Bag', 'Un sac', 'حقيبة'),
    'bicycle': ('Bicycle', 'Un vélo', 'دراجة'),
    'motorcycle': ('Motorcycle', 'Une moto', 'دراجة نارية'),
    'car': ('Car', 'Une voiture', 'سيارة'),
    'bus': ('Bus', 'Un bus', 'حافلة'),
    'truck': ('Truck', 'Un camion', 'شاحنة'),
    'dog': ('Dog', 'Un chien', 'كلب'),
    'cat': ('Cat', 'Un chat', 'قطة'),
    'toilet': ('Toilet', 'Des toilettes', 'مرحاض'),
    'refrigerator': ('Refrigerator', 'Un réfrigérateur', 'ثلاجة'),
    'fire hydrant': ('Fire hydrant', "Une bouche d'incendie", 'صنبور إطفاء'),
}
# Definite Arabic forms (compounds take the article on their second word).
AR_DEFINITE = {'حقيبة سفر': 'حقيبة السفر', 'دراجة نارية': 'الدراجة النارية', 'صنبور إطفاء': 'صنبور الإطفاء'}
LANG_INDEX = {'en': 0, 'fr': 1, 'ar': 2}
FR_DEFINITE = {'Une personne': 'La personne', 'Une chaise': 'La chaise', 'Un canapé': 'Le canapé', 'Un banc': 'Le banc',
               'Une table': 'La table', 'Un lit': 'Le lit', 'Une plante': 'La plante', 'Une valise': 'La valise', 'Un sac': 'Le sac',
               'Un vélo': 'Le vélo', 'Une moto': 'La moto', 'Une voiture': 'La voiture', 'Un bus': 'Le bus', 'Un camion': 'Le camion',
               'Un chien': 'Le chien', 'Un chat': 'Le chat', 'Des toilettes': 'Les toilettes', 'Un réfrigérateur': 'Le réfrigérateur',
               "Une bouche d'incendie": "La bouche d'incendie"}
AR_FEMININE = {'طاولة', 'نبتة', 'حقيبة سفر', 'حقيبة', 'دراجة', 'دراجة نارية', 'سيارة', 'حافلة', 'شاحنة', 'قطة', 'أريكة', 'ثلاجة'}
# Per-class confidence floors for awareness (memory/OCR keep the detector's 0.5).
# Lower than 0.5 because real webcam chairs/tables/people often score 0.3-0.5 (a clearly
# visible person on the real C270 webcam scored 0.40-0.43); temporal
# confirmation (2 of 3 frames) is what keeps single-frame false positives out.
MIN_CONFIDENCE = {'person': 0.35, 'chair': 0.30, 'couch': 0.35, 'dining table': 0.35, 'bed': 0.40,
                  'potted plant': 0.35, 'bench': 0.35, 'suitcase': 0.35, 'backpack': 0.35, 'handbag': 0.35}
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
MENTION_TTL = 20.0        # s a path answer's object stays "already told" until its track appears (AwarenessTracker.mention)
# Repetition (2026-11-27 phone report): the same named warning (same object kind, same direction) is not said again
# within this time when its track was lost and re-created (brief occlusion, box jumps); escalations still are.
NAMED_REANNOUNCE = 20.0
# "Something is very close" right after a named warning straight ahead restates the same danger. (The looming
# "something is close ahead" is NOT suppressed: it comes with time to contact about 2 s, an escalation.)
GENERIC_AFTER_NAMED = 3.0
MATCH_IOU = 0.3
NEAR_FIELD = 0.6          # any obstacle box covering this much of the image: "something very close"
NEAR_UNVERIFIED = 0.25    # an unverified "person" this large in the centre: "something very close"
NEAR_COOLDOWN = 8.0       # s: "something very close" is a state; not repeated while it persists
EDGE = 0.01               # a box this close to the left/right/top border is cut off (growth unreliable)
KEYPOINT_VISIBLE = 0.5

# --- Risk assessment (Layer B/C, 2026-11-22; docs/evaluation/OBSTACLE_AWARENESS.md §9) ---------------------------
# Seeing an object is not a reason to speak. Named warnings need ALL of: the user declared that the camera
# faces where they walk; the object is in the central forward band; it stands on the floor (not on a
# table); and proximity evidence. Proximity comes from ground-plane geometry, not box size: for a camera
# pointing ahead at body height, the lower an object's floor-contact edge appears in the image, the closer
# it is. This is ordinal (nearer/farther), never metres. Or from approach: the object grew AND its floor
# contact moved down over steady camera frames (a pan or tilt does not do both).
CONTACT_NEAR = 0.88       # floor contact in the bottom 12% of the view: "near" (high priority)
CONTACT_MID = 0.72        # 72-88%: "may become relevant" (medium priority: watched, silent)
FLOOR_CONTACT = 0.55      # a floor object's contact edge is in the lower part of the view
APPROACH_GROWTH = 1.3     # area growth over the last three steady frames ...
APPROACH_DROP = 0.03      # ... while the floor contact moved down this much (image height)
# The walking corridor straight ahead: a near/approaching object must reach into it with its base, not just stand
# at the bottom edge beside the path (measured: most remaining static-room warnings were beside the path).
CORRIDOR = (0.33, 0.67)
CORRIDOR_OVERLAP = 0.10   # of the image width
# Objects something else stands on: a bag whose base lies inside one of these is on it, not on the floor.
SURFACES = {'dining table', 'bed', 'couch', 'bench', 'chair', 'desk', 'toilet', 'sink', 'refrigerator', 'oven', 'tv'}
SURFACE_CONFIDENCE = 0.25    # the detector floor: furniture only ever silences a floor claim
FLOOR_WORDING = {'backpack', 'handbag', 'suitcase'}   # "a bag on the floor"
# Looming (walls, doors, anything filling the forward view): the background image expands while the camera
# is measured to move straight ahead. Time to contact = frame interval / ln(expansion): a time, not a distance
# (valid for steady walking speed). Warn when it is short and consistent; abstain on plain walls (no features).
LOOM_FRAMES = 3
LOOM_MIN_SCALE = 1.03     # per-frame expansion every frame (walking-shake noise is about ±0.02)
LOOM_TTC = 2.5            # s: latest time to contact that is announced (about 2 s before contact at a steady pace)
LOOM_WINDOW = 1.6         # s: looming evidence older than this expires (about 4 frames)
LOOM_COOLDOWN = 8.0
# Dense expansion (motion.ExpansionEstimator, 2026-11-23): two agreeing frames suffice (its scale error is about
# +-0.03, while a 2.5 s time to contact needs >= 1.17 per 0.4 s frame), and the evidence window follows the
# real frame rate (a phone may deliver 1-2 frames/s): 2.6 frame intervals, at least LOOM_WINDOW, at most 3 s.
LOOM_FRAMES_DENSE = 2
LOOM_TTC_DENSE = 3.0      # s: about 2.2 m at 0.75 m/s (2.5 s missed a 1.25 frames/s wall approach by 0.01 s, measured)
INSPECT_HOLD = 1.5        # s: a large held object seen this recently still means "inspecting", not walking
# Sustained poor view (2026-11-23 iPhone test: "my view is blurry" during ordinary walking). One blurred frame is
# normal handheld motion and is still analysed; only a view that stays degraded is reported as limited.
LIMITED_WINDOW = 6.0      # s of recent frames considered
LIMITED_SPAN = 4.0        # the degraded run must cover at least this long
LIMITED_SHARE = 0.85      # and this share of the frames in the window
LOOM_WINDOW_MAX = 3.0
EXPANDED = 1.05           # a reliable frame expanding at least this much is approach evidence for the flat-view cue
FLAT_AFTER_EXPANSION = 3.0   # s: the view became one featureless surface this soon after measured expansion
WARNING_GAP = 3.0          # s after a spoken named warning before another NEW object is named (no bursts)
# One plain surface filling the view (surface.py, 2026-11-23 iPhone test: no warning walking at a white wall).
PLAIN_CONFIRM = 2          # consecutive plain frames (about 0.8 s) before a warning
PLAIN_REARM = 2.0          # s of a non-plain view before a new plain-surface situation can be warned about again
PLAIN_CLOSING = 4.0        # s: the view still showed surroundings this recently (they left the view: closing in)
# Body-part groups used to verify a detected person (COCO keypoint indices).
BODY_GROUPS = {'head': (0, 1, 2, 3, 4), 'shoulders': (5, 6), 'hips': (11, 12), 'legs': (13, 14, 15, 16)}

# Spoken warnings (2026-11-22, the user's wording): "Careful, there's ..." in the second person. Named
# warnings are only issued when the user declared the camera faces where they walk, so they say "ahead".
# Without that declaration only "something very close" is ever said (no direction claimed).
PHRASES = {
    'en': {'where': {'center': 'directly ahead', 'left': 'ahead, on your left', 'right': 'ahead, on your right'},
           'named': "Careful, there's {a} {where}.", 'floor': "Careful, there's {a} on the floor {where}.",
           # "Getting closer" (2026-11-26, the user's wording): said only after the box grew over frames in which the
           # camera was measured steady (a turn or pan never counts), i.e. while the person walks toward it.
           'closer': "Careful, you're getting closer to the {noun}."},
    'fr': {'where': {'center': 'juste devant vous', 'left': 'devant vous, à gauche', 'right': 'devant vous, à droite'},
           'named': 'Attention, il y a {a} {where}.', 'floor': 'Attention, il y a {a} par terre {where}.',
           'closer': 'Attention, vous vous rapprochez {of_the}.'},
    'ar': {'where': {'center': 'أمامك مباشرة', 'left': 'أمامك، على يسارك', 'right': 'أمامك، على يمينك'},
           'named': {False: 'انتبه، يوجد {a} {where}.', True: 'انتبه، توجد {a} {where}.'},
           'floor': {False: 'انتبه، يوجد {a} على الأرض {where}.', True: 'انتبه، توجد {a} على الأرض {where}.'},
           'closer': 'انتبه، أنت تقترب من {the}.'},
}
# Large unidentified/unverified box or looming surface: factual, no class name, no movement claim.
NEAR_PHRASES = {'en': {True: 'Careful, something is very close ahead.', False: 'Careful, something is very close.'},
                'fr': {True: 'Attention, quelque chose est tout près devant vous.', False: 'Attention, quelque chose est tout près.'},
                'ar': {True: 'انتبه، يوجد شيء قريب جدًا أمامك.', False: 'انتبه، يوجد شيء قريب جدًا.'}}
# Looming (the forward view expands quickly): named only when a door/wall detector confirmed what fills the
# view. A door is never called "closed": open and closed doors were not reliably separated (§9).
SURFACE_PHRASES = {'wall': {'en': "Careful, there's a wall ahead.", 'fr': 'Attention, il y a un mur devant vous.',
                            'ar': 'انتبه، يوجد جدار أمامك.'},
                   'door': {'en': "Careful, there's a door ahead.", 'fr': 'Attention, il y a une porte devant vous.',
                            'ar': 'انتبه، يوجد باب أمامك.'},
                   'unknown': {'en': 'Careful, something is close ahead.', 'fr': 'Attention, quelque chose est proche devant vous.',
                               'ar': 'انتبه، يوجد شيء قريب أمامك.'},
                   # A plain surface fills the level forward view (surface.py): "may", never a distance.
                   'plain_surface': {'en': 'Careful, a wall or another plain surface may be directly ahead.',
                                     'fr': 'Attention, un mur ou une autre surface unie est peut-être juste devant vous.',
                                     'ar': 'انتبه، قد يكون هناك جدار أو سطح أملس أمامك مباشرة.'},
                   # Camera direction not declared: no "ahead", no name (the view expands toward SOMETHING).
                   'close': {'en': 'Careful, something is close.', 'fr': 'Attention, quelque chose est proche.',
                             'ar': 'انتبه، يوجد شيء قريب.'}}


def normalized_box(box, width, height):
    x1, y1, x2, y2 = box
    return (max(0.0, x1 / width), max(0.0, y1 / height), min(1.0, x2 / width), min(1.0, y2 / height))


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def view_factor(width, height):
    """How much more a portrait frame sees vertically (and less horizontally) than the landscape views every
    position rule was tuned on (2026-11-23). A 16:9 phone frame held upright: 16/9. Landscape: 1.

    Measured geometry (chest height, 15 degrees down): in portrait an object's floor contact lies higher in the
    image, so "near" (bottom 12%) only fired within ~1.3 m instead of ~2 m, and left/right thirds were narrower."""
    # Vertical extent relative to the long side (the camera's widest view), against a 16:9 landscape frame.
    return max(1.0, (height / max(width, height)) / (9 / 16)) if width and height else 1.0


def angular(box, factor=1.0):
    """The box in landscape-equivalent view coordinates (same viewing angles). Identity for landscape frames."""
    if factor == 1.0:
        return box
    x1, y1, x2, y2 = box
    return (0.5 + (x1 - 0.5) / factor, 0.5 + (y1 - 0.5) * factor, 0.5 + (x2 - 0.5) / factor, 0.5 + (y2 - 0.5) * factor)


def in_path(box, factor=1.0):
    """Likely forward area: central band of the image and the lower half (or large)."""
    area_ = (box[2] - box[0]) * (box[3] - box[1])
    x1, y1, x2, y2 = angular(box, factor)
    centre = (x1 + x2) / 2
    overlap = max(0.0, min(x2, BAND[1]) - max(x1, BAND[0]))
    central = BAND[0] <= centre <= BAND[1] or overlap >= 0.08
    return central and (y2 >= LOWER_EDGE or area_ >= LARGE_AREA)


def direction(box, factor=1.0):
    centre = 0.5 + ((box[0] + box[2]) / 2 - 0.5) / factor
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


def on_surface(box, surfaces):
    """Its base rests on a detected table/bed/couch...: the bottom edge lies inside a surface box, above
    that box's own bottom (with margin), and its centre is over it. Its own box is never its surface."""
    cx = (box[0] + box[2]) / 2
    for other in surfaces:
        if iou(box, other) > 0.8:
            continue
        if other[0] <= cx <= other[2] and other[1] <= box[3] <= other[3] - 0.05 * (other[3] - other[1]):
            return True
    return False


def floor_proximity(contact):
    """Ordinal nearness of a floor-standing object from its floor contact in a forward-facing view (never metres).

    The ONE rule shared by the warnings (_risk) and distance answers (spatial.proximity_level)."""
    if contact >= CONTACT_NEAR:
        return 'near'
    if contact >= CONTACT_MID:
        return 'fairly_close'
    if contact < FLOOR_CONTACT:
        return 'farther'
    return 'unknown'


def truncated(box):
    """Cut off by the left, right or top border (the bottom is normal for floor objects)."""
    return box[0] <= EDGE or box[2] >= 1 - EDGE or box[1] <= EDGE


def central(box):
    x1, _, x2, _ = box
    return BAND[0] <= (x1 + x2) / 2 <= BAND[1] or max(0.0, min(x2, BAND[1]) - max(x1, BAND[0])) >= 0.08


def phrase(label, where, language, forward, closer=False, floor=False):
    """The spoken warning. Named objects are only announced with a forward-facing camera (``forward``)."""
    language = language if language in PHRASES else 'en'
    if label == 'near':
        return NEAR_PHRASES[language][bool(forward)]
    if label in SURFACE_PHRASES:
        return SURFACE_PHRASES[label][language]
    noun = LABELS[label][LANG_INDEX[language]]
    words = PHRASES[language]
    place = words['where'][where]
    if floor and where == 'center':  # "a bag on the floor ahead"
        place = {'en': 'ahead', 'fr': 'devant vous', 'ar': 'أمامك'}[language]
    if language == 'en':
        if closer:
            return words['closer'].format(noun=noun.lower())
        a = ('an ' if noun[0].lower() in 'aeiou' else 'a ') + noun.lower()
        return words['floor' if floor else 'named'].format(a=a, where=place)
    if language == 'fr':
        if closer:
            article, rest = FR_DEFINITE[noun].split(' ', 1)    # "La chaise" -> de la chaise, "Le canapé" -> du canapé
            return words['closer'].format(of_the={'La': 'de la', 'Le': 'du', 'Les': 'des'}[article] + ' ' + rest)
        return words['floor' if floor else 'named'].format(a=noun[0].lower() + noun[1:], where=place)
    feminine = noun in AR_FEMININE
    if closer:
        return words['closer'].format(the=AR_DEFINITE.get(noun, 'ال' + noun))
    return words['floor' if floor else 'named'][feminine].format(a=noun, where=place)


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
    # (area, camera steady, box cut off, floor-contact edge) per matched frame (approach decisions)
    history: deque = field(default_factory=lambda: deque(maxlen=4))
    on_surface: bool = False      # its base lies on a table/bed/couch... (not a floor obstacle)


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
        self.stats = {'usable': 0, 'unusable': 0, 'degraded': 0, 'alerts': 0}
        self.quality = deque()   # (time, issue or None) of recent frames: sustained-poor-view check
        self.factor = 1.0        # view_factor() of the latest frame (portrait phone frames: 16/9)
        self.near_seen: float | None = None   # last frame with a near-field candidate
        self.near_announced: float | None = None
        self.loom = deque(maxlen=4)     # (time, time-to-contact estimate) of recent expanding frames (looming)
        self.loom_announced: float | None = None
        self.last_named: float | None = None   # time of the last spoken named warning
        self._loom_due = False
        self.last_bright: float | None = None   # last frame with an expansion measurement (usable or blurred)
        self.expanded_at: float | None = None   # last reliable expanding frame (approach evidence)
        self.close_surface_at: float | None = None
        self.inspecting_at: float | None = None   # a large held non-obstacle object (bottle, phone...) in view
        # Plain surface filling the view (surface.py): consecutive plain frames, last textured view, warning state.
        self.plain_run = 0
        self.plain_last: float | None = None
        self.textured_at: float | None = None
        self.plain_armed = True
        self.mentioned = []   # (label, normalized box, time) named in a spoken path answer, not yet matched to a track
        # (label, direction) -> time a named warning was said; kept across stream resets (it is what the user heard).
        self.named_said = {}
        # The user's turn (speaking, or a question being answered; set per frame by the service): ordinary warnings are
        # held at the source, NOT marked announced, so a still-relevant obstacle is said afterwards and a gone one is
        # never said (2026-11-28: "Careful..." while asking). Measured approach and looming are never held.
        self.user_turn = False
        self.ahead_named_at: float | None = None   # last named warning straight ahead

    def mention(self, label, box, at):
        """A path ANSWER just named this object ("There's a chair directly ahead of you"). Its track counts as announced
        from now on: the same unchanged chair is not announced again, and a measured approach (growth over steady
        camera frames, `_closer`) says "you're getting closer to the chair". An object farther ahead has no track yet
        (it is outside the warning area): the mention waits MENTION_TTL for it to come into the area."""
        self.mentioned = [m for m in self.mentioned if at - m[2] <= MENTION_TTL and m[0] != label] + [(label, tuple(box), at)]
        self._apply_mentions(at)

    def _named_ahead_recently(self, now):
        return self.ahead_named_at is not None and 0 <= now - self.ahead_named_at < GENERIC_AFTER_NAMED

    def _apply_mentions(self, now):
        kept = []
        for label, box, at in self.mentioned:
            if now - at > MENTION_TTL:
                continue
            cx = (box[0] + box[2]) / 2
            track = next((t for t in self.tracks if t.label == label and t.announced_area is None and
                          (iou(t.box, box) >= REID_IOU or abs((t.box[0] + t.box[2]) / 2 - cx) <= REID_SHIFT)), None)
            if track is None:
                kept.append((label, box, at))
            else:
                track.announced_area = area(track.box)
        self.mentioned = kept

    def reset(self):
        self.tracks.clear()
        self.lost.clear()
        self.mentioned = []
        self.last_frame = None
        self.near_seen = self.near_announced = self.last_named = None
        self.last_bright = self.expanded_at = self.close_surface_at = self.inspecting_at = None
        self.loom.clear()

    def view_limited(self, captured_at, issue):
        """Record this frame's quality issue; return the issue only when the view has STAYED poor (else None).

        Severe blur (below the absolute sharpness floor), darkness, a plain surface filling the view and a dazzled
        (overexposed) camera count; motion blur from walking does not: those frames are still analysed for obstacles."""
        self.quality.append((captured_at, issue if issue in ('dark', 'blur', 'plain', 'bright') else None))
        while self.quality and captured_at - self.quality[0][0] > LIMITED_WINDOW:
            self.quality.popleft()
        poor = [t for t, i in self.quality if i]
        if not poor or captured_at - poor[0] < LIMITED_SPAN or len(poor) < LIMITED_SHARE * len(self.quality):
            return None
        recent = [i for _, i in self.quality if i]
        return max(('dark', 'bright', 'plain', 'blur'), key=recent.count)   # ties: the more specific reason first

    def plain_surface(self, captured_at, surface, pitch=None, moving=None, forward=False, language='en'):
        """Warning when ONE plain surface fills the camera view (surface.analyse) and the evidence says it is in the
        way: the camera points roughly level (motion sensor), or, without a tilt reading, approach was measured just
        before (expanding view) or the phone is moving while its surroundings just left the view. Up/down: ceiling or
        floor, never warned. One warning per situation (re-armed after PLAIN_REARM s of a non-plain view)."""
        from backend.integration.surface import heading
        view = (surface or {}).get('view')
        if view != 'plain':
            if view is None:
                self.textured_at = captured_at
            if self.plain_last is not None and captured_at - self.plain_last >= PLAIN_REARM:
                self.plain_armed = True
            self.plain_run = 0
            return [], None
        self.plain_run += 1
        self.plain_last = captured_at
        direction = heading(pitch)
        if direction in ('up', 'down'):
            return [], f'plain_{direction}'   # ceiling or floor (measured tilt): not an obstacle
        closing = self.textured_at is not None and captured_at - self.textured_at <= PLAIN_CLOSING
        expanded = self.expanded_at is not None and captured_at - self.expanded_at <= FLAT_AFTER_EXPANSION
        evidence = (direction == 'level' and 'camera pointing level' or expanded and 'view expanded before'
                    or (closing and moving) and 'moving, surroundings left the view' or None)
        # Two independent cues (level camera AND the view measurably expanding just before) need no second frame: on
        # real-photo approaches the view became plain only at the last step twice (evaluate_plain_surfaces.py).
        needed = 1 if direction == 'level' and expanded else PLAIN_CONFIRM
        if self.plain_run < needed or not evidence:
            return [], 'plain_waiting' if evidence else 'plain_no_evidence'
        if not forward or not self.plain_armed or (self.loom_announced is not None and captured_at - self.loom_announced <= LOOM_COOLDOWN):
            return [], 'plain_already_warned' if not self.plain_armed or forward else 'plain_camera_direction_unknown'
        self.plain_armed = False
        self.loom_announced = captured_at   # shares the wall/door cooldown: no second "wall" warning for the same approach
        alert = {'id': self.next_alert, 'label': 'plain_surface', 'direction': 'center', 'facing': 'forward', 'closer': True,
                 'kind': 'plain_surface', 'priority': 'high', 'reason': f'plain surface fills the view ({evidence})',
                 'text': SURFACE_PHRASES['plain_surface'][language if language in ('en', 'fr', 'ar') else 'en'],
                 'language': language}
        self.next_alert += 1
        self.stats['alerts'] += 1
        return [alert], 'plain_warned'

    def unusable(self, captured_at, issue, expansion=None, forward=False, language='en', namer=None):
        """Black/dark/blurred frame: no object observation; tracks age out instead of persisting.

        A bright but blurred/featureless frame still carries whole-view evidence (2026-11-23): a wall or door filling
        the view is low-texture and was rejected as "blur", so the last metre of an approach was never warned about.
        Its expansion and flatness are used; object classes are not (nothing is named from a blurred frame)."""
        self.stats['unusable'] += 1
        self._expire(captured_at)
        limited = self.view_limited(captured_at, issue)
        alerts, loom = [], {'ttc': None, 'frames': 0}
        if expansion is not None and issue != 'dark':
            interval = None if self.last_bright is None else captured_at - self.last_bright
            alerts, loom = self._surface(expansion, interval, forward, captured_at, language, namer)
        recent_close = self.close_surface_at is not None and captured_at - self.close_surface_at <= 4.0
        return {'status': 'unavailable', 'reason': 'close_surface' if recent_close else issue, 'obstacles': [], 'alerts': alerts,
                'candidates': [], 'stats': dict(self.stats), 'looming': loom, 'limited': limited,
                'hazard': {'stage': 'whole_view_only', 'why_no_objects': issue, 'alerts': [a['id'] for a in alerts],
                           'expansion': expansion and {k: expansion.get(k) for k in ('scale', 'response', 'std', 'flat', 'reliable')}}}

    def _surface(self, expansion, interval, forward, now, language, namer):
        """Looming (the view expands quickly) and the flat-view cue, shared by usable and blurred frames."""
        if expansion.get('inspecting'):
            self.inspecting_at = now
        if self.inspecting_at is not None and now - self.inspecting_at <= INSPECT_HOLD:
            # Reading a label or looking at a held object: the view expands, but nobody walks into it.
            self.loom.clear(); self.expanded_at = None; self.last_bright = now
            return [], {'ttc': None, 'frames': 0, 'inspecting': True}
        loom = self._looming(None, interval, forward, now, expansion)
        self.last_bright = now
        alerts = []
        cooled = self.loom_announced is None or now - self.loom_announced > LOOM_COOLDOWN
        flat_close = (bool(expansion.get('flat')) and self.expanded_at is not None
                      and now - self.expanded_at <= FLAT_AFTER_EXPANSION)
        if cooled and (loom['due'] or flat_close):
            name = None
            if forward and loom['due'] and namer is not None:
                try:
                    name = namer()   # door/wall detector, run only now (conditional inference)
                except Exception:   # naming is optional; the warning itself does not depend on it
                    name = None
            label = (name if name in ('wall', 'door') else 'unknown') if forward else 'close'
            self.loom_announced = now
            if flat_close and not loom['due']:
                self.close_surface_at = now
            reason = f"time to contact {loom['ttc']:.1f} s" if loom['due'] else 'view became one featureless surface after approach'
            alerts.append({'id': self.next_alert, 'label': label, 'direction': 'center', 'facing': 'forward' if forward else 'unknown',
                           'closer': True, 'kind': 'looming', 'priority': 'high', 'reason': reason,
                           'text': phrase(label, 'center', language, forward), 'language': language})
            self.next_alert += 1
            self.stats['alerts'] += 1
        return alerts, {k: loom[k] for k in ('ttc', 'frames')}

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

    def update(self, detections, width, height, captured_at, language='en', forward=False, poses=None, motion=None,
               namer=None, floor_check=None, expansion=None, degraded=None):
        """One analysed frame. ``poses``: pose-model people for this frame (None = pose unavailable,
        persons are then accepted on detector confidence alone). ``motion``: CameraMotion.update()
        for this frame (None = unknown: no "getting closer" claims). ``degraded``: the frame's quality issue
        ('blur' or 'motion_blur') when it is blurred but bright: it is analysed all the same (2026-11-23: blurred
        frames used to be skipped, so walking with a phone lost named warnings), and the two-frame confirmation
        still applies."""
        from backend.integration.motion import steady as camera_steady
        if self.last_frame is not None and captured_at - self.last_frame > STALE_GAP:
            self.reset()  # stalled stream: earlier detections describe an old scene
        interval = None if self.last_frame is None else captured_at - self.last_frame
        self.last_frame = captured_at
        self.factor = view_factor(width, height)
        self.stats['degraded' if degraded else 'usable'] += 1
        limited = self.view_limited(captured_at, degraded)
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
        surfaces = [normalized_box(d.box, width, height) for d in detections
                    if d.label in SURFACES and float(d.confidence) >= SURFACE_CONFIDENCE]
        for detection in sorted(detections, key=lambda d: -float(d.confidence)):
            box = normalized_box(detection.box, width, height)
            confidence = float(detection.confidence)
            size = area(box)
            entry = {'label': detection.label, 'confidence': round(confidence, 2), 'position': direction(box, self.factor),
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
                elif kind != 'near' and not in_path(box, self.factor):
                    entry['decision'] = 'outside_forward_area'
                else:
                    entry['decision'] = 'candidate'
                    entry['kind'] = 'near_field' if kind == 'near' else 'named'
                    entry['on_surface'] = kind not in SURFACES and kind != 'near' and on_surface(box, surfaces)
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
            track.history.append((area(box), steady, truncated(box), box[3]))
            track.on_surface = bool(entry.get('on_surface'))
            matched.add(track.id)
            entry['track'] = track.id
        if self.mentioned:
            self._apply_mentions(captured_at)
        obstacles, due = [], []
        for track in self.tracks:
            if track.id not in matched:
                continue
            entry = next(c for c in candidates if c.get('track') == track.id)
            if sum(track.hits) < CONFIRM_HITS:
                entry['decision'] = f'confirming {sum(track.hits)}/{CONFIRM_HITS}'
                continue
            where = direction(track.box, self.factor)
            obstacles.append({'label': track.label, 'direction': where, 'track': track.id,
                              'kind': 'near_field' if track.label == 'near' else 'named'})
            closer, why = self._closer(track)
            if why:
                entry['growth'] = why
            risk, reason = self._risk(track, forward)
            entry['risk'], entry['risk_reason'] = risk, reason
            obstacles[-1]['risk'] = risk
            if track.label == 'near' and track.announced_area is None and self.near_announced is not None \
                    and self.near_seen is not None and captured_at - self.near_announced <= NEAR_COOLDOWN:
                # Same close-up situation continuing (its box grows and jumps, so tracks are unstable).
                track.announced_area = area(track.box)
                entry['decision'] = 'already_announced'
            elif risk != 'high' and not (closer and track.announced_area is not None):
                # Seen, but not a reason to speak: watched (medium) or quiet (low). It is announced if it later
                # becomes high (an escalation), never just because it is still in view.
                entry['decision'] = 'watching' if risk == 'medium' else 'silent'
            elif track.announced_area is None or closer:
                due.append((track, where, closer, entry))
            else:
                entry['decision'] = 'already_announced'
        # Important first: approaching, then very close, then centre, then larger boxes. One warning
        # per frame, and a new named object waits WARNING_GAP after the previous one (escalations and
        # "very close" do not wait). The rest stay unannounced and are spoken later only if still high
        # risk (a warning is never marked announced unless it was actually sent).
        due.sort(key=lambda item: (not item[2], item[0].label != 'near', item[1] != 'center', -area(item[0].box)))
        alerts, texts = [], set()
        for track, where, closer, entry in due:
            floor = track.label in FLOOR_WORDING and not track.on_surface and track.box[3] >= FLOOR_CONTACT
            if floor:
                # "On the floor" only with a segmented floor surface at its base (not from the class label).
                try:
                    floor = bool(floor_check(track.box)) if floor_check is not None else False
                except Exception:
                    floor = False
                entry['floor_seen'] = floor
            text = phrase(track.label, where, language, forward, closer, floor=floor)
            if text in texts:  # same sentence twice in one frame (e.g. two chairs): say it once
                track.announced_area = area(track.box); track.approach_announced |= closer
                entry['decision'] = 'merged_with_identical_warning'
                continue
            if alerts:
                entry['decision'] = 'queued_next_frame'
                continue
            if self.user_turn and not closer:
                entry['decision'] = 'held_user_turn'
                continue
            if not closer and track.label != 'near' and self.last_named is not None                     and captured_at - self.last_named < WARNING_GAP:
                entry['decision'] = 'queued_after_recent_warning'
                continue
            if not closer and track.label != 'near' and captured_at - self.named_said.get((track.label, where), -1e9) < NAMED_REANNOUNCE:
                # Same words said moments ago for (very likely) the same object: its track was lost and re-created.
                track.announced_area = area(track.box)
                entry['decision'] = 'same_warning_said_recently'
                continue
            if track.label == 'near' and self._named_ahead_recently(captured_at):
                track.announced_area = area(track.box); self.near_announced = captured_at
                entry['decision'] = 'covered_by_named_warning'
                continue
            texts.add(text)
            track.approach_announced |= closer
            # The size it is announced at: the largest of its last three boxes, so a momentarily small detection (e.g.
            # at the end of the user's turn, 2026-11-28) never turns ordinary box jitter into "getting closer".
            track.announced_area = max([area(track.box)] + [item[0] for item in list(track.history)[-3:]])
            entry['decision'] = 'alert_closer' if closer else 'alert'
            if track.label == 'near':
                self.near_announced = captured_at
            else:
                self.last_named = captured_at
                self.named_said[(track.label, where)] = captured_at
                if where == 'center':
                    self.ahead_named_at = captured_at
            alerts.append({'id': self.next_alert, 'label': track.label, 'direction': where,
                           'facing': 'forward' if forward else 'unknown', 'closer': closer,
                           'kind': 'near_field' if track.label == 'near' else 'named',
                           'priority': 'high', 'reason': entry.get('risk_reason'), 'text': text, 'language': language})
            self.next_alert += 1
            self.stats['alerts'] += 1
        if any(t.label == 'near' for t in self.tracks if t.id in matched):
            self.near_seen = captured_at
        elif self.near_seen is not None and captured_at - self.near_seen > NEAR_COOLDOWN:
            self.near_announced = None  # the close-up situation ended: a new one is announced again
        if expansion is not None:
            bright_interval = None if self.last_bright is None else captured_at - self.last_bright
            surface_alerts, loom = self._surface(expansion, bright_interval, forward, captured_at, language, namer)
            if not alerts:
                alerts += surface_alerts
        else:
            loom = self._looming(motion, interval, forward, captured_at)
            loom = {k: loom[k] for k in ('ttc', 'frames', 'due')}
            if loom.pop('due') and not alerts and (self.loom_announced is None or captured_at - self.loom_announced > LOOM_COOLDOWN):
                name = None
                if namer is not None:
                    try:
                        name = namer()   # door/wall detector, run only now (conditional inference)
                    except Exception:   # naming is optional; the warning itself does not depend on it
                        name = None
                label = name if name in ('wall', 'door') else 'unknown'
                self.loom_announced = captured_at
                alerts.append({'id': self.next_alert, 'label': label, 'direction': 'center', 'facing': 'forward', 'closer': True,
                               'kind': 'looming', 'priority': 'high', 'reason': f"time to contact {loom['ttc']:.1f} s",
                               'text': phrase(label, 'center', language, True), 'language': language})
                self.next_alert += 1
                self.stats['alerts'] += 1
        camera = None
        if motion is not None:
            camera = {'steady': steady, 'reliable': bool(motion.get('reliable')), 'reason': motion.get('reason'),
                      **{key: motion[key] for key in ('shift', 'scale', 'rotation_deg') if key in motion}}
        return {'status': 'active', 'reason': None, 'facing': 'forward' if forward else 'unknown', 'degraded': degraded,
                'limited': limited,
                'obstacles': obstacles, 'alerts': alerts, 'candidates': candidates[:8], 'stats': dict(self.stats),
                'camera': camera, 'person_check': 'pose' if poses is not None else 'detector_only',
                'looming': loom, 'hazard': self._summary(candidates, obstacles, alerts, forward, expansion)}

    @staticmethod
    def _summary(candidates, obstacles, alerts, forward, expansion):
        """Why this frame did or did not produce a warning (Diagnostics): detected -> proximity -> confirmed -> alert."""
        high = [o for o in obstacles if o.get('risk') == 'high']
        silent = None
        if not alerts:
            silent = ('camera_direction_unknown' if not forward and any(c.get('risk_reason') == 'direction_unknown' for c in candidates) else
                      'no_proximity_evidence' if obstacles and not high else
                      'already_announced_or_cooling_down' if high else
                      'nothing_detected' if not candidates else 'nothing_in_the_way')
        return {'detected': len([c for c in candidates if c.get('decision') != 'not_obstacle_class']),
                'with_proximity_evidence': [o['label'] for o in obstacles if o.get('risk') in ('high', 'medium')],
                'confirmed_hazards': [o['label'] for o in high], 'alerts': [a['id'] for a in alerts], 'why_silent': silent,
                'expansion': expansion and {k: expansion.get(k) for k in ('scale', 'response', 'std', 'flat', 'reliable')}}

    def _risk(self, track, forward):
        """('high'|'medium'|'low', reason). Only 'high' is spoken. Interpretable rules, see the constants."""
        if track.label == 'near':
            return 'high', 'very_close'
        if not forward:
            return 'low', 'direction_unknown'      # the user did not say the camera faces where they walk
        if track.on_surface:
            return 'low', 'on_furniture'           # e.g. a bag on a table
        box = angular(track.box, self.factor)       # portrait phone frames: same viewing angles as landscape
        contact = box[3]
        if contact < FLOOR_CONTACT:
            return 'low', 'far_or_raised'           # floor contact high in the view: far away, or on a shelf
        reach = min(box[2], CORRIDOR[1]) - max(box[0], CORRIDOR[0])
        if reach < min(CORRIDOR_OVERLAP, 0.5 * (box[2] - box[0])):   # narrow objects: half inside
            return 'low', 'beside_path'             # near, but its base is not in the corridor straight ahead
        if self._approaching(track):
            return 'high', 'approaching'
        level = floor_proximity(contact)   # same rule as distance answers (spatial.py)
        if level == 'near':
            return 'high', 'near'
        if level == 'fairly_close':
            return 'medium', 'may_become_relevant'
        return 'low', 'far'

    def _approaching(self, track):
        """Grew AND its floor contact moved down over three steady, uncut frames (a pan or tilt does not do both)."""
        recent = list(track.history)[-3:]
        if len(recent) < 3 or not all(item[1] for item in recent) or any(item[2] for item in recent):
            return False
        areas, contacts = [item[0] for item in recent], [item[3] for item in recent]
        consistent = areas[0] <= areas[1] * 1.05 and areas[1] <= areas[2] * 1.05
        return consistent and areas[2] >= APPROACH_GROWTH * areas[0] and (contacts[2] - contacts[0]) * self.factor >= APPROACH_DROP

    def _looming(self, motion, interval, forward, now, expansion=None):
        """The forward view expands consistently: the latest time-to-contact estimate, once 3 recent frames agree.

        Uses only the measured background motion (features inside detected objects are excluded). A pan,
        a rotation or a frame that does not expand (contrary evidence) restarts it; a frame whose motion
        could not be measured (e.g. tracking lost on a plain door) is skipped without erasing the evidence;
        evidence older than LOOM_WINDOW seconds expires. The latest estimate is used because a median of
        older frames lagged the true time to contact by about 0.6 s (measured, docs/evaluation/OBSTACLE_AWARENESS.md §9)."""
        import math
        if expansion is not None:
            # Dense whole-view expansion (plain walls and doors; also blurred close-ups). Any declared direction:
            # without one, only "something is close" is said (no name, no direction).
            if expansion.get('reliable') and interval and interval > 0:
                scale = float(expansion['scale'])
                if scale >= EXPANDED:
                    self.expanded_at = now
                if scale >= LOOM_MIN_SCALE:
                    self.loom.append((now, interval / math.log(scale)))
                elif scale < 1.01:
                    self.loom.clear()     # contrary evidence: the view is not expanding
            window = min(LOOM_WINDOW_MAX, max(LOOM_WINDOW, 2.6 * (interval or 0.4)))
            while self.loom and now - self.loom[0][0] > window:
                self.loom.popleft()
            if len(self.loom) < LOOM_FRAMES_DENSE:
                return {'due': False, 'ttc': None, 'frames': len(self.loom)}
            ttc = self.loom[-1][1]
            return {'due': ttc <= LOOM_TTC_DENSE, 'ttc': round(ttc, 2), 'frames': len(self.loom)}
        if not forward or motion is None:
            self.loom.clear()
            return {'due': False, 'ttc': None, 'frames': 0}
        if motion.get('reliable'):
            expanding = (motion.get('shift', 1.0) <= 0.05 and abs(motion.get('rotation_deg', 99.0)) <= 3.0
                         and motion.get('scale', 1.0) >= LOOM_MIN_SCALE and interval and interval > 0)
            if not expanding:
                self.loom.clear()
            else:
                self.loom.append((now, interval / math.log(motion['scale'])))
        while self.loom and now - self.loom[0][0] > LOOM_WINDOW:
            self.loom.popleft()
        if len(self.loom) < LOOM_FRAMES:
            return {'due': False, 'ttc': None, 'frames': len(self.loom)}
        ttc = self.loom[-1][1]
        return {'due': ttc <= LOOM_TTC, 'ttc': round(ttc, 2), 'frames': len(self.loom)}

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
# Spoken to the user in the first person, briefly; the camera is named only when the user must act on it.
# Keep identical to web/dashboard/src/i18n.ts NOTICES (the browser speaks them with a local voice).
NOTICES = {
    'test': {'en': 'This is a test of the warning sound.',
             'fr': "Ceci est un test du son d'alerte.",
             'ar': 'هذه تجربة لصوت التنبيه.'},
    'limited_dark': {'en': "It's too dark for me to see. I can't warn you about obstacles.",
                     'fr': "Il fait trop sombre, je ne vois rien. Je ne peux pas signaler les obstacles.",
                     'ar': 'المكان مظلم جدًا ولا أستطيع الرؤية. لا يمكنني تنبيهك إلى العوائق.'},
    'limited_blur': {'en': "My view is blurry. Please hold the camera steady.",
                     'fr': 'Ma vue est floue. Tenez la caméra immobile, s’il vous plaît.',
                     'ar': 'الرؤية غير واضحة. ثبّت الكاميرا من فضلك.'},
    # A plain surface or a dazzled camera fills the view for several seconds: what is ahead cannot be seen.
    'limited_plain': {'en': "I can only see a plain surface. I can't see what is ahead.",
                      'fr': 'Je ne vois qu’une surface unie. Je ne peux pas voir ce qu’il y a devant.',
                      'ar': 'لا أرى سوى سطح أملس. لا أستطيع رؤية ما أمامك.'},
    'limited_bright': {'en': "The light is too bright for me to see.",
                       'fr': 'La lumière est trop forte, je ne vois rien.',
                       'ar': 'الضوء قوي جدًا ولا أستطيع الرؤية.'},
    'limited_stalled': {'en': "I'm not getting new images. Please check the camera.",
                        'fr': 'Je ne reçois plus d’images. Vérifiez la caméra, s’il vous plaît.',
                        'ar': 'لا تصلني صور جديدة. تحقّق من الكاميرا من فضلك.'},
    'restored': {'en': 'I can see again.', 'fr': 'Je vois de nouveau.', 'ar': 'عادت الرؤية.'},
    # Session and question state: a blind user must not depend on the screen to know these.
    'ready': {'en': "I'm listening. Ask me anything.", 'fr': 'Je vous écoute. Posez votre question.',
              'ar': 'أنا أستمع إليك. اسألني ما تشاء.'},
    'not_heard': {'en': "Sorry, I didn't catch that. Please ask again.", 'fr': 'Pardon, je n’ai pas compris. Pouvez-vous répéter ?',
                  'ar': 'عذرًا، لم أفهم. أعد السؤال من فضلك.'},
    'view_dark': {'en': "It's too dark for me to see right now.", 'fr': 'Il fait trop sombre pour que je voie en ce moment.',
                  'ar': 'المكان مظلم جدًا ولا أستطيع الرؤية الآن.'},
    'view_unclear': {'en': "I can't see clearly right now. Hold the camera steady and ask again.",
                     'fr': 'Je ne vois pas bien en ce moment. Tenez la caméra immobile et reposez la question.',
                     'ar': 'لا أرى بوضوح الآن. ثبّت الكاميرا وأعد السؤال.'},
    'view_none': {'en': "I'm not getting images from the camera. Please check it and ask again.",
                  'fr': 'Je ne reçois pas d’images de la caméra. Vérifiez-la et reposez la question.',
                  'ar': 'لا تصلني صور من الكاميرا. تحقّق منها وأعد السؤال.'},
    'failed': {'en': 'Sorry, something went wrong. Please ask again.', 'fr': 'Désolé, un problème est survenu. Reposez la question.',
               'ar': 'عذرًا، حدث خطأ. أعد السؤال من فضلك.'},
    'busy': {'en': "I'm still working on your last question.", 'fr': 'Je traite encore votre question précédente.',
             'ar': 'ما زلت أعالج سؤالك السابق.'},
    'listening_paused': {'en': "I've stopped listening after several problems. Press Ask to try again.",
                         'fr': "J'ai arrêté d'écouter après plusieurs problèmes. Appuyez sur Parler pour réessayer.",
                         'ar': 'توقفت عن الاستماع بعد عدة مشكلات. اضغط زر اسأل للمحاولة من جديد.'},
    'mic_unavailable': {'en': "I can't use the microphone. Please check its permission.",
                        'fr': "Je ne peux pas utiliser le micro. Vérifiez son autorisation.",
                        'ar': 'لا أستطيع استخدام الميكروفون. تحقّق من الإذن من فضلك.'},
    'camera_stopped': {'en': 'The camera has stopped. I can no longer see.', 'fr': "La caméra s'est arrêtée. Je ne vois plus rien.",
                       'ar': 'توقفت الكاميرا. لم أعد أستطيع الرؤية.'},
    'no_memory': {'en': "I don't remember seeing anything like that.", 'fr': "Je ne me souviens pas d'avoir vu cela.",
                  'ar': 'لا أتذكر أنني رأيت شيئًا كهذا.'},
    'on_battery': {'en': 'Your computer is running on battery, so my answers may be slow. Plug in the charger for faster answers.',
                   'fr': "L'ordinateur fonctionne sur batterie, mes réponses peuvent être lentes. Branchez le chargeur pour des réponses plus rapides.",
                   'ar': 'الحاسوب يعمل على البطارية، لذلك قد تتأخر إجاباتي. صِل الشاحن لإجابات أسرع.'},
    # Said by the phone when the laptop is unreachable: the app fetches these while connected (natural voice) and
    # keeps them; same texts as web appStrings.ts CLIENT_NOTICES.
    'connection_lost': {'en': "I've lost the connection to the laptop. I can't warn you about obstacles.", 'fr': "J'ai perdu la connexion avec l'ordinateur. Je ne peux pas signaler les obstacles.",
                       'ar': 'انقطع الاتصال بالحاسوب. لا يمكنني تنبيهك إلى العوائق.'},
    'connection_restored': {'en': "I'm connected to the laptop again.", 'fr': "Je suis de nouveau connecté à l'ordinateur.",
                           'ar': 'عاد الاتصال بالحاسوب.'},
}
