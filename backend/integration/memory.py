"""Bounded multilingual query adapter for Mira's existing structured visual memory.

Heuristics are explicit and evaluated separately; this is not embedding/semantic
search. A historical selection is never used as fallback for a current question.
"""
import re
import unicodedata


# Whisper (especially Small) often writes Arabic numbers as words ("مائتان وأربعة"),
# which then never matched OCR digits and could silently select the wrong sign.
# Forms are after normalisation (hamza/diacritics removed). Values combine additively,
# as Arabic number phrases do; a unit directly before a hundred word multiplies it.
ARABIC_NUMBER_WORDS={
    'صفر':0,'واحد':1,'واحدة':1,'احد':1,'احدى':1,'اثنان':2,'اثنين':2,'اثنتان':2,'اثنتين':2,'اثنا':2,'اثني':2,
    'ثلاثة':3,'ثلاث':3,'اربعة':4,'اربع':4,'خمسة':5,'خمس':5,'ستة':6,'ست':6,'سبعة':7,'سبع':7,
    'ثمانية':8,'ثماني':8,'ثمان':8,'تسعة':9,'تسع':9,'عشرة':10,'عشر':10,
    'عشرون':20,'عشرين':20,'ثلاثون':30,'ثلاثين':30,'اربعون':40,'اربعين':40,'خمسون':50,'خمسين':50,
    'ستون':60,'ستين':60,'سبعون':70,'سبعين':70,'ثمانون':80,'ثمانين':80,'تسعون':90,'تسعين':90,
    # Levantine spoken forms (measured: "تلات دقايق" had no time window).
    'تلات':3,'تلاتة':3,'تلاته':3,'تلت':3,'تمان':8,'تماني':8,'تمانية':8,'تمنة':8,'تمن':8,'تسعة':9,'عشرة':10,
    'مائة':100,'مئة':100,'ماية':100,'مائتان':200,'مئتان':200,'مائتين':200,'مئتين':200,'ماتان':200,'ماتين':200,
}
for _unit,_value in (('ثلاث',3),('اربع',4),('خمس',5),('ست',6),('سبع',7),('ثمان',8),('ثماني',8),('تسع',9)):
    for _hundred in ('مائة','مئة'):ARABIC_NUMBER_WORDS[_unit+_hundred]=_value*100
# Fold keys exactly like normalized() (NFKD splits hamza carriers: مائتين -> مايتين).
ARABIC_NUMBER_WORDS={''.join(c for c in unicodedata.normalize('NFKD',key) if not unicodedata.combining(c)):value
                     for key,value in ARABIC_NUMBER_WORDS.items()}


def arabic_number_value(token):
    if token in ARABIC_NUMBER_WORDS:return ARABIC_NUMBER_WORDS[token],False
    if token.startswith('و') and token[1:] in ARABIC_NUMBER_WORDS:return ARABIC_NUMBER_WORDS[token[1:]],True
    return None,False


def arabic_numbers_to_digits(text):
    words=text.split(' ');output=[];run=[]
    def flush():
        if run:output.append(str(sum(run)));run.clear()
    for word in words:
        core=word.rstrip('؟?.,،!:؛')
        value,joined=arabic_number_value(core)
        if value is None or (joined and not run):
            flush();output.append(word);continue
        if value in (100,) and run and run[-1]<10 and not joined:run[-1]*=100
        else:run.append(value)
        if core!=word:flush();output[-1]+=word[len(core):]
    flush()
    return ' '.join(output)


def normalized(text):
    text=''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                 for c in unicodedata.normalize('NFKD',text.casefold()) if not unicodedata.combining(c))
    return arabic_numbers_to_digits(text) if any('؀'<=c<='ۿ' for c in text) else text


PAST=(r'\b(earlier|previous|previously|passed|remember|ago|was|were|(walk|walked|went|go|gone|drove) past|did .{0,60}(say|see|read|pass|notice)|(have|had) (i|we|you) (seen|passed|noticed)|did\b.{0,40}\bsigns?|before (now|this|that|i|we))\b',
      # 2026-11-29: imperfect "étais/étaient" and inverted "ai-je vu", "suis-je passé", "y avait-il" were current questions.
      r'\b(avant|precedent|precedente|souviens|je suis passe|je viens de passer|auparavant|tout a l.heure|etait|etais|etaient|avais|avait|disait|indiquait|affichait|montrait|ai vu|as vu|avons vu|avez vu|avez.vous vu|as.tu vu|ai.je (vu|croise|apercu)|suis.je passe|y avait.il)\b',
      # MSA plus Levantine past forms ("كان مكتوب", "مرقنا" = we passed, "شفنا" = we saw).
      # 2026-11-28: "شفت" (did you/I see) and "مريت" (I passed) for appearance questions ("شفت سيارة بيضاء؟").
      r'(قريت|قرات|قبل قليل|قبل شوي|من قبل|سابق|مررت|مررنا|مرقنا|مرقت|مرينا|مريت|رايت|شفنا|(?<![ء-ي])شفت(?:ها|ه|و|هن|هم|ن|ي)?(?![ء-ي])|تتذكر|مكتوبا|منذ|(?<![ء-ي])[وفش]?كان(?:ت|وا)?(?![ء-ي]))')   # كان as a word, or Lebanese "شكان" (شو كان); never inside المكان
TEXT=('sign','label','written','read','text','say','ecrit','panneau','lire','texte','inscrit','لافت','مكتوب','نص','اقرا','كتب',
      # a written number (2026-11-28: "شو كان رقم الغرفة…" heard as "رقم العرفة" lost the room word)
      'رقم','نمرة')
OBJECTS={
    'chair':('chair','chaise','كرسي'), 'couch':('sofa','couch','canape','اريكة'),
    'cup':('cup','tasse','كوب'), 'bottle':('bottle','bouteille','زجاجة'),
    'laptop':('laptop','ordinateur','حاسوب'), 'dining table':('table','طاولة'),
    'book':('book','livre','كتاب'), 'person':('person','personne','شخص'),
    'door':('door','porte','باب'),
}


def historical_intent(question):
    text=normalized(question)
    # A relative time ("two minutes ago", "il y a deux minutes", "قبل دقيقة") is history even when the verb was
    # misheard (2026-11-28: "مرقت حد كرسي…" heard as "مركة حدك كرسي قبل دقيقة…" was answered from the current view).
    return any(re.search(pattern,text) for pattern in PAST) or time_window(_folded_question(question),0.0) is not None


# A short continuation of the previous answer ("And the room number?", "Et le numéro ?", "والرقم؟",
# "What else did it say?"). Deliberately narrow: pronouns alone ("Is that a door?") are NOT follow-ups,
# because they usually point at something new in the current view.
FOLLOW_UP=re.compile(r"^\s*(and|also|what about|how about|et|aussi|quoi d.autre)\b|^\s*و(ال|ماذا|شو|كم|ما\s)|"
                     r"\b(numbers?|numero|what else|anything else|autre chose|quoi d.autre)\b|"
                     r"(^|\s)(رقم|الرقم|رقمها|رقمه|وبعد|ايضا|كمان)(\s|$|[؟?.])|ماذا ايضا|شو كمان")
# The question is clearly about the present view: never routed to an earlier sign.
NOW_WORDS=re.compile(r"\b(now|right now|in front|ahead|around me|maintenant|devant|autour)\b|الان|هلا|هلق|امامي|قدامي|حولي")


# "What signs did we pass?" / "Quels panneaux avons-nous vus ?" / "شو اللافتات اللي شفناها؟": list them all.
LIST_SIGNS=re.compile(r"\b(what|which|all|list|every)\b.{0,15}\b(signs|doors|notices)\b|\b(quels|quelles|tous les|toutes les)\b.{0,15}\b(panneaux|portes|affiches)\b|"
                      r"(اللافتات|لافتات|الابواب|ابواب|اللوحات)")


def list_intent(question):
    return bool(LIST_SIGNS.search(normalized(question)))


def follow_up_intent(question):
    text=normalized(question)
    return bool(FOLLOW_UP.search(text)) and not NOW_WORDS.search(text)


def choose(rows,question,now,visual=None):
    """Choose one scoped DB row, or None when a concrete requested term is absent.

    ``visual`` (service.visual_similarities): appearance similarity of the question's description to the embedded
    stored views. Then the best-matching view (plus the YOLO-label bonus) is chosen, or None when none reaches the
    acceptance score, never simply the newest view; views not embedded yet fall back to the object/time rules."""
    text=_folded_question(question)   # spoken numbers as digits ("five minutes" -> "5 minutes")
    recent=any(word in text for word in ('just','tout a l','viens','قبل قليل','للتو'))
    window=120 if recent else 900
    candidates=[row for row in rows if now-window<=row['captured_at']<=now+2]
    if not candidates:return None
    labels=[label for label,words in OBJECTS.items() if any(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',text) for word in words)]
    needs_text=any(word in text for word in TEXT)
    # 2026-11-28: "five minutes ago" / "قبل خمس دقايق" had no time filter here (digits only, no Lebanese plural), so
    # the newest view was chosen. Same parser and tolerance (max(60 s, 30%)) as sign memory.
    window=time_window(text,now)
    if window:
        start,end,consumed=window
        target=(start+end)/2
        candidates=[row for row in candidates if start<=row['captured_at']<=end]
        text=text.replace(consumed,' ')
    else:target=None
    numbers=re.findall(r'\d+',text)
    quoted=re.findall(r'["“«]([^"”»]{2,80})["”»]',text)
    # Specific room numbers or quoted text must actually occur in stored OCR.
    if numbers or quoted:
        candidates=[row for row in candidates
                    if all(term in re.findall(r'\d+',normalized(row.get('ocr_text',''))) for term in numbers)
                    and all(normalized(term) in normalized(row.get('ocr_text','')) for term in quoted)]
    if needs_text:
        candidates=[row for row in candidates if row.get('ocr_text','').strip()]
    if not candidates:return None
    if visual is not None and not needs_text and not numbers and not quoted:
        scores=visual['scores']
        embedded=[row for row in candidates if row['id'] in scores]
        if embedded:
            ranked=visual_scores([scores[row['id']] for row in embedded],
                                 [[item['label'] for item in row.get('objects',[])] for row in embedded],
                                 query_labels(visual['query']))
            best=max(range(len(embedded)),key=lambda i:(float(ranked[i]),embedded[i]['captured_at']))
            if float(ranked[best])>=visual['accept']:
                return {**embedded[best],'_via_visual':True}
            if target is not None:
                # The user said WHEN ("two minutes ago") and views exist then: Qwen examines the best-looking one of that
                # moment instead of giving up on a weak score (a misheard word, "extinuteur", scored 0.25). Safe: the
                # prompt says similarity is not proof, and an absence claim is replaced by the honest reply (intent.guard).
                return {**embedded[best],'_via_visual':True,'_weak':True}
        # No embedded view looks like the description. Views still waiting for their embedding count only when their
        # stored YOLO labels name the asked object; never the newest view by default (end-to-end check 2026-11-28:
        # an unrelated newest view led to "No, you did not see a horse").
        wanted=query_labels(visual['query'])
        pending=[row for row in candidates if row['id'] not in scores and wanted
                 and set(wanted)<={item['label'] for item in row.get('objects',[])}]
        return max(pending,key=lambda row:row['captured_at']) if pending else None
    def score(row):
        actual={item['label'] for item in row.get('objects',[])}
        return (sum(label in actual for label in labels),-abs(row['captured_at']-target) if target is not None else row['captured_at'],row['id'])
    matching=[row for row in candidates if any(label==item['label'] for label in labels for item in row.get('objects',[]))]
    if matching:candidates=matching
    elif labels and not needs_text:return None
    return max(candidates,key=score)


# ---------------------------------------------------------------------------
# Event memory (docs/evaluation/VISUAL_MEMORY.md): hybrid ranking over OCR sign events.
# Hard filters: time window, exact numbers/quoted text. Soft signals: event type,
# door relation, semantic similarity (only for specific content), OCR confidence,
# recency. Ordinals ("last", "before that", "first") are explicit.
# ---------------------------------------------------------------------------
NUMBER_WORDS = {
    'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    'a couple of': 2, 'a few': 3,
    'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9,
    'dix': 10, 'quelques': 3,
    'fifteen': 15, 'twenty': 20, 'thirty': 30, 'forty': 40, 'fifty': 50, 'sixty': 60,
    'quinze': 15, 'vingt': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50, 'soixante': 60,
}
MINUTES = r'(?:minutes?|mins?\b|min\b|دقائق|دقايق|دقيقة|دقيقه)'
# "10 seconds ago" (2026-11-25): seconds were not a time expression, so "10" was required to appear in the
# recorded text and a bottle read 10 s earlier was "not recorded" (or a sign containing "10" was quoted).
SECONDS = r'(?:seconds?|secs?\b|sec\b|secondes?|ثواني|ثوان|ثانية|ثانيه)'
UNSURE_BELOW = 0.85   # OCR confidence under which a quoted reading is said to be uncertain
DOOR_WORDS = ('door', 'room', 'office', 'classroom', 'lab', 'porte', 'salle', 'bureau', 'labo', 'باب', 'غرفة', 'غرفه',
              'قاعة', 'قاعه', 'مكتب', 'مختبر', 'صف', 'الباب', 'عالباب', 'بالباب', 'عباب', 'الغرفة', 'الغرفه')
EXIT_WORDS = ('exit', 'sortie', 'مخرج', 'emergency', 'secours', 'طوارئ')
BEFORE_THAT = ('before that', 'before this one', 'the one before', 'one before', 'avant celle', 'avant celui',
               'avant ca', 'avant cela', 'قبله', 'قبلها', 'اللي قبل', 'الي قبل', 'يلي قبل')
LAST = ('last', 'latest', 'most recent', 'previous', 'just passed', 'dernier', 'derniere', 'precedent', 'precedente',
        'viens de passer', 'venons de passer', 'just', 'اخر', 'عاخر', 'الاخير', 'الاخيرة', 'الاخيره', 'السابق',
        'السابقة', 'السابقه', 'للتو', 'قبل شوي', 'قبل قليل')
FIRST = ('first', 'premier', 'premiere', 'اول', 'الاول', 'الاولى')
# Words that carry no sign content: semantic similarity is only used when other words remain.
GENERIC = set('''what which where was were is did does do say said says read written write text sign signs door doors room
the a an on of in at to we i you me my our passed pass past earlier before ago minutes minute min last previous one that
seconds second secs sec secondes seconde few ثواني ثوان ثانية ثانيه
this there it was about from between and or tell again please can could would see saw seen remember just now
que quoi qu est ce etait ecrit sur la le les porte panneau un une des de du il y a avant minutes minute dernier derniere
precedente precedent entre et passe passee passes nous on vu vue dit disait indiquait affichait j ai tu peux me dire
شو شنو ماذا ما كان كانت مكتوب مكتوبا عالباب على الباب باب لافتة اللافتة اللي الي يلي مرقنا مرقت مررت مررنا من عند عنده
قبل دقائق دقايق دقيقة بين و اخر السابق قديش قلي قولي
qui je j viens venons passer passe avons vous tu il elle etaient disait quel quelle celle celui ca cela had has have about around approximately roughly environ vers presque taqriban تقريبا حوالي
dernieres derniers ici la-bas the was did tell door's walk walked went
هلا هلأ هلق شوي عاخر عالباب شو وين هيدا هيدي هاي اللي عنده عندها مرقت شفت لافتة اللافتة'''.split())


def _folded_question(question):
    text = normalized(question)
    for words, value in sorted(NUMBER_WORDS.items(), key=lambda item: -len(item[0])):
        # Only before "minutes": "une porte" / "the one before" must not become numbers.
        unit = r'(?:' + MINUTES + '|' + SECONDS + ')'
        text = re.sub(r'(?<!\w)' + re.escape(words) + r'(?=\s*(?:' + unit + r'|(?:and|et|to|à|و)\s*\S+\s*' + unit + '))',
                      str(value), text)
    text = re.sub(r'(?<!\w)(?:a|une)\s+(?=minute)', '1 ', text)
    text = re.sub(r'(?<!\w)دقيقتين(?!\w)', '2 دقائق', text)
    text = re.sub(r'(?<=قبل )(?=(?:دقيقة|دقيقه)(?!\w))', '1 ', text)   # "قبل دقيقة": a minute ago
    return text


def time_window(text, now):
    """(start, end, consumed text) for 'N minutes ago' / 'between N and M minutes ago', else None."""
    between = re.search(r'(?:between|entre|بين)\s*(\d{1,2})\s*(?:' + MINUTES + r')?\s*(?:and|et|و)\s*(\d{1,2})\s*'
                        + MINUTES, text)
    if between:
        low, high = sorted((int(between[1]), int(between[2])))
        return now - high * 60 - 30, now - low * 60 + 30, between[0]
    ago = re.search(r'(\d{1,2})\s*' + MINUTES, text)
    if ago and any(marker in text for marker in ('ago', 'il y a', 'قبل', 'من ', 'avant')):
        offset = int(ago[1]) * 60
        tolerance = max(60.0, 0.3 * offset)
        return now - offset - tolerance, now - offset + tolerance, ago[0]
    ago = re.search(r'(\d{1,3})\s*' + SECONDS, text)
    if ago and any(marker in text for marker in ('ago', 'il y a', 'قبل', 'من ', 'avant')):
        # Spoken estimates of seconds are rough, and OCR of the label lags the sighting by a few seconds.
        offset = int(ago[1])
        tolerance = max(20.0, 0.5 * offset)
        return now - offset - tolerance, min(now + 2, now - offset + tolerance), ago[0]
    return None


NUMBER_REQUEST = ('number', 'numbers', 'numero', 'رقم', 'الرقم', 'رقمها', 'رقمه', 'نمرة', 'النمرة', 'نمرتها')


def _has(text, words):
    return any(re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text) for word in words)


def ordinal(text):
    if _has(text, BEFORE_THAT):
        return 'before_that'
    if _has(text, FIRST):
        return 'first'
    if _has(text, LAST):
        return 'last'
    return None


def wanted_kinds(text):
    if _has(text, EXIT_WORDS):
        return {'exit_sign'}
    if _has(text, DOOR_WORDS):
        return {'room_sign'}
    return set()


def specific_terms(text):
    """Content words of a memory question. Object words ("bottle") and fact words ("expiration") select by the
    recorded object/fact instead; they are not sign content (they never appear in the text itself)."""
    words = [word for word in re.findall(r'\w+', text) if word not in GENERIC and not word.isdigit() and len(word) > 2]
    vocabulary = [w for group in (*CARRIER_WORDS.values(), *FACT_WORDS.values()) for w in group]
    return [word for word in words if not _mentions(word, vocabulary)
            and word not in ('written', 'date', 'name', 'ecrit', 'nom', 'اسم', 'تاريخ', 'mean', 'says')]


SIGHTING_GAP = 8.0   # s: readings closer than this belong to one sighting (one place passed)


def sightings(events):
    """Group readings of one place (approach frames, plates beside a sign) into sightings.

    Each sighting is represented by its clearest reading (most letters x confidence); the
    other readings stay attached as ``others`` so nothing recorded is hidden.
    """
    from backend.integration.events import similar

    def fragment(e):
        return sum(ch.isalpha() for ch in e['text']) < 4

    groups = []
    for event in sorted(events, key=lambda e: e['first_seen']):
        # Only fragments ("010", "OAL") or near-identical readings join a neighbouring sighting;
        # two distinct substantial texts close in time (wall sign, then a door plate) stay apart.
        near = groups and event['first_seen'] - max(e['last_seen'] for e in groups[-1]) <= SIGHTING_GAP
        # Text recorded on two different detected objects (a door plate "641A", then a bottle label) are two
        # sightings, however short one of them is (measured end to end: the plate was absorbed by the label).
        carriers = {event_carrier(e) for e in (*(groups[-1] if groups else ()), event)} - {None}
        near = near and len(carriers) <= 1
        # Text on a product and a sign are two sightings even when one has no detected object (2026-11-25: a
        # bottle reading 6 s after a door plate was absorbed by it, and the plate was quoted as the bottle text).
        members = (*(groups[-1] if groups else ()), event)
        near = near and not (any(map(_sign_like, members)) and any(map(_on_product, members)))
        if near and (fragment(event) or all(fragment(e) for e in groups[-1])
                     or any(similar(e['text'], event['text']) or _same_label(e, event) or _same_object(e, event)
                            for e in groups[-1])):
            groups[-1].append(event)
        else:
            groups.append([event])
    result = []
    for group in groups:
        main = max(group, key=lambda e: (sum(ch.isalpha() for ch in e['text']) + 0.5 * sum(ch.isdigit() for ch in e['text']))
                   * float(e['confidence']))
        merged = dict(main)
        merged['first_seen'] = min(e['first_seen'] for e in group)
        merged['last_seen'] = max(e['last_seen'] for e in group)
        merged['others'] = [e['text'] for e in group if e is not main]
        merged['member_ids'] = [e['id'] for e in group]
        door = [e['details'].get('door') for e in group]
        merged['details'] = {**main['details'], 'door': 'text_on_door' if 'text_on_door' in door else main['details'].get('door')}
        merged['kind'] = next((e['kind'] for e in group if e['kind'] in ('room_sign', 'exit_sign')),
                              'direction_sign' if any(e['kind'] == 'direction_sign' for e in group) else main['kind'])
        result.append(merged)
    return result


def _same_label(a, b):
    """Two OCR readings of one product label held in view (same detected object, mostly the same words).

    Measured end to end (2026-11-25, real PaddleOCR): one jug held for 3.6 s gave two events ("WATER THERMAL Mineral
    Content ... wulfate 165" and "WATER calicium. THERMAL 45 Mineral Content ...") and every bottle question then asked
    "which one?" although only one bottle had been shown. Two different bottles share few words and stay apart."""
    from backend.integration.events import fold
    if not (_on_product(a) and event_carrier(a) is not None and event_carrier(a) == event_carrier(b)):
        return False
    words = [{w for w in re.findall(r'[^\W\d_]{3,}', fold(e['text']))} for e in (a, b)]
    shared = words[0] & words[1]
    return len(shared) >= 3 and len(shared) / max(1, min(len(words[0]), len(words[1]))) >= 0.5


def _same_object(a, b):
    """Two different readings of the label of ONE product held in view: same detected object, and the second reading
    began while the first was still being read (2026-11-29 diagnosis: "Water", "is ufe Watet" and "water Watec 75dl",
    all read on one bottle within 20 s, were offered as three texts). A bottle shown after another one does not overlap,
    and two bottles read in turn share no similar word ("Watet" ~ "Water"; "EVIAN" vs "SANNINE")."""
    from difflib import SequenceMatcher
    from backend.integration.events import fold
    if not (_on_product(a) and event_carrier(a) is not None and event_carrier(a) == event_carrier(b)
            and b['first_seen'] <= a['last_seen']):
        return False
    words = [set(re.findall(r'[^\W\d_]{4,}', fold(e['text']))) for e in (a, b)]
    return any(SequenceMatcher(None, x, y).ratio() >= 0.8 for x in words[0] for y in words[1])


def _sign_like(event):
    """A door plate or a room/exit/direction sign: never text on a product."""
    return (event.get('kind') in ('room_sign', 'exit_sign', 'direction_sign') or event_carrier(event) in ('door', 'sign')
            or (event.get('details') or {}).get('door') == 'text_on_door')


def _on_product(event):
    from backend.integration.events import PRODUCTS
    return event.get('kind') == 'product_text' or event_carrier(event) in PRODUCTS


def door_likeness(event):
    """Evidence that a sighting was a sign on/at a door (detector relation and text pattern only)."""
    # "door_in_view" is weak: corridors show doors everywhere (measured), so it adds little.
    value = {'text_on_door': 2.0, 'door_in_view': 0.5}.get(event['details'].get('door'), 0.0)
    value += {'room_sign': 1.5, 'exit_sign': 1.5, 'direction_sign': -3.0, 'product_text': -3.0}.get(event['kind'], 0.0)
    if event_carrier(event) not in (None, 'door', 'sign', 'label'):
        value -= 2.0   # text recorded on a bottle, box, screen... is not a door plate
    words, length = len(event['text'].split()), len(event['text'])
    if event['kind'] == 'text' and words <= 3 and length <= 24:
        value += 0.5  # short plaque-like text ("STAFF ONLY", "LIBRARY")
    if words > 4 or length > 30:
        value -= 1.5  # long notices and wall signage are rarely door plates
    if ROOM_WORD.search(normalized(event['text'])):
        value += 1.0  # "ROOM 409", "SALLE 07", "غرفة ٣٠٥": a room word, not only a code ("NEX-4110" on a wheel)
    return value


ROOM_WORD = re.compile(r"(?<!\w)(room|rm|salle|bureau|office|lab|labo|laboratory|laboratoire|classroom|classe|hall|toilets?|toilettes|"
                       r"wc|library|bibliotheque)(?!\w)|غرفة|غرفه|قاعة|قاعه|مكتب|مختبر|صف")


STRONG_DOOR = 1.5   # door_likeness of a room sign, or of text read on a detected door


def rank_events(events, question, now, anchor=None, query_vector=None, horizon=900):
    """Choose a sign sighting for a memory question.

    ``events``: dicts with id, first_seen, last_seen, kind, text, confidence, details, vector (np array or None).
    ``anchor``: id of an event cited by the previous memory answer (for "the one before that").
    Returns {'choice', 'alternatives', 'ambiguous', 'reasons', 'window', 'semantic'}; choice None = not recorded.
    """
    text = _folded_question(question)
    window = time_window(text, now)
    ranged = bool(window) and bool(re.search(r'(?:between|entre|بين)', text))
    reasons = []
    if window:
        start, end, consumed = window
        text = text.replace(consumed, ' ')
        reasons.append('time_window')
    else:
        start, end = now - horizon, now + 2
    candidates = [e for e in sightings(events) if e['last_seen'] >= start and e['first_seen'] <= end]
    numbers = re.findall(r'\d+', text)
    quoted = re.findall(r'["“«]([^"”»]{2,80})["”»]', question)
    if numbers or quoted:
        reasons.append('exact_text')
        def contains(e):
            texts = [e['text'], *e.get('others', [])]
            return any(all(n in re.findall(r'\d+', normalized(t)) for n in numbers)
                       and all(normalized(q) in normalized(t) for q in quoted) for t in texts)
        candidates = [e for e in candidates if contains(e)]
    result = {'choice': None, 'alternatives': [], 'ambiguous': False, 'reasons': reasons,
              'window': [round(start, 1), round(end, 1)], 'semantic': False}
    if not candidates:
        return result
    exit_question = _has(text, EXIT_WORDS)
    door_question = _has(text, DOOR_WORDS) and not exit_question
    # Text on a named object ("the bottle") and printed facts ("the expiration date"), 2026-11-23.
    from backend.integration.events import PRODUCTS
    fact = wanted_fact(text)
    carrier = None if (door_question or exit_question) else wanted_carrier(text)
    result['fact'], result['carrier'], result['carrier_unconfirmed'] = fact, carrier, False
    if fact:
        candidates = [e for e in candidates if event_facts(e, fact)]
        reasons.append('printed_fact')
        if not candidates:
            return result   # a label was perhaps read, but no such date/quantity: not recorded (never guessed)
    if carrier:
        def on(e):
            label = event_carrier(e)
            # A "label" is printed on a product: "what did the label say?" also means the text read on the bottle.
            return label in PRODUCTS if carrier in ('product', 'label') else label == carrier
        matched = [e for e in candidates if on(e)]
        if matched:
            candidates = matched
            reasons.append('object_association')
        else:
            # No text was associated with that object. Text whose object is unknown may still be it: offered as such,
            # never claimed to be on the bottle. Text recorded on a DIFFERENT object is not offered.
            # A bare label/sticker (its product not detected) may also be on it. Door plates and room, exit or
            # direction signs never are (2026-11-25: "What was on the bottle?" quoted "ROOM 110"), and neither is
            # uncertain text of unknown origin (end to end, no bottle shown: "I read "OVIHRAW"", conf 0.85, from a
            # passing scene). Unattributed text is offered only when it was read clearly.
            candidates = [e for e in candidates if not _sign_like(e) and (
                (event_carrier(e) is None and float(e['confidence']) >= UNSURE_BELOW)
                or (event_carrier(e) == 'label' and carrier not in ('label', 'paper', 'screen', 'book')))]
            if not candidates:
                return result
            result['carrier_unconfirmed'] = True
            reasons.append('object_unconfirmed')
    # "What was the room number?" with the room word misheard ("رقم العرفة"): a number was asked for, so sightings
    # that contain digits are preferred, when there are any (2026-11-28; otherwise the three newest texts were listed).
    number_wanted = not numbers and _has(text, NUMBER_REQUEST)
    if number_wanted:
        with_digits = [e for e in candidates if any(re.search(r'\d', normalized(t)) for t in [e['text'], *e.get('others', [])])]
        if with_digits:
            candidates = with_digits
            reasons.append('number_requested')
        else:
            number_wanted = False
    order = ordinal(text)
    specific = specific_terms(text)
    # E5 cosines are compressed (~0.75-0.85 for any short text), so they are rescaled to 0..1
    # across the candidates; only a question with specific content words uses them at all.
    semantic = {}
    if specific and query_vector is not None:
        cosines = {e['id']: float(e['vector'] @ query_vector) for e in candidates if e.get('vector') is not None}
        if len(cosines) > 1:
            low, high = min(cosines.values()), max(cosines.values())
            semantic = {key: (value - low) / max(high - low, 1e-6) for key, value in cosines.items()}
        elif cosines:
            semantic = {key: 1.0 for key in cosines}
        if semantic:
            result['semantic'] = True
            reasons.append('semantic')

    def score(e):
        value = 0.5 * float(e['confidence'])
        if exit_question and e['kind'] == 'exit_sign':
            value += 2.0
        if door_question:
            # When the question names content ("the library"), that content decides; door evidence
            # (often missing: the door detector finds ~35% of doors) only breaks ties.
            value += (0.3 if specific else 0.8) * door_likeness(e)
        if e['id'] in semantic:
            value += 2.5 * semantic[e['id']]
        if specific:
            # Exact OCR words outrank similarity: "الحاسوب" in the question and in the sign text.
            words = normalized(' '.join([e['text'], *e.get('others', [])]))
            value += 2.0 * sum(term in words for term in specific) / len(specific)
        value += 0.3 * max(0.0, 1 - (now - e['last_seen']) / horizon)
        if window:  # closer to the requested time is better ("nine minutes ago" is approximate)
            target, half = (start + end) / 2, max((end - start) / 2, 1.0)
            seen = min(max(target, e['first_seen']), e['last_seen'])
            value += 2.5 * max(0.0, 1 - abs(seen - target) / half)  # the user's explicit time weighs most
        return value

    # Door questions consider door-like sightings (never direction/wall signs) when any exist.
    if door_question:
        doorish = [e for e in candidates if door_likeness(e) >= 0.5]
        # Without content words, door evidence decides: a room sign or text read on a detected door outranks short text
        # with no door relation (2026-11-29 diagnosis: "What was written on the door I passed?" listed "IBB F/O", read on
        # a manhole cover, beside the "ROOM 310 PHYSICS LAB" plate read on a door).
        # An explicit order ("the last door") still follows time over all door-like text.
        best = max((door_likeness(e) for e in doorish), default=0.0)
        # The strongest door evidence decides; a candidate far weaker than the best (2+ points) is not a rival
        # (2026-11-29: "NEX-4110" read on a bicycle wheel, a code with digits, was listed beside "ROOM 409 CHEMISTRY LAB").
        strong = ([e for e in doorish if door_likeness(e) >= max(STRONG_DOOR, best - 2.0)]
                  if not specific and order is None else [])
        pool = strong or doorish or candidates
        reasons.append('door_likeness' if doorish else 'door_likeness_unavailable')
    elif exit_question:
        exits = [e for e in candidates if e['kind'] == 'exit_sign']
        pool = exits or candidates
        reasons.append('event_type' if exits else 'event_type_unavailable')
    else:
        pool = candidates
    by_time = sorted(pool, key=lambda e: e['last_seen'], reverse=True)
    if order == 'before_that':
        reasons.append('sequence')
        anchor_event = next((e for e in by_time if anchor in e.get('member_ids', [e['id']])), None)
        older = by_time[1:2] if anchor_event is None else [e for e in by_time if e['last_seen'] < anchor_event['first_seen']][:1]
        result['choice'] = older[0] if older else None
        return result
    # Explicit order words ("last", "first") win over semantic similarity; a time window
    # (if any) has already limited the pool.
    if order in ('last', 'first') and not (numbers or quoted):
        reasons.append('sequence')
        result['choice'] = by_time[0] if order == 'last' else by_time[-1]
        return result
    ranked = sorted(pool, key=score, reverse=True)
    result['choice'] = ranked[0]
    result['alternatives'] = ranked[1:3]
    constrained = bool(window or numbers or quoted or result['semantic'] or (number_wanted and len(pool) == 1))
    if (ranged or not constrained) and len(pool) > 1:
        # "What did the door say?" / "between 3 and 5 minutes ago" with several signs:
        # list them (newest first) instead of guessing one.
        result['ambiguous'] = True
        result['choice'] = by_time[0]
        result['alternatives'] = by_time[1:3]
    elif len(ranked) > 1 and score(ranked[0]) - score(ranked[1]) < 0.15:
        result['ambiguous'] = True
    return result


# "I read / you read" in MSA and Levantine (قرأت، قريت، قريته، قريتو), as whole words: never "قريب" (near).
READ_AR = re.compile(r'(?<![ء-ي])[وف]?(?:قرات|قريت)(?:ه|ها|و|ي|يه|يها)?(?![ء-ي])')   # letters only: "؟" may follow


WHERE = re.compile(r"(?<!\w)(where|ou|وين|اين|فين)(?!\w)")


def _without_time(question):
    """The question with its relative-time expression removed ("5 minutes ago" is not a room number)."""
    folded = _folded_question(question)
    window = time_window(folded, 0.0)
    return folded.replace(window[2], ' ') if window else folded


def explicit_text(question):
    """The question is about WRITTEN text itself (written/sign/read/label, a printed fact, a room number or exit)."""
    text = normalized(question)
    return (any(word in text for word in TEXT) or READ_AR.search(text) is not None or wanted_fact(text) is not None
            or re.search(r'\d', _without_time(question)) is not None or _has(text, EXIT_WORDS) or _has(text, ('room', 'salle', 'غرفة', 'غرفه', 'الغرفة')))


def object_place_question(question):
    """'Where did I see the bottle?' / 'Où ai-je vu la bouteille ?' / 'وين شفت القنينة؟': about the object and where
    it was, not about text written on it (2026-11-28: such questions went to sign memory and, without a label read on
    the bottle, the answer was "I don't remember reading anything like that")."""
    return WHERE.search(normalized(question)) is not None and not explicit_text(question)


# "Did I see a bottle?", "Il y avait une bouteille ?", "شفت قنينة؟": whether a THING was seen, and "What was next to the
# bottle?": what was around it. Both are answered from the stored VIEW (objects, appearance, Qwen), not from text read
# on the object (2026-11-29 diagnosis of the 30-question test: "Est-ce que j'ai vu une bouteille ?" quoted the label).
SEEN = re.compile(r"\b(did|have|had)\s+(i|we|you)\s+(just\s+)?(see|seen|saw|pass|passed|notice|noticed|come across|walk past|walked past)\b|"
                  r"\b(was|were)\s+there\b|"
                  r"\b(ai.je|avons.nous|as.tu|avez.vous|j.ai|nous avons|tu as|vous avez|on a)\s+(deja\s+)?(vu|croise|apercu)\b|"
                  r"\bje suis passe|\bil y avait\b|\by avait.il\b|"
                  r"(?<![ء-ي])(شفت|شفتي|شفنا|رايت|مريت|مرقت|مرقنا|مررت|مررنا|مرينا)(?![ء-ي])|(?<![ء-ي])كان\s+(في|فيه|هناك)(?![ء-ي])")
NEXT_TO = re.compile(r"\b(next to|beside|near|behind|on top of|under|underneath)\b|\ba cote\b|\bpres d|\bderriere\b|\bsous\b|"
                     r"(?<![ء-ي])(جنب|بجنب|حد|حدو|حده|حدها|بجانب|قرب|ورا|وراء|خلف|تحت|فوق)(?![ء-ي])")


def object_memory_question(question):
    """Whether something was seen, or what was next to it; never a question about writing, a room or an exit.
    A door itself is a seen object ("Did I see an open door?" listed texts read nearby, final memory test 2026-11-29);
    room numbers and signs stay with sign memory (explicit_text)."""
    text = normalized(question)
    return ((SEEN.search(text) is not None or NEXT_TO.search(text) is not None) and not explicit_text(question)
            and not list_intent(question))


def earlier_view_question(question):
    """'What was in front of me earlier?' / 'Qu'est-ce qu'il y avait devant moi tout à l'heure ?' / 'شو كان قدامي من شوي؟':
    a past question with no object, description, writing or time. It must be answered from an EARLIER scene, never from
    the view still in front of the camera (service.recall skips stored views of the current scene)."""
    return (historical_intent(question) and not visual_query(question) and not explicit_text(question)
            and not query_labels(question) and time_window(_folded_question(question), 0.0) is None
            and not list_intent(question))


def text_question(question):
    text = normalized(question)
    return (any(word in text for word in TEXT) or READ_AR.search(text) is not None
            or _has(text, DOOR_WORDS) or _has(text, EXIT_WORDS)
            or wanted_carrier(text) is not None or wanted_fact(text) is not None)


# --- Text on objects (bottles, boxes, labels...) and printed facts (2026-11-23) ---------------------------------
def _fold_words(words):
    return tuple(normalized(word) for word in words)


# Object words in questions -> carrier label stored with the event (events.CARRIERS). Doors keep DOOR_WORDS.
CARRIER_WORDS = {
    'bottle': _fold_words(('bottle', 'bottles', 'bouteille', 'bouteilles', 'قنينة', 'قنينه', 'قانينة', 'قانينه', 'قناني', 'زجاجة', 'زجاجه', 'قارورة', 'قاروره', 'قزازة')),
    'box': _fold_words(('box', 'boxes', 'carton', 'package', 'packaging', 'packet', 'boite', 'boîte', 'paquet', 'emballage',
                        'علبة', 'علبه', 'كرتونة', 'كرتونه', 'صندوق', 'باكيت', 'غلاف')),
    'can': _fold_words(('tin can', 'soda can', 'drink can', 'canette', 'تنكة', 'كانة')),   # never plain "can" ("Can you...")
    'jar': _fold_words(('jar', 'bocal', 'pot', 'مرطبان', 'برطمان')),
    'cup': _fold_words(('cup', 'mug', 'tasse', 'gobelet', 'كوب', 'فنجان', 'كباية', 'كاسة')),
    'book': _fold_words(('book', 'magazine', 'livre', 'revue', 'كتاب', 'مجلة', 'مجله')),
    'medicine': _fold_words(('medicine', 'medication', 'pills', 'tablets', 'médicament', 'medicament', 'comprimés', 'دواء', 'حبوب', 'ادوية')),
    'bag': _fold_words(('bag', 'sachet', 'كيس')),
    'label': _fold_words(('label', 'sticker', 'étiquette', 'etiquette', 'ملصق', 'ليبل', 'لصقة')),
    'paper': _fold_words(('paper', 'document', 'letter', 'page', 'papier', 'feuille', 'lettre', 'ورقة', 'ورقه', 'مستند', 'رسالة')),
    'screen': _fold_words(('screen', 'tv', 'television', 'monitor', 'laptop', 'phone', 'ecran', 'écran', 'télé', 'شاشة', 'شاشه', 'تلفزيون')),
    'product': _fold_words(('product', 'item', 'produit', 'article', 'منتج', 'المنتج', 'سلعة')),
}
FACT_WORDS = {
    'expiry': _fold_words(('expir', 'expiration', 'best before', 'use by', 'sell by', 'peremption', 'péremption', 'date limite',
                           'consommer avant', 'صلاحية', 'صلاحيه', 'انتهاء', 'ينتهي', 'منتهي')),
    'quantity': _fold_words(('capacity', 'volume', 'how many ml', 'how much liquid', 'millilit', 'litre', 'liter', 'weight', 'how big',
                             'contenance', 'capacite', 'capacité', 'combien de ml', 'poids', 'سعة', 'سعه', 'كم مل', 'حجم', 'وزن', 'كم لتر')),
}


def _mentions(text, words):
    """Whole-word match; Arabic words also match with attached prefixes (عالقنينة, بالعلبة, والكتاب)."""
    for word in words:
        if any('؀' <= c <= 'ۿ' for c in word):
            if re.search(r'(?<![؀-ۿ])(?:[وفبلك]?(?:ال|عال|بال|لل|عل)?)' + re.escape(word.removeprefix('ال')), text):
                return True
        elif re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text):
            return True
    return False


def wanted_carrier(text):
    """The object a memory question is about ('bottle', 'box'... or 'product' for any product), else None."""
    found = [carrier for carrier, words in CARRIER_WORDS.items() if _mentions(text, words)]
    specific = [carrier for carrier in found if carrier != 'product']
    return specific[0] if specific else ('product' if found else None)


def wanted_fact(text):
    found = [fact for fact, words in FACT_WORDS.items() if any(word in text for word in words)]
    return found[0] if found else None


def event_carrier(event):
    return ((event.get('details') or {}).get('carrier') or {}).get('label')


def event_facts(event, kind):
    from backend.integration.events import label_facts
    facts = (event.get('details') or {}).get('facts')
    if facts is None:   # events recorded before facts were stored
        facts = label_facts(' '.join([event['text'], *event.get('others', [])]))
    return [f for f in facts if f['type'] == kind or (kind == 'expiry' and f['type'] == 'date')]


def _age(seconds, language):
    minutes = round(seconds / 60)
    if seconds < 15:
        return {'en': 'just now', 'fr': "à l'instant", 'ar': 'قبل لحظات'}[language]
    if seconds < 45:
        # Two bottles read 12 s and 40 s ago were both "just now": the person could not say which one they meant.
        rounded = int(5 * round(seconds / 5))
        return {'en': f'about {rounded} seconds ago', 'fr': f'il y a environ {rounded} secondes',
                'ar': f'قبل {rounded} ثانية تقريبًا'}[language]
    if minutes <= 1:
        return {'en': 'about a minute ago', 'fr': 'il y a environ une minute', 'ar': 'قبل دقيقة تقريبًا'}[language]
    if language == 'fr':
        return f'il y a environ {minutes} minutes'
    if language == 'ar':
        return f'قبل {minutes} ' + ('دقائق' if minutes <= 10 else 'دقيقة') + ' تقريبًا'
    return f'about {minutes} minutes ago'


# (English with article, French with article, Arabic noun, Arabic feminine?) for "I read text on ...".
CARRIER_NOUNS = {
    'bottle': ('a bottle', 'une bouteille', 'قنينة', True), 'box': ('a box', 'une boîte', 'علبة', True),
    'can': ('a can', 'une canette', 'علبة معدنية', True), 'jar': ('a jar', 'un bocal', 'مرطبان', False),
    'cup': ('a cup', 'une tasse', 'كوب', False), 'book': ('a book', 'un livre', 'كتاب', False),
    'medicine': ('a medicine package', 'une boîte de médicament', 'علبة دواء', True), 'bag': ('a bag', 'un sac', 'كيس', False),
    'label': ('a label', 'une étiquette', 'ملصق', False), 'paper': ('a sheet of paper', 'une feuille', 'ورقة', True),
    'screen': ('a screen', 'un écran', 'شاشة', True),
}


SPOKEN_QUOTE_WORDS = 14


def spoken_quote(text, limit=SPOKEN_QUOTE_WORDS):
    """The stored text as read, cut to its first ``limit`` words (marked "…") so a spoken answer stays short. A real
    mineral-water label was read as ~35 words of analysis figures (2026-11-23); the Memory screen keeps it all."""
    words = text.split()
    return text if len(words) <= limit else ' '.join(words[:limit]) + ' …'


def memory_answer(event, language, now, door_question=False, fact=None, carrier_unconfirmed=False):
    """Grounded answer quoting the stored OCR text of one event (never translated or completed).

    Two short spoken sentences: when, then what it said. The text is quoted exactly; uncertain OCR
    is said so in words a listener understands. ``fact``: 'expiry'/'quantity' questions quote only that
    printed fact. The object the text was on is named only when it was detected around the text."""
    language = language if language in ('en', 'fr', 'ar') else 'en'
    age = _age(now - event['last_seen'], language)
    on_door = event['details'].get('door') == 'text_on_door'
    quoted = spoken_quote(event['text'])
    unsure = float(event['confidence']) < UNSURE_BELOW
    carrier = None if carrier_unconfirmed else event_carrier(event)
    noun = CARRIER_NOUNS.get(carrier)
    if fact and event_facts(event, fact):
        return _fact_answer(event_facts(event, fact)[0], fact, noun, language, age, unsure)
    if carrier_unconfirmed:
        return {'en': f'{age[0].upper()}{age[1:]}, I read "{quoted}", but I couldn\'t tell what it was written on.',
                'fr': f"{age[0].upper()}{age[1:]}, j'ai lu « {quoted} », mais je n'ai pas pu voir sur quoi c'était écrit.",
                'ar': f'{age}، قرأت «{quoted}»، لكنني لم أستطع معرفة على أي شيء كان مكتوبًا.'}[language] + _unsure_note(language, unsure)
    if noun is not None:
        en, fr, ar, feminine = noun
        return {'en': f'{age[0].upper()}{age[1:]}, I read text on {en}. It said "{quoted}".',
                'fr': f"{age[0].upper()}{age[1:]}, j'ai lu un texte sur {fr}. Il indiquait : « {quoted} ».",
                'ar': f'{age}، قرأت نصًا على {ar}. كان مكتوبًا {"عليها" if feminine else "عليه"}: «{quoted}».'}[language] \
            + _unsure_note(language, unsure)
    if language == 'fr':
        seen = f"{age[0].upper()}{age[1:]}, j'ai vu un panneau" + (' sur une porte.' if on_door else '.')
        said = f' Il semblait indiquer : « {quoted} », mais je ne suis pas sûr de chaque lettre.' if unsure else f' Il indiquait : « {quoted} ».'
        return seen + said
    if language == 'ar':
        seen = f'{age}، رأيت لافتة' + (' على باب.' if on_door else '.')
        said = f' كان يبدو أنه مكتوب عليها: «{quoted}»، لكنني لست متأكدًا من كل الحروف.' if unsure else f' كان مكتوبًا عليها: «{quoted}».'
        return seen + said
    seen = f"{age[0].upper()}{age[1:]}, I saw a sign" + (' on a door.' if on_door else '.')
    said = f' It seemed to say "{quoted}", but I\'m not sure of every letter.' if unsure else f' It said "{quoted}".'
    return seen + said


def _unsure_note(language, unsure):
    if not unsure:
        return ''
    return {'en': " I'm not sure of every letter.", 'fr': ' Je ne suis pas sûr de chaque lettre.',
            'ar': ' لست متأكدًا من كل الحروف.'}[language]


def _fact_answer(found, fact, noun, language, age, unsure):
    """'The label showed "500 ml".' / 'The printed date was "EXP 12/2027", that is December 2027.'"""
    from backend.integration.events import explain_date
    text = found['text']
    date = re.search(r'\d{1,4}\s?[/.\-]\s?\d{1,4}(?:\s?[/.\-]\s?\d{1,4})?', text) if fact == 'expiry' else None
    meaning = explain_date(date.group(0), language) if date else None
    on = {'en': f' on {noun[0]}' if noun else '', 'fr': f' sur {noun[1]}' if noun else '', 'ar': f' على {noun[2]}' if noun else ''}
    if fact == 'expiry':
        sentence = {'en': f'{age[0].upper()}{age[1:]}, the date printed{on["en"]} was "{text}"' + (f', that is {meaning}.' if meaning else '.'),
                    'fr': f"{age[0].upper()}{age[1:]}, la date imprimée{on['fr']} était « {text} »" + (f', soit {meaning}.' if meaning else '.'),
                    'ar': f'{age}، كان التاريخ المطبوع{on["ar"]}: «{text}»' + (f'، أي {meaning}.' if meaning else '.')}
    else:
        sentence = {'en': f'{age[0].upper()}{age[1:]}, the label{on["en"]} showed "{text}".',
                    'fr': f"{age[0].upper()}{age[1:]}, l'étiquette{on['fr']} indiquait « {text} ».",
                    'ar': f'{age}، كان مكتوبًا{on["ar"]}: «{text}».'}
    return sentence[language] + _unsure_note(language, unsure)


def clarify(events, language, now):
    """Several matching signs: list them (newest first) and ask which one, without choosing."""
    language = language if language in ('en', 'fr', 'ar') else 'en'
    items = [f'"{e["text"]}" ({_age(now - e["last_seen"], language)})' if language != 'fr'
             else f'« {e["text"]} » ({_age(now - e["last_seen"], language)})' for e in events[:3]]
    signs = all(e.get('kind') in ('room_sign', 'exit_sign', 'direction_sign') or event_carrier(e) in ('door', 'sign')
                or (e.get('details') or {}).get('door') == 'text_on_door' for e in events[:3])
    if language == 'fr':
        head = f"J'ai vu {len(items)} panneaux : " if signs else f"J'ai lu {len(items)} textes différents : "
        return head + ' ; '.join(items) + '. Lequel voulez-vous ?'
    if language == 'ar':
        head = f'رأيت {len(items)} لافتات: ' if signs else f'قرأت {len(items)} نصوص مختلفة: '
        return head + '؛ '.join(items) + '. أيّها تقصد؟'
    head = f'I saw {len(items)} signs: ' if signs else f'I read {len(items)} different texts: '
    return head + '; '.join(items) + '. Which one do you mean?'


def _same_sign(a, b):
    """Two readings of one sign text (OCR variants, a partial reading), never two different room numbers."""
    from backend.integration.events import fold, similar
    words = [{w for w in re.findall(r'\w+', fold(t)) if len(w) >= 3 or w.isdigit()} for t in (a, b)]
    if {w for w in words[0] if w.isdigit()} != {w for w in words[1] if w.isdigit()}:
        return False   # "ROOM 204" and "ROOM 206", or a reading that lost its number, stay separate
    shared = words[0] & words[1]
    return similar(a, b) or (len(shared) >= 3 and len(shared) / min(len(words[0]), len(words[1])) >= 0.75)


def distinct_signs(events):
    """One entry per sign text: repeated or variant readings of the same sign are merged. The
    clearest reading (highest OCR confidence) is quoted, with the most recent time it was seen."""
    groups = []
    for event in sorted(events, key=lambda e: -e['last_seen']):
        group = next((g for g in groups if any(_same_sign(e['text'], event['text']) for e in g)), None)
        if group is None:
            groups.append([event])
        else:
            group.append(event)
    result = []
    for group in groups:
        best = dict(max(group, key=lambda e: (round(float(e.get('confidence') or 0), 2), len(e['text']))))
        best['last_seen'] = max(e['last_seen'] for e in group)
        result.append(best)
    return result


def list_answer(events, language, now, limit=5):
    """All recorded signs, newest first, quoted exactly with when they were seen (no claim that anyone passed them)."""
    language = language if language in ('en', 'fr', 'ar') else 'en'
    events = sorted(distinct_signs(events), key=lambda e: -e['last_seen'])
    shown = events[:limit]
    if language == 'fr':
        items = [f'« {e["text"]} », {_age(now - e["last_seen"], language)}' for e in shown]
        head = f"J'ai lu {len(events)} panneau{'x' if len(events) > 1 else ''}, du plus récent au plus ancien : "
    elif language == 'ar':
        items = [f'«{e["text"]}» {_age(now - e["last_seen"], language)}' for e in shown]
        head = f'قرأت {len(events)} ' + ('لافتة' if len(events) == 1 or len(events) > 10 else 'لافتات') + '، من الأحدث إلى الأقدم: '
    else:
        items = [f'"{e["text"]}", {_age(now - e["last_seen"], language)}' for e in shown]
        head = f"I read {len(events)} sign{'s' if len(events) > 1 else ''}, most recent first: "
    more = {'en': f' And {len(events) - limit} older.', 'fr': f' Et {len(events) - limit} plus anciens.',
            'ar': f' و{len(events) - limit} أقدم.'}[language] if len(events) > limit else ''
    separator = {'ar': '؛ ', 'fr': ' ; '}.get(language, '; ')
    return head + separator.join(items) + '.' + more


def not_recorded(language):
    """No matching remembered text (signs, doors, bottles, labels...): said, never guessed."""
    return {'en': "I don't remember reading anything like that. I may not have seen it clearly.",
            'fr': "Je ne me souviens pas d'avoir lu quelque chose comme ça. Je ne l'ai peut-être pas vu nettement.",
            'ar': 'لا أتذكر أنني قرأت شيئًا كهذا. ربما لم أره بوضوح.'}.get(language, None) or \
        "I don't remember reading anything like that. I may not have seen it clearly."


VISUAL_MISS = 'No saved view clearly matches that description.'


def not_seen(language):
    """No stored view looks like the description: said, never guessed, and never "it was not there" (views are
    stored only now and then, so absence from memory is not absence from the world)."""
    return {'en': "I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there.",
            'fr': "Je n'ai pas de vue enregistrée qui montre clairement cela. Je ne garde que certaines vues : c'était peut-être quand même là.",
            'ar': 'ليس لدي مشهد محفوظ يُظهر ذلك بوضوح. أحتفظ ببعض المشاهد فقط، فربما كان موجودًا مع ذلك.'}.get(language) or         "I don't have a saved view that clearly shows that. I only keep some views, so it may still have been there."


# ---------------------------------------------------------------------------
# Visual memory by appearance (CLIP image embeddings of stored keyframes; image_embeddings.py,
# docs/evaluation/VISUAL_EMBEDDINGS.md). Embedding similarity only proposes candidates: the chosen stored view is
# then examined by Qwen with the question, and a score below VISUAL_ACCEPT gives no answer at all.
# ---------------------------------------------------------------------------
# COCO labels that a visual question may name (en / fr / ar after normalized()). YOLO stores these with
# every keyframe; colours, states and non-COCO things ("open", "red", "fire extinguisher") need the image.
COCO_WORDS = {
    'chair': ('chair', 'chairs', 'armchair', 'chaise', 'chaises', 'fauteuil', 'كرسي', 'كراسي'),
    'couch': ('sofa', 'couch', 'canape', 'كنبة', 'اريكة'),
    'dining table': ('table', 'tables', 'desk', 'bureau', 'طاولة', 'طاوله', 'مكتب'),
    'bottle': ('bottle', 'bouteille', 'زجاجة', 'قنينة', 'قنينه'),
    'cup': ('cup', 'mug', 'tasse', 'كوب', 'فنجان'),
    'laptop': ('laptop', 'ordinateur portable', 'لابتوب', 'حاسوب محمول'),
    'car': ('car', 'cars', 'voiture', 'voitures', 'سيارة', 'سياره', 'سيارات'),
    'bicycle': ('bicycle', 'bike', 'velo', 'دراجة', 'دراجه', 'بسكليت'),
    'potted plant': ('plant', 'houseplant', 'plante', 'نبتة', 'نبته', 'زرعة'),
    'clock': ('clock', 'horloge', 'pendule', 'ساعة حائط', 'ساعة'),
    'pizza': ('pizza', 'بيتزا'),
    'bench': ('bench', 'banc', 'مقعد'),
    'bus': ('bus', 'autobus', 'باص', 'حافلة'),
    'truck': ('truck', 'camion', 'شاحنة'),
    'dog': ('dog', 'chien', 'كلب'), 'cat': ('cat', 'chat', 'قطة', 'بسة'),
    'tv': ('tv', 'television', 'تلفزيون', 'تلفاز'),
    'book': ('book', 'livre', 'كتاب'),
    'person': ('person', 'personne', 'شخص'),
}
# Question scaffolding removed before the text is embedded: CLIP compares DESCRIPTIONS with images, and
# "Did I pass ... earlier?" only adds noise (measured, docs/evaluation/VISUAL_EMBEDDINGS.md).
_VISUAL_SCAFFOLD = re.compile(
    r"\b(what|which|where|did|have|had|was|were|is|are|there|any|i|we|you|me|pass(ed)?|see|seen|saw|notice[d]?|earlier|before|"
    r"previously|ago|just|remember|do|does|anywhere|somewhere|show|find|images?|photos?|pictures?|views?|of|similar|to|"
    r"est|ce|que|qu|il|y|avait|a|t|j|ai|as|avons|vu|vue|je|suis|passe|passee|passé|passée|devant|tout|l|heure|avant|deja|déjà|quoi|"
    r"montre|moi|trouve|images?|photos?|vues?|avez|vous|tu|où|ou)\b|"
    r"(?<![ء-ي])(هل|شو|وين|أين|اين|فين|شفت|شفتي|شفنا|رايت|رأيت|مريت|مررت|مررنا|مرقنا|مرقت|مرينا|كان|كانت|في|فيه|من قبل|قبل|شوي|قليل|جنب|بجانب|عند)(?![ء-ي])|[?؟!.,،'’-]")


_TIME_SPAN = re.compile(
    r"(?:(?<!\w)(?:" + '|'.join(sorted((re.escape(w) for w in [*NUMBER_WORDS, *ARABIC_NUMBER_WORDS, 'a', 'an', 'خمسة', 'خمس']),
                                         key=len, reverse=True)) + r")\s+|\d+\s*)?"
    + r"(?:minutes?|mins?|secondes?|seconds?|secs?|دقائق|دقايق|دقيقة|دقيقه|ثواني|ثوان|ثانية|ثانيه)(?!\w)"
    + r"|(?<!\w)(?:دقيقتين|ثانيتين|il y a|tout a l.heure|tout à l.heure|من شوي|شوي|هلق|هلأ)(?!\w)", re.IGNORECASE)


def visual_query(question, language=None):
    """The description to embed: the question without its question words ("Did I pass a red chair?" -> "a red
    chair"; "هل مررت بكرسي أحمر؟" -> "كرسي أحمر")."""
    text = _TIME_SPAN.sub(' ', question.casefold())
    text = _VISUAL_SCAFFOLD.sub(' ', text)
    text = re.sub(r'(?<![ء-ي])[ب](?=كرسي|سيارة|باب|نبتة|طاولة|دراجة|طفاية|سلة|حصان|مسبح|بيانو)', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    # Nothing descriptive left ("What did I see 2 minutes ago?", "Was there anything?"): not an appearance query.
    content = [w for w in re.findall(r'\w+', normalized(text)) if not w.isdigit() and (w not in GENERIC or w in _VISUAL_KEEP) and w not in _NOT_VISUAL]
    return lebanese_to_msa(text) if content else ''


# Lebanese everyday words -> Modern Standard Arabic for the multilingual CLIP text encoder, which was trained on MSA-like
# text (2026-11-29: "شفت سيارة حمرا؟", "كان في باب مسكّر؟", "شفت قنينة…" ranked the wrong view first, while the MSA
# phrases ranked them right). Colours, states and objects keep their meaning; negation ("مش", "ما") is untouched.
LEBANESE_MSA = {
    'حمرا': 'حمراء', 'زرقا': 'زرقاء', 'خضرا': 'خضراء', 'صفرا': 'صفراء', 'سودا': 'سوداء', 'بيضا': 'بيضاء',
    'رمادي': 'رمادي', 'بني': 'بني', 'ليموني': 'أصفر', 'كحلي': 'أزرق داكن',
    'مسكر': 'مغلق', 'مسكرة': 'مغلقة', 'مسكّر': 'مغلق', 'مسكّرة': 'مغلقة', 'مفتوحة': 'مفتوحة',
    'فاضي': 'فارغ', 'فاضية': 'فارغة', 'مليان': 'ممتلئ', 'مليانة': 'ممتلئة', 'كبيرة': 'كبيرة', 'زغير': 'صغير', 'زغيرة': 'صغيرة',
    'قنينة': 'زجاجة', 'قنينه': 'زجاجة', 'قناني': 'زجاجات', 'قزازة': 'زجاجة', 'كباية': 'كوب', 'كاسة': 'كأس', 'فنجان': 'فنجان',
    'لابتوب': 'حاسوب محمول', 'كمبيوتر': 'حاسوب', 'تلفون': 'هاتف', 'موبايل': 'هاتف',
    'بسكليت': 'دراجة', 'بسكليتات': 'دراجات', 'زبالة': 'قمامة', 'شباك': 'نافذة', 'كنباية': 'أريكة', 'كنبة': 'أريكة',
    'تخت': 'سرير', 'برّاد': 'ثلاجة', 'براد': 'ثلاجة', 'درج': 'درج', 'بوابة': 'بوابة', 'شجرة': 'شجرة', 'زريعة': 'نبتة',
    'طرابيزة': 'طاولة', 'كرسي': 'كرسي', 'كراسي': 'كراسي', 'سيارة': 'سيارة', 'سيارات': 'سيارات', 'بوسطة': 'حافلة',
}
_LEBANESE_WORD = re.compile(r'(?<![؀-ۿ])(و|ب|بال|ال|عال|لل)?(' + '|'.join(sorted(map(re.escape, LEBANESE_MSA), key=len, reverse=True))
                            + r')(?![؀-ۿ])')


def lebanese_to_msa(text):
    """The appearance description with Lebanese words in MSA (Arabic text only; other languages unchanged)."""
    if not re.search(r'[؀-ۿ]', text):
        return text
    return _LEBANESE_WORD.sub(lambda m: (m.group(1) or '') + LEBANESE_MSA[m.group(2)], text)


# Generic for sign questions, but things a view can show (YOLO has no door class: appearance search can find doors).
_VISUAL_KEEP = {'door', 'doors', 'porte', 'portes', 'باب', 'الباب', 'room', 'salle'}
_NOT_VISUAL = set('''a an the some any thing things something anything everything else here around left right next near
minutes minute seconds second ago min mins un une des le la les de du d chose quelque rien ici gauche droite
front devant قدامي قدام امامي امام
شي شيء اشي حاجة هون هنا يمين يسار دقايق دقائق دقيقة ثواني'''.split())


def query_labels(text):
    """COCO labels named by a visual query (en/fr/ar)."""
    folded = normalized(text)

    def found(word):
        word = normalized(word)
        # Arabic attaches "and", "with", "the" to the noun ("وكوب", "بالسيارة"): allow those proclitics.
        prefix = r'(?:و|ف|ب|ل|ال|وال|بال|فال|لل)?' if re.match(r'[ء-ي]', word) else ''
        return re.search(r'(?<!\w)' + prefix + re.escape(word) + r'(?!\w)', folded) is not None
    return [label for label, words in COCO_WORDS.items() if any(found(word) for word in words)]


# A stored view whose YOLO labels include every COCO object the question names gets this much on top of its
# CLIP cosine (cosines of matching vs non-matching views typically differ by 0.02-0.06). Tuned on the 'tune'
# queries only (tools/integration/evaluate_visual_retrieval.py).
LABEL_BONUS = 0.03
# Minimum (hybrid) similarity of the best view before anything is answered, by query encoder. Set on the 'tune'
# queries only (2026-11-28): absent scenes scored at most 0.274, correct matches at least 0.283.
VISUAL_ACCEPT = {'multilingual': 0.278, 'clip_en': 0.26, 'mobileclip_text': 0.26}


# No view reaches VISUAL_ACCEPT: the best few are shown to Qwen with a yes/no check before anything is answered
# (2026-11-29 diagnosis: an ornate red armchair, missed by YOLO, ranked first for "red chair" at 0.24 < 0.278).
VERIFY_CANDIDATES = 3
VERIFY_SPACING = 10.0   # s: candidates closer in time than this are usually the same scene, checked once


def visual_candidates(rows, question, now, visual, limit=VERIFY_CANDIDATES):
    """Ids of the stored views worth a Qwen check, best first: views whose stored YOLO labels name the asked object,
    then by appearance score. Only for an appearance question without a time (with a time, choose() already returns the
    best view of that moment) and without written content; [] otherwise."""
    text = _folded_question(question)
    if visual is None or time_window(text, now) or any(word in text for word in TEXT):
        return []
    scores, wanted = visual['scores'], set(query_labels(visual['query']))
    pool = [row for row in rows if now - 900 <= row['captured_at'] <= now + 2 and row['id'] in scores]
    if not pool:
        return []
    ranked = visual_scores([scores[row['id']] for row in pool], [[o['label'] for o in row.get('objects', [])] for row in pool],
                           sorted(wanted))
    labelled = lambda row: bool(wanted) and wanted <= {o['label'] for o in row.get('objects', [])}
    order = sorted(range(len(pool)), key=lambda i: (not labelled(pool[i]), -float(ranked[i]), -pool[i]['captured_at']))
    chosen = []
    for i in order:
        if all(abs(pool[i]['captured_at'] - c['captured_at']) >= VERIFY_SPACING for c in chosen):
            chosen.append(pool[i])
        if len(chosen) == limit:
            break
    return [row['id'] for row in chosen]


def visual_scores(similarities, frame_labels, labels):
    """Hybrid score per stored view: CLIP similarity + LABEL_BONUS when its stored YOLO labels include every
    COCO object the query names (a missed detection never removes a view: the image alone may still match)."""
    import numpy as np
    scores = np.asarray(similarities, np.float32).copy()
    if labels:
        wanted = set(labels)
        scores += LABEL_BONUS * np.array([wanted <= set(found) for found in frame_labels], np.float32)
    return scores
