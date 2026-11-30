"""Spatial evidence for explicit distance questions ("How far is the door?"), shared with the warning logic.

Decision (2026-11-23, docs/evaluation/OBSTACLE_AWARENESS.md "Distance questions"): NO metric distance is given.
A browser camera exposes no focal length or depth (Safari gives JavaScript no LiDAR/ARKit depth), so
known-size geometry and monocular depth models could not be calibrated or validated here. Answers are
therefore:
* Level B, relative and evidence-based, using exactly the cues of the obstacle warnings (awareness.py):
  the object fills the view; its floor contact is low/high in a forward-facing view (objects that stand on
  the floor only); the same object grew with its base moving down over steady frames, or the whole view is
  expanding (looming) -> "seems to be getting closer" (never who moved).
* Level C, "I can see it, but I can't reliably tell how far away it is", whenever those cues are absent.
The VLM never produces the measurement; it is only used when the object is not detected (with the
existing unknown-distance guard).
"""
import re

from backend.integration.awareness import (AR_DEFINITE, AR_FEMININE, FR_DEFINITE, LABELS, LANG_INDEX, NEAR_FIELD, area,
                                           floor_proximity)
from backend.integration.memory import normalized

# Question words -> detector label ('door'/'wall' come from the YOLOE door/wall pass; 'obstacle' = anything in the way).
TARGETS = {
    'door': ('door', 'doorway', 'porte', 'باب', 'الباب', 'بوابة'),
    'wall': ('wall', 'mur', 'حائط', 'الحائط', 'جدار', 'الجدار', 'حيط', 'الحيط'),
    'chair': ('chair', 'chaise', 'كرسي', 'الكرسي'), 'couch': ('couch', 'sofa', 'canape', 'canapé', 'كنبة', 'اريكة', 'أريكة'),
    'dining table': ('table', 'طاولة', 'الطاولة'), 'bed': ('bed', 'lit', 'سرير', 'التخت', 'تخت'),
    'person': ('person', 'someone', 'somebody', 'man', 'woman', 'people', 'personne', 'quelqu', 'homme', 'femme',
               'شخص', 'الشخص', 'رجل', 'امرأة', 'حدا', 'احد'),
    'bottle': ('bottle', 'bouteille', 'قنينة', 'زجاجة', 'قارورة'), 'cup': ('cup', 'mug', 'tasse', 'كوب', 'فنجان'),
    'tv': ('tv', 'television', 'tele', 'télé', 'تلفزيون', 'شاشة'), 'laptop': ('laptop', 'ordinateur', 'حاسوب', 'لابتوب'),
    'backpack': ('bag', 'backpack', 'sac', 'حقيبة', 'شنطة'), 'suitcase': ('suitcase', 'valise', 'حقيبة سفر'),
    'refrigerator': ('fridge', 'refrigerator', 'frigo', 'réfrigérateur', 'ثلاجة', 'براد'),
    'car': ('car', 'voiture', 'سيارة'), 'bicycle': ('bicycle', 'bike', 'vélo', 'velo', 'دراجة'),
    'potted plant': ('plant', 'plante', 'نبتة', 'زرعة'), 'dog': ('dog', 'chien', 'كلب'), 'cat': ('cat', 'chat', 'قطة', 'بسة'),
    'obstacle': ('obstacle', 'something', 'it', 'that', 'quelque chose', 'عائق', 'العائق', 'شي', 'شيء'),
}
TARGETS = {label: tuple(normalized(w) for w in words) for label, words in TARGETS.items()}
SAME = {'backpack': {'backpack', 'handbag'}, 'person': {'person'}}
# Objects that stand on the floor: only for these is "floor contact low in a forward view" evidence of nearness.
FLOOR_STANDING = set(LABELS) | {'door', 'wall'}
# Nouns for labels outside the warning vocabulary: (English, French definite, Arabic indefinite, Arabic feminine).
EXTRA = {'door': ('door', 'La porte', 'باب', False), 'wall': ('wall', 'Le mur', 'جدار', False),
         'bottle': ('bottle', 'La bouteille', 'قنينة', True), 'cup': ('cup', 'La tasse', 'كوب', False),
         'tv': ('TV', 'La télé', 'تلفزيون', False), 'laptop': ('laptop', "L'ordinateur", 'حاسوب', False),
         'obstacle': ('obstacle', "L'obstacle", 'عائق', False)}


def target_of(question):
    """The object a distance question is about, 'obstacle' for an unnamed one, or None."""
    text = normalized(question)
    for label, words in TARGETS.items():
        if label == 'obstacle':
            continue
        for word in words:
            arabic = any('؀' <= c <= 'ۿ' for c in word)
            if (arabic and word.removeprefix('ال') in text) or (not arabic and re.search(r'(?<!\w)' + re.escape(word), text)):
                return label
    return 'obstacle' if any(re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', text) for w in TARGETS['obstacle']) else None


def proximity_level(box, forward, label=None, factor=1.0):
    """(level, basis) from the image alone; the same thresholds as the warnings (awareness.py).

    'very_close' (fills the view) / 'near' / 'fairly_close' / 'farther' / 'unknown'. Floor-contact levels only for
    objects that stand on the floor, seen by a camera declared (or detected) to face where the person walks."""
    if area(box) >= NEAR_FIELD:
        return 'very_close', 'fills_view'
    if label is not None and label not in FLOOR_STANDING:
        return 'unknown', 'not_on_floor'
    if not forward:
        return 'unknown', 'direction_unknown'
    from backend.integration.awareness import angular
    level = floor_proximity(angular(box, factor)[3])   # the warnings' own rule (awareness._risk), portrait-corrected
    return level, {'near': 'floor_contact_low', 'fairly_close': 'floor_contact_lower', 'farther': 'floor_contact_high',
                   'unknown': 'ambiguous'}[level]


def _nouns(label, language):
    """(definite noun for a sentence start, Arabic feminine?) in ``language``."""
    if label in LABELS:
        noun = LABELS[label][LANG_INDEX[language]]
        if language == 'en':
            return 'The ' + noun.lower(), False
        if language == 'fr':
            return FR_DEFINITE.get(noun, noun), False
        return AR_DEFINITE.get(noun, 'ال' + noun), noun in AR_FEMININE
    en, fr, ar, feminine = EXTRA.get(label, ('object', "L'objet", 'شيء', False))
    if language == 'en':
        return ('The ' if label != 'tv' else 'The ') + en, False
    if language == 'fr':
        return fr, False
    return ('ال' + ar if label != 'obstacle' else 'العائق'), feminine


LEVEL_TEXT = {
    'en': {'very_close': '{the} looks very close: it fills most of the view.', 'near': '{the} appears nearby.',
           'fairly_close': '{the} appears fairly close.', 'farther': '{the} appears farther away.',
           'unknown': "I can see {the_lower}, but I can't reliably tell how far away it is.",
           'closer': ' It seems to be getting closer.', 'caveat': " I can't measure the exact distance.",
           'not_seen': None},
    'fr': {'very_close': '{the} semble très proche et occupe presque toute la vue.', 'near': '{the} semble proche.',
           'fairly_close': '{the} semble assez proche.', 'farther': '{the} semble plus loin.',
           'unknown': 'Je vois {the_lower}, mais je ne peux pas savoir de façon fiable à quelle distance.',
           'closer': ' La distance semble diminuer.', 'caveat': ' Je ne peux pas mesurer la distance exacte.', 'not_seen': None},
    'ar': {'very_close': {False: 'يبدو {the} قريبًا جدًا، فهو يملأ معظم الصورة.', True: 'تبدو {the} قريبة جدًا، فهي تملأ معظم الصورة.'},
           'near': {False: 'يبدو {the} قريبًا.', True: 'تبدو {the} قريبة.'},
           'fairly_close': {False: 'يبدو {the} قريبًا نسبيًا.', True: 'تبدو {the} قريبة نسبيًا.'},
           'farther': {False: 'يبدو {the} أبعد.', True: 'تبدو {the} أبعد.'},
           'unknown': {False: 'أرى {the}، لكن لا أستطيع أن أعرف بدقة كم يبعد.', True: 'أرى {the}، لكن لا أستطيع أن أعرف بدقة كم تبعد.'},
           'closer': ' ويبدو أن المسافة تقل.', 'caveat': ' لا أستطيع قياس المسافة بدقة.', 'not_seen': None},
}
APPROACH_ONLY = {'en': "Something ahead seems to be getting closer quickly. I can't measure the exact distance.",
                 'fr': 'Quelque chose devant semble se rapprocher rapidement. Je ne peux pas mesurer la distance exacte.',
                 'ar': 'يبدو أن شيئًا أمامك يقترب بسرعة. لا أستطيع قياس المسافة بدقة.'}


def spatial_answer(evidence, target, language):
    """Deterministic answer from service.spatial() evidence, or None (object not detected: the VLM answers instead)."""
    language = language if language in LEVEL_TEXT else 'en'
    if not evidence or evidence.get('status') != 'ok':
        return None
    items = evidence.get('items') or []
    if not items:
        looming = evidence.get('looming') or {}
        if target == 'obstacle' and looming.get('recent'):
            return APPROACH_ONLY[language]
        return None
    order = {'very_close': 0, 'near': 1, 'fairly_close': 2, 'farther': 3, 'unknown': 4}
    item = min(items, key=lambda i: (order[i['level']], -area(i['box'])))
    the, feminine = _nouns(item['label'], language)
    words = LEVEL_TEXT[language]
    template = words[item['level']]
    if isinstance(template, dict):
        template = template[feminine]
    lower = the[0].lower() + the[1:] if language != 'ar' else the
    text = template.format(the=the, the_lower=lower)
    if language == 'en' and item['label'] == 'person':
        text = text.replace('how far away it is', 'how far away they are').replace(': it fills', ': they fill')
    closer = item.get('approaching') or ((evidence.get('looming') or {}).get('recent') and item['label'] in ('door', 'wall'))
    if closer and item['level'] != 'unknown':
        text += words['closer']
    if item['level'] != 'unknown':
        text += words['caveat']
    return text
