"""Task-aware answer instructions: what kind of question is this (en/fr/ar)?

Explicit keyword heuristics, evaluated in tools/integration/evaluate_answers.py.
Unrecognised questions get the default: answer the exact question briefly.
"""
import re

from backend.integration.memory import normalized

DESCRIBE = re.compile(r"\b(describe|description|look around|tell me (about|everything)|decri|decrire|decrivez)\w*|(^|\s)(صف|وصف|اوصف)(\s|$|[؟?.])")
PATH = re.compile(r"\b(path|in (my|the) way|way (ahead|forward)|walk|walking|cross|traverser|obstacles?|obstruct\w*|block\w*|bump|go (forward|ahead|straight)|move (forward|ahead)|"
                  r"chemin|passage|avancer|marcher|degage\w*|bloqu\w*|obstacle)\b|طريق|عائق|عوائق|امشي|المشي|اتقدم|التقدم|ممر|اعبر|العبور")
DISTANCE = re.compile(r"\b(how far|distance|how close|meters?|metres?|feet|steps|a quelle distance|loin|proche)\b|كم يبعد|مسافة|بعيد|قريب|متر")

BRIEF = ("Answer the exact question first in one short sentence (under 15 words). "
         "Mention only what the question asks about.")
DESCRIBE_TEXT = ("The user explicitly asked for a description: up to three short sentences, "
                 "most useful first (obstacles, people, doors, signs), no decor or colours unless asked. "
                 "Give positions in the image (left, centre, right), never nearness or distance to the user.")
DISTANCE_TEXT = ("Distance question: no calibrated depth sensor is available. Your answer MUST begin by saying, in the answer "
                 "language, that the distance is unknown. Never give metres, feet or steps. After that you may add one obvious "
                 "relative observation, such as that it fills much of the view.")
PATH_TEXT = ("Path/obstacle question. First look at the lower centre of the image, the floor area someone walking forward would cross. "
             "If furniture, a person, a box or another object is there, name the object and its position and say the path appears obstructed. "
             "Only if that area is visibly empty, say you do not see an obstacle in the visible area but cannot confirm the path is clear. "
             "Never say the path is clear or safe, and never tell the user whether they can walk or move: report only what you see.")


# --- Deterministic layers around the 4B VLM (measured unreliable on these cases) ---

VIEW = {'en': {'center': 'in the centre of the camera view', 'left': 'on the left of the camera view', 'right': 'on the right of the camera view'},
        'fr': {'center': "au centre de l'image", 'left': "à gauche de l'image", 'right': "à droite de l'image"},
        'ar': {'center': 'في وسط الصورة', 'left': 'في يسار الصورة', 'right': 'في يمين الصورة'}}
AHEAD = {'en': {'center': 'directly ahead', 'left': 'ahead, to the left', 'right': 'ahead, to the right'},
         'fr': {'center': 'juste devant vous', 'left': 'devant vous, à gauche', 'right': 'devant vous, à droite'},
         'ar': {'center': 'أمامك مباشرة', 'left': 'أمامك إلى اليسار', 'right': 'أمامك إلى اليمين'}}
OBSTRUCTED = {'en': 'There is {label} {where}. The path appears obstructed.',
              'fr': 'Il y a {label} {where}. Le passage semble obstrué.',
              'ar': 'يوجد {label} {where}. يبدو أن الطريق معاق.'}
NO_OBSTACLE = {'en': "I don't see an obstacle in the visible area, but I can't confirm the path is clear.",
               'fr': "Je ne vois pas d'obstacle dans la zone visible, mais je ne peux pas confirmer que le passage est libre.",
               'ar': 'لا أرى عائقًا في المنطقة المرئية، لكن لا يمكنني التأكد من أن الطريق خالٍ.'}
NO_SAFETY = {'en': "I can't judge safety from the camera image.",
             'fr': "Je ne peux pas juger la sécurité à partir de l'image.",
             'ar': 'لا يمكنني الحكم على السلامة من صورة الكاميرا.'}
UNKNOWN_DISTANCE = {'en': 'The distance is unknown.', 'fr': 'La distance est inconnue.', 'ar': 'المسافة غير معروفة.'}
UNKNOWN_MARK = re.compile(r"unknown|can(not|'t) (tell|know|measure|determine|estimate)|inconnue|impossible de (savoir|mesurer)|غير معروفة|لا يمكن(ني)? (معرفة|تحديد|قياس)", re.I)
DISTANCE_NUMBER = re.compile(r"\d+(?:[.,]\d+)?\s*(m\b|meters?|metres?|mètres?|feet|ft\b|steps?|pas\b|cm\b)|متر|أمتار|خطوات|خطوة", re.I)
# Safety/movement verdicts in any of the three languages...
SAFETY_WORDS = re.compile(r"\bsafe(ly|ty)?\b|\bdanger\w*|\bsûr(e|ement)?\b|sécurit\w*|sans risque|آمن|بأمان|أمان|سلامة|خطر|خطير", re.I)
MOVEMENT = re.compile(r"\b(you )?(can|cannot|can't|may|should|shouldn't)( not)? (safely )?(walk|move|go|proceed|cross|continue)\b|"
                      r"\b(vous )?(pouvez|ne pouvez pas|devez|ne devez pas) (avancer|marcher|passer|traverser|continuer)|"
                      r"يمكنك (المشي|التقدم|العبور)|لا يمكنك (المشي|التقدم|العبور)", re.I)
# ...except an explicit refusal to judge.
REFUSAL = re.compile(r"(can't|cannot|can not|unable to|not able to) (judge|determine|confirm|assess|tell)[^.]{0,40}(safe|safety)|"
                     r"(ne peux pas|impossible de) (juger|confirmer|évaluer|dire)[^.]{0,40}(sécurité|sûr)|"
                     r"(لا أستطيع|لا يمكنني|لا يمكن) (تقييم|الحكم|التأكد|تأكيد)[^.]{0,40}(سلامة|أمان|آمن)", re.I)


def reported_obstacles(live_objects):
    """Obstacle-class detections whose position suggests the forward path (question zone)."""
    found = []
    for o in live_objects or []:
        box = o.get('box')
        if o.get('obstacle_class') and (o.get('lower_centre') or (
                box and 0.25 <= (box[0] + box[2]) / 2 <= 0.75 and box[3] >= 0.5)):
            found.append(o)
    # Strict path-zone objects first, then most central, lowest (nearest the bottom edge), most confident.
    return sorted(found, key=lambda o: (not o.get('lower_centre'), o['position'] != 'center',
                                        -(o.get('box') or [0, 0, 0, 0])[3], -o['confidence']))


def path_answer(live_objects, language, forward=False):
    """Deterministic factual path answer from same-frame detections, or None."""
    from backend.integration.awareness import LABELS, LANG_INDEX
    obstacles = reported_obstacles(live_objects)
    if not obstacles:
        return None
    language = language if language in OBSTRUCTED else 'en'
    first = obstacles[0]
    name = LABELS[first['label']][LANG_INDEX[language]]
    if language == 'en':
        name = ('an ' if name[0].lower() in 'aeiou' else 'a ') + name.lower()
    elif language == 'fr':
        name = name[0].lower() + name[1:]
    where = (AHEAD if forward else VIEW)[language][first['position']]
    return OBSTRUCTED[language].format(label=name, where=where)


def guard(answer, question, language, live_objects=None, forward=False):
    """Enforce the non-negotiable rules on any VLM answer. Returns (answer, changed)."""
    language = language if language in NO_SAFETY else 'en'
    intents = question_intents(question)
    unsafe = (SAFETY_WORDS.search(answer) and not REFUSAL.search(answer)) or MOVEMENT.search(answer)
    if unsafe:
        if 'path' in intents:
            return path_answer(live_objects, language, forward) or NO_OBSTACLE[language], True
        return NO_SAFETY[language], True
    if 'distance' in intents:
        if DISTANCE_NUMBER.search(answer):
            return UNKNOWN_DISTANCE[language], True
        if not UNKNOWN_MARK.search(answer):
            return UNKNOWN_DISTANCE[language] + ' ' + answer, True
    return answer, False


def question_intents(question):
    text = normalized(question)
    intents = []
    if DISTANCE.search(text):
        intents.append('distance')
    if PATH.search(text):
        intents.append('path')
    if DESCRIBE.search(text):
        intents.append('describe')
    return intents


def instructions(question, live_objects=None):
    """(context text, max answer tokens) for this question.

    ``live_objects``: same-frame detector output (see service.observe); used only
    to point a path question at reported obstacle-class objects in the lower centre.
    """
    intents = question_intents(question)
    parts = [] if 'describe' in intents else [BRIEF]
    if 'distance' in intents:
        parts.append(DISTANCE_TEXT)
    if 'path' in intents:
        parts.append(PATH_TEXT)
        # Looser than proactive alerts: a question about the path should also hear about
        # narrower/more distant obstacle-class objects whose centre is in the middle half.
        reported = sorted({o['label'] for o in live_objects or [] if o.get('obstacle_class') and (
            o.get('lower_centre') or ('box' in o and 0.25 <= (o['box'][0] + o['box'][2]) / 2 <= 0.75 and o['box'][3] >= 0.5))})
        if reported:
            parts.append("The detector reports possible obstacles in that area on this frame (some may be further away): "
                         + ", ".join(reported) + ". Verify them in the image; if confirmed, name the most central one.")
    if 'describe' in intents:
        parts.append(DESCRIBE_TEXT)
    return " ".join(parts), (160 if 'describe' in intents else 70)
