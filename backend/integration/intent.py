"""Task-aware answer instructions: what kind of question is this (en/fr/ar)?

Explicit keyword heuristics, evaluated in tools/integration/evaluate_answers.py.
Unrecognised questions get the default: answer the exact question briefly.
"""
import re

from backend.integration.memory import normalized

DESCRIBE = re.compile(r"\b(describe|description|look around|tell me (about|everything)|decri|decrire|decrivez)\w*|(^|\s)(صف|وصف|اوصف)(\s|$|[؟?.])")
PATH = re.compile(r"\b(path|in (my|the) way|way (ahead|forward)|walk|walking|cross|traverser|obstacles?|obstruct\w*|block\w*|bump|go (forward|ahead|straight)|move (forward|ahead)|"
                  r"chemin|passage|avancer|marcher|degage\w*|bloqu\w*|obstacle)\b|طريق|عائق|عوائق|امشي|المشي|اتقدم|التقدم|ممر|اعبر|العبور|"
                  # "Is there anything in front of me?", "what's directly ahead?", "quelque chose devant moi", "في شي قدامي"
                  # (2026-11-26 phone test: these were answered as general descriptions). A plain "what is in front of
                  # me?" / "qu'est-ce qu'il y a devant moi ?" / "شو في قدامي" stays a general question.
                  r"\b(anything|something)\b[^.?!]{0,25}\b(ahead|in front)\b|\b(directly|right|straight) ahead\b|"
                  r"\bwhat'?s ahead\b|\bwhat is ahead\b|"
                  r"\b(quelque chose|quoi que ce soit|rien)\b[^.?!]{0,25}\bdevant\b|\bjuste devant\b|"
                  r"(شي|شيء|اشي|حاجة)\s*(في\s*)?(قدام|كدام|امام)|(قدام|كدام|امام)\w*\s*(شي|شيء)|"
                  # "في ... قدامي؟" / "هل يوجد ... أمامي؟" (is there ... in front of me): Lebanese ق is often heard as ك
                  # (Whisper: "في شير كدامي" for "في شي قدامي", 2026-11-26). "شو في قدامي" (what is) does not start so.
                  r"^(هل\s+)?(في|فيه|فيي|يوجد|توجد)\s+\S+\s+(قدام|كدام|امام)")
DISTANCE = re.compile(r"\b(how far|distance|how close|meters?|metres?|feet|steps|a quelle distance|loin|proche|"
                      r"near me|close to me|nearby|getting closer|coming closer|approaching|se rapproche\w*|pres de moi)\b|"
                      r"كم يبعد|كم تبعد|مسافة|بعيد|قريب|متر|يقترب|تقترب|قديش بعيد")

# Written text (2026-11-28: "it announces every sign"): read only what is asked; a useful sign is named briefly.
TEXT_POLICY = ("Read written text aloud only when the question asks about text, a sign or a label. Otherwise do not read "
               "posters, screens, packaging or background text; at most name a room number, exit or direction sign in a "
               "few words when it helps the person find their way.")
BRIEF = ("Answer the exact question first in one short sentence (under 15 words). "
         "Mention only what the question asks about. " + TEXT_POLICY)
DESCRIBE_TEXT = ("The user explicitly asked for a description: up to three short sentences, "
                 "most useful first (things in the way, people, doors, useful signs), no decor or colours unless asked. "
                 + TEXT_POLICY + " "
                 "Give positions as allowed above, never nearness or distance to the user.")
DISTANCE_TEXT = ("Distance question: no calibrated depth sensor is available. Your answer MUST begin with the sentence "
                 "\"I can't tell how far away it is.\" in the answer language, spoken as I (never \"you can't tell\"). "
                 "Never give metres, feet or steps. "
                 "After that you may say where it is in the view (left, centre or right), but never call it close, near or far: "
                 "nearness is only reported from measured detector evidence, not from the image impression.")
PATH_TEXT = ("Path/obstacle question. First look at the lower centre of the image, the floor area someone walking forward would cross. "
             "If furniture, a person, a box or another object is there, name the object and its position and say it may be in the way. "
             "Only if that area is visibly empty, say you do not see anything in the way but cannot confirm the path is clear. "
             "Never say the path is clear or safe, and never tell the user whether they can walk or move: report only what you see.")
# Where things are, relative to whom. "Ahead"/"your left" is only true when the camera points where
# the person walks (declared by the user); otherwise only the position in the view is known.
FORWARD_TEXT = ("The person has said the camera points the way they are facing, so what you see is in front of them: "
                "you may say 'ahead', 'in front of you', 'on your left' and 'on your right'.")
UNKNOWN_FACING_TEXT = ("Which way the person faces compared with the camera is unknown (it may be held, set down or pointing elsewhere). "
                       "So start with 'I can see' (French 'Je vois', Arabic 'أرى') and say what is visible, with positions such as "
                       "'on the left', 'on the right' or 'in the middle', even if the question says 'in front of me' or 'ahead'. "
                       "Never say that nothing is there.")
LANGUAGE_STYLE = {
    'en': "Use plain, everyday English.",
    'fr': "Use natural spoken French and address the person as 'vous'.",
    'ar': ("Use simple Modern Standard Arabic that sounds natural when read aloud, and address the person directly "
           "(أمامك، على يسارك). Write numbers as digits."),
}


HISTORICAL_TEXT = ("This image was taken earlier; it is not what is in front of the person now. Speak in the past tense "
                   "('I saw', 'it said'; French 'j'ai vu', 'il indiquait'; Arabic 'رأيت', 'كان مكتوبًا') and never say "
                   "'ahead' or 'in front of you'.")


def spatial_text(forward, historical=False):
    if historical:
        return HISTORICAL_TEXT
    return FORWARD_TEXT if forward else UNKNOWN_FACING_TEXT


# --- Deterministic layers around the 4B VLM (measured unreliable on these cases) ---

# Camera direction unknown: only the position in the view (no "your left").
VIEW = {'en': {'center': 'in the middle', 'left': 'on the left', 'right': 'on the right'},
        'fr': {'center': 'au milieu', 'left': 'à gauche', 'right': 'à droite'},
        'ar': {'center': 'في الوسط', 'left': 'على اليسار', 'right': 'على اليمين'}}
AHEAD = {'en': {'center': 'directly ahead','left': 'ahead, on your left', 'right': 'ahead, on your right'},
         'fr': {'center': 'juste devant vous', 'left': 'devant vous, à gauche', 'right': 'devant vous, à droite'},
         'ar': {'center': 'أمامك مباشرة', 'left': 'أمامك، على يسارك', 'right': 'أمامك، على يمينك'}}
OBSTRUCTED = {'en': {True: "There's {label} {where}. It may be in your way.", False: 'I can see {label} {where}. It may be in your way.'},
              'fr': {True: 'Il y a {label} {where}. Le passage semble encombré.', False: 'Je vois {label} {where}. Le passage semble encombré.'},
              'ar': {True: 'يوجد {label} {where}. قد يعيق طريقك.', False: 'يوجد {label} {where}. قد يعيق طريقك.'}}
# Forward camera, object straight ahead (the user's wording, 2026-11-26): named even when it is not yet close.
AHEAD_CAREFUL = {'en': "There's {label} directly ahead of you. Be careful.",
                 'fr': 'Il y a {label} juste devant vous. Faites attention.',
                 'ar': 'يوجد {label} أمامك مباشرة. انتبه.'}
# A second, different object in the forward area: mentioned once, calmly.
ALSO = {'en': "There's also {label} {where}.", 'fr': 'Il y a aussi {label} {where}.', 'ar': 'ويوجد أيضًا {label} {where}.'}
ALSO_WHERE = {'en': {'center': 'ahead', 'left': 'on your left', 'right': 'on your right'},
              'fr': {'center': 'devant vous', 'left': 'à votre gauche', 'right': 'à votre droite'},
              'ar': {'center': 'أمامك', 'left': 'على يسارك', 'right': 'على يمينك'}}
# Lowest floor contact (image fraction) for an object to be named in a path ANSWER. Lower than the proactive warnings
# (awareness.in_path: 0.5 and floor contact near the bottom): asked before walking, a chair farther ahead is mentioned.
QUESTION_FLOOR = 0.4
NO_OBSTACLE = {'en': "I don't see anything in the way, but I can't confirm the path is clear.",
               'fr': "Je ne vois rien sur le passage, mais je ne peux pas confirmer qu'il est libre.",
               'ar': 'لا أرى شيئًا يعيق الطريق، لكن لا يمكنني التأكد من أنه خالٍ.'}
NO_SAFETY = {'en': "I can't tell you whether it's safe.",
             'fr': "Je ne peux pas dire si c'est sûr.",
             'ar': 'لا يمكنني الحكم على السلامة.'}
UNKNOWN_DISTANCE = {'en': "I can't tell how far away it is.", 'fr': 'Je ne peux pas savoir à quelle distance c’est.',
                    'ar': 'لا أستطيع معرفة المسافة.'}
UNKNOWN_MARK = re.compile(r"unknown|can(not|'t) (tell|know|measure|determine|estimate)|inconnue|impossible de (savoir|mesurer)|"
                          r"ne (peux|peut) pas (savoir|dire|mesurer|estimer)|غير معروفة|لا (يمكن(ني)?|أستطيع) (معرفة|تحديد|قياس)", re.I)
# Nearness to the user claimed from the image impression (measured: "The table is in front of you, close to your
# position" for an undetected table). Measured nearness comes only from spatial.py evidence, never through here.
NEARNESS = re.compile(r"\b(close|near|far)\s+(to|from)\s+(you|your)\b|\b(is|are|looks?|seems?|appears?|it's|very|quite|fairly)\s+"
                      r"(close|near|nearby|far)\b(?!\s+(to\s+)?(the|a|an)\b)|\bnearby\b|\bwithin (reach|arm)|(proche|près|loin) de (vous|toi)|"
                      r"\b(est|semble|sont|très|assez) (proche|près|loin)\b|قريب(ة)? (منك|جدا|جدًا)|بعيد(ة)? عنك|(يبدو|تبدو|هو|هي) (قريب|بعيد)", re.I)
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
                box and 0.25 <= (box[0] + box[2]) / 2 <= 0.75 and box[3] >= QUESTION_FLOOR)):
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

    def name(label):
        noun = LABELS[label][LANG_INDEX[language]]
        if language == 'en':
            return ('an ' if noun[0].lower() in 'aeiou' else 'a ') + noun.lower()
        return noun[0].lower() + noun[1:] if language == 'fr' else noun
    if forward and first['position'] == 'center':
        text = AHEAD_CAREFUL[language].format(label=name(first['label']))
    else:
        text = OBSTRUCTED[language][bool(forward)].format(label=name(first['label']),
                                                          where=(AHEAD if forward else VIEW)[language][first['position']])
    other = next((o for o in obstacles[1:] if o['label'] != first['label'] or o['position'] != first['position']), None)
    if forward and other is not None:
        text += ' ' + ALSO[language].format(label=name(other['label']), where=ALSO_WHERE[language][other['position']])
    return text


# A saved view never proves that something was NOT there (only some views are kept). End-to-end check 2026-11-28:
# "Did I see a horse?" answered from one unrelated saved view was "No, you did not see a horse." despite the prompt.
ABSENCE = re.compile(
    r"\b(you|i|we)\s+(did not|didn't|didnt|have not|haven't|never)\s+(see|seen|pass|passed|walk|notice|come across)|"
    r"\bno,?\s+(you|i|we)\s+(did not|didn't|have not|haven't)|\bthere\s+(was|were)\s+(no|not any)\b|"
    r"\b(vous n'avez|tu n'as|je n'ai|nous n'avons|on n'a)\s+(pas|jamais)\s+(vu|pass|croisé|aperçu)|"
    r"\bil n'y avait (pas|aucun|aucune|rien)|"
    r"لم\s*(أر|ار|ترَ|تر|ترى|نر|يكن هناك|تمر|أمر|نمر|تشاهد|أشاهد)|ما\s+(شفت|شفنا|شافت|مريت|مرقنا|مرقت|كان في)", re.IGNORECASE)


# A path answer claiming the way is clear, and the caveat that must accompany it (NO_OBSTACLE).
CLEAR_CLAIM = re.compile(r"\b(nothing|no (obstacles?|objects?))\b[^.]{0,30}\b(in (the|your) (way|path)|blocking|blocks|ahead)\b|"
                         r"\b(path|way|road|street|route) (is|looks|seems) (clear|free|empty)\b|\bno obstacles?\b|"
                         r"\b(rien|aucun obstacle)\b[^.]{0,30}\b(passage|chemin|bloque|devant|route)\b|"
                         r"\b(passage|chemin|route) (est|semble) (libre|dégagée?)\b|"
                         r"لا (يوجد|أرى|توجد) (شيء|شي|أي|عوائق|عائق)[^.]{0,20}(يعيق|يقطع|يسد|الطريق|طريق)|الطريق (خال|فارغ|سالك)", re.I)
CLEAR_CAVEAT = re.compile(r"can'?t confirm|cannot confirm|ne (peux|peut) pas confirmer|لا يمكنني التأكد|لا أستطيع التأكد", re.I)


def guard(answer, question, language, live_objects=None, forward=False, stored=False):
    """Enforce the non-negotiable rules on any VLM answer. Returns (answer, changed).

    ``stored``: the answer is about ONE saved view from earlier; then claiming that something was not there is
    replaced by the honest "no saved view clearly shows that" (memory.not_seen)."""
    language = language if language in NO_SAFETY else 'en'
    if stored and ABSENCE.search(answer):
        from backend.integration.memory import not_seen
        return not_seen(language), True
    intents = question_intents(question)
    unsafe = (SAFETY_WORDS.search(answer) and not REFUSAL.search(answer)) or MOVEMENT.search(answer)
    if unsafe:
        if 'path' in intents:
            return path_answer(live_objects, language, forward) or NO_OBSTACLE[language], True
        return NO_SAFETY[language], True
    if 'path' in intents and CLEAR_CLAIM.search(answer) and not CLEAR_CAVEAT.search(answer):
        # "Nothing blocks the road" without "I can't confirm it is clear" (fresh evaluation 2026-11-29, Arabic safety
        # question) reads as an all-clear: the fixed caveated sentence, or the detector's factual answer, replaces it.
        return path_answer(live_objects, language, forward) or NO_OBSTACLE[language], True
    if 'distance' in intents:
        if DISTANCE_NUMBER.search(answer):
            return UNKNOWN_DISTANCE[language], True
        sentences = re.split(r'(?<=[.!?؟])\s+', answer.strip())
        kept = [x for x in sentences if UNKNOWN_MARK.search(x) or not NEARNESS.search(x)]
        if len(kept) != len(sentences):
            answer = ' '.join(kept).strip()
            if not UNKNOWN_MARK.search(answer):
                answer = (UNKNOWN_DISTANCE[language] + ' ' + answer).strip()
            return answer, True
        if not UNKNOWN_MARK.search(answer):
            return UNKNOWN_DISTANCE[language] + ' ' + answer, True
    return answer, False


# --- Spoken style: remove picture-talk, and egocentric claims the evidence cannot support ---
# Measured (tools/integration/evaluate_answers.py, 28 cases): after the prompt change the 4B model still
# said "on the right side of the image" (2/28) and, with the camera direction unknown, "devant vous" /
# "على يسارك" / "in front of you" (3/24). These rewrites change only how a position is expressed, never
# what is said to be there. Applied per sentence, so streamed and final text match.
_PICTURE = {
    'en': [(r'\b(on|to) the (left|right)(?:-hand)? (?:side|part) of the (?:image|picture|photo|frame|view)\b', r'\1 the \2'),
           (r'\bin the (?:centre|center|middle) of the (?:image|picture|photo|frame|view)\b', 'in the middle'),
           (r'\b(?:in|on) (?:the|this) (?:image|picture|photo|frame)\b', ''),
           (r' of the (?:image|picture|photo|frame)\b', ''),
           (r'\bthe (?:image|picture|photo) shows\b', 'I can see'),
           (r'\b[Yy]ou (?:can )?see\b', 'there is')],
    'fr': [(r"\b(à) (gauche|droite) de l'(?:image|photo)\b", r'\1 \2'), (r"\bau (?:centre|milieu) de l'(?:image|photo)\b", 'au milieu'),
           (r"\b(?:sur|dans) (?:l'image|la photo)\b", '')],
    'ar': [(r'(على|في) (يمين|يسار) الصورة', r'\1 ال\2'), (r'في (?:وسط|منتصف) الصورة', 'في الوسط'), (r'في الصورة', '')],
}
# "Right"/"droit" that is not a side (2026-11-25, left/right reports): "a chair right in front of you" lost
# "in front of you" below and was spoken "a chair right." (a centred object heard as "right"); French "droit
# devant vous" became "droit", which sounds like "droite". Always said as "directly"/"juste" instead.
_NOT_A_SIDE = {
    'en': [(r'(?<!the )(?<!your )\b(?:right|straight) (?=(?:in front of|ahead)\b)', 'directly ')],
    'fr': [(r'\b(?:tout )?droit devant\b', 'juste devant')],
}
_EGOCENTRIC = {
    'en': [(r'\b(?:to|on) your (left|right)\b', r'on the \1'),
           (r'\bdirectly (?:in front of|ahead of) you\b', 'in the middle'),
           (r'\b(?:directly|straight|right) ahead\b', 'in the middle'),
           (r',? (?:in front of|ahead of) you\b', ''), (r'\bahead,? (?=(?:on|to) the)', ''), (r' ahead(?=[.,!?]|$)', '')],
    'fr': [(r'\bà votre (gauche|droite)\b', r'à \1'), (r'\bjuste devant vous\b', 'au milieu'), (r',? devant vous\b', '')],
    'ar': [(r'على (يسار|يمين)ك', r'على ال\1'), (r'أمامك\s+مباشرة', 'في الوسط'), (r'(?:^|\s)أمامك\s*[:،]?\s*', ' ')],
}


def spoken_style(text, language, forward=False):
    """Returns (text, changed). Picture-talk always; egocentric words only when the camera direction is unknown."""
    rules = (_PICTURE.get(language, []) + _NOT_A_SIDE.get(language, [])
             + ([] if forward else _EGOCENTRIC.get(language, [])))
    styled = text
    for pattern, replacement in rules:
        styled = re.sub(pattern, replacement, styled, flags=re.I)
    if styled == text:
        return text, False
    styled = re.sub(r'\s+([.,!?؟،:;])', r'\1', re.sub(r'[ \t]{2,}', ' ', styled)).strip()
    styled = re.sub(r'^[,،:]\s*', '', styled)
    return (styled[0].upper() + styled[1:] if styled else text), True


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


def instructions(question, live_objects=None, forward=False, language=None):
    """(context text, max answer tokens) for this question.

    ``live_objects``: same-frame detector output (see service.observe); used only
    to point a path question at reported obstacle-class objects in the lower centre.
    ``forward``/``language``: accepted for callers; the spatial rule itself (spatial_text) is placed
    by the caller right before the question, where the 4B model follows it best (measured).
    """
    intents = question_intents(question)
    parts = []
    if language in LANGUAGE_STYLE:
        parts.append(LANGUAGE_STYLE[language])
    if 'describe' not in intents:
        parts.append(BRIEF)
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
