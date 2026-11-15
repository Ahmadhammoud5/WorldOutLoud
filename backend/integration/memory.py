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


PAST=(r'\b(earlier|previous|previously|passed|remember|ago|was|were|did .{0,60}(say|see|read)|before (now|this|that|i|we))\b',
      r'\b(avant|precedent|precedente|souviens|je suis passe|je viens de passer|auparavant|tout a l.heure|etait|avais|avait|disait|indiquait|affichait|montrait|ai vu|as vu|avons vu|avez vu)\b',
      # MSA plus Levantine past forms ("كان مكتوب", "مرقنا" = we passed, "شفنا" = we saw).
      r'(قبل قليل|قبل شوي|من قبل|سابق|مررت|مررنا|مرقنا|مرقت|مرينا|رايت|شفنا|تتذكر|مكتوبا|منذ|كان|كانت)')
TEXT=('sign','label','written','read','text','say','ecrit','panneau','lire','texte','inscrit','لافت','مكتوب','نص','اقرا','كتب')
OBJECTS={
    'chair':('chair','chaise','كرسي'), 'couch':('sofa','couch','canape','اريكة'),
    'cup':('cup','tasse','كوب'), 'bottle':('bottle','bouteille','زجاجة'),
    'laptop':('laptop','ordinateur','حاسوب'), 'dining table':('table','طاولة'),
    'book':('book','livre','كتاب'), 'person':('person','personne','شخص'),
    'door':('door','porte','باب'),
}


def historical_intent(question):
    text=normalized(question)
    return any(re.search(pattern,text) for pattern in PAST)


def choose(rows,question,now):
    """Choose one scoped DB row, or None when a concrete requested term is absent."""
    text=normalized(question)
    recent=any(word in text for word in ('just','tout a l','viens','قبل قليل','للتو'))
    window=120 if recent else 900
    candidates=[row for row in rows if now-window<=row['captured_at']<=now+2]
    if not candidates:return None
    labels=[label for label,words in OBJECTS.items() if any(re.search(r'(?<!\w)'+re.escape(word)+r'(?!\w)',text) for word in words)]
    needs_text=any(word in text for word in TEXT)
    minute=re.search(r'(\d{1,2})\s*(minutes?|min\b|دقائق|دقيقة)',text)
    if minute and any(term in text for term in ('ago','il y a','منذ','قبل')):
        target=now-int(minute[1])*60
        candidates=[row for row in candidates if abs(row['captured_at']-target)<=45]
        text=text[:minute.start()]+text[minute.end():]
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
    def score(row):
        actual={item['label'] for item in row.get('objects',[])}
        return (sum(label in actual for label in labels),-abs(row['captured_at']-target) if target is not None else row['captured_at'],row['id'])
    matching=[row for row in candidates if any(label==item['label'] for label in labels for item in row.get('objects',[]))]
    if matching:candidates=matching
    elif labels and not needs_text:return None
    return max(candidates,key=score)


# ---------------------------------------------------------------------------
# Event memory (docs/VISUAL_MEMORY.md): hybrid ranking over OCR sign events.
# Hard filters: time window, exact numbers/quoted text. Soft signals: event type,
# door relation, semantic similarity (only for specific content), OCR confidence,
# recency. Ordinals ("last", "before that", "first") are explicit.
# ---------------------------------------------------------------------------
NUMBER_WORDS = {
    'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10,
    'a couple of': 2, 'a few': 3,
    'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'six': 6, 'sept': 7, 'huit': 8, 'neuf': 9,
    'dix': 10, 'quelques': 3,
}
MINUTES = r'(?:minutes?|mins?\b|min\b|دقائق|دقايق|دقيقة|دقيقه)'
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
this there it was about from between and or tell again please can could would see saw seen remember just now
que quoi qu est ce etait ecrit sur la le les porte panneau un une des de du il y a avant minutes minute dernier derniere
precedente precedent entre et passe passee passes nous on vu vue dit disait indiquait affichait j ai tu peux me dire
شو شنو ماذا ما كان كانت مكتوب مكتوبا عالباب على الباب باب لافتة اللافتة اللي الي يلي مرقنا مرقت مررت مررنا من عند عنده
قبل دقائق دقايق دقيقة بين و اخر السابق قديش قلي قولي
qui je j viens venons passer passe avons vous tu il elle etaient disait quel quelle celle celui ca cela had has have about around approximately roughly environ vers presque taqriban تقريبا حوالي
dernieres derniers ici la-bas the was did tell door's
هلا هلأ هلق شوي عاخر عالباب شو وين هيدا هيدي هاي اللي عنده عندها مرقت شفت لافتة اللافتة'''.split())


def _folded_question(question):
    text = normalized(question)
    for words, value in sorted(NUMBER_WORDS.items(), key=lambda item: -len(item[0])):
        # Only before "minutes": "une porte" / "the one before" must not become numbers.
        text = re.sub(r'(?<!\w)' + re.escape(words) + r'(?=\s*(?:' + MINUTES + r'|(?:and|et|to|à|و)\s*\S+\s*' + MINUTES + '))',
                      str(value), text)
    text = re.sub(r'(?<!\w)(?:a|une)\s+(?=minute)', '1 ', text)
    text = re.sub(r'(?<!\w)دقيقتين(?!\w)', '2 دقائق', text)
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
    return None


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
    return [word for word in re.findall(r'\w+', text) if word not in GENERIC and not word.isdigit() and len(word) > 2]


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
        if near and (fragment(event) or all(fragment(e) for e in groups[-1])
                     or any(similar(e['text'], event['text']) for e in groups[-1])):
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


def door_likeness(event):
    """Evidence that a sighting was a sign on/at a door (detector relation and text pattern only)."""
    # "door_in_view" is weak: corridors show doors everywhere (measured), so it adds little.
    value = {'text_on_door': 2.0, 'door_in_view': 0.5}.get(event['details'].get('door'), 0.0)
    value += {'room_sign': 1.5, 'exit_sign': 1.5, 'direction_sign': -3.0}.get(event['kind'], 0.0)
    words, length = len(event['text'].split()), len(event['text'])
    if event['kind'] == 'text' and words <= 3 and length <= 24:
        value += 0.5  # short plaque-like text ("STAFF ONLY", "LIBRARY")
    if words > 4 or length > 30:
        value -= 1.5  # long notices and wall signage are rarely door plates
    return value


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
        pool = doorish or candidates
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
    constrained = bool(window or numbers or quoted or result['semantic'])
    if (ranged or not constrained) and len(pool) > 1:
        # "What did the door say?" / "between 3 and 5 minutes ago" with several signs:
        # list them (newest first) instead of guessing one.
        result['ambiguous'] = True
        result['choice'] = by_time[0]
        result['alternatives'] = by_time[1:3]
    elif len(ranked) > 1 and score(ranked[0]) - score(ranked[1]) < 0.15:
        result['ambiguous'] = True
    return result


def text_question(question):
    text = normalized(question)
    return any(word in text for word in TEXT) or _has(text, DOOR_WORDS) or _has(text, EXIT_WORDS)


def _age(seconds, language):
    minutes = round(seconds / 60)
    if seconds < 45:
        return {'en': 'just now', 'fr': "à l'instant", 'ar': 'هلأ'}[language]
    if minutes <= 1:
        return {'en': 'about a minute ago', 'fr': 'il y a environ une minute', 'ar': 'من حوالي دقيقة'}[language]
    if language == 'fr':
        return f'il y a environ {minutes} minutes'
    if language == 'ar':
        return f'من حوالي {minutes} ' + ('دقايق' if minutes <= 10 else 'دقيقة')
    return f'about {minutes} minutes ago'


def memory_answer(event, language, now, door_question=False):
    """Grounded answer quoting the stored OCR text of one event (never translated or completed)."""
    language = language if language in ('en', 'fr', 'ar') else 'en'
    age = _age(now - event['last_seen'], language)
    on_door = event['details'].get('door') == 'text_on_door'
    quoted = event['text']
    unsure = float(event['confidence']) < 0.85
    if language == 'fr':
        subject = 'Le panneau sur la porte' if on_door else 'Le panneau'
        sentence = f'{subject} vu {age} semblait indiquer : « {quoted} ».'
        return sentence + (" Je ne suis pas sûr de chaque lettre." if unsure else '')
    if language == 'ar':
        subject = 'اللافتة اللي عالباب' if on_door else 'اللافتة'
        sentence = f'{subject} اللي شفتها {age} كان مكتوب عليها: «{quoted}».'
        return sentence + (' بس مش متأكد من كل الحروف.' if unsure else '')
    subject = 'The sign on the door' if on_door else 'The sign'
    sentence = f'{subject} I saw {age} appeared to say: "{quoted}".'
    return sentence + (' I am not sure of every letter.' if unsure else '')


def clarify(events, language, now):
    """Several matching signs: list them (newest first) and ask which one, without choosing."""
    language = language if language in ('en', 'fr', 'ar') else 'en'
    items = [f'"{e["text"]}" ({_age(now - e["last_seen"], language)})' if language != 'fr'
             else f'« {e["text"]} » ({_age(now - e["last_seen"], language)})' for e in events[:3]]
    if language == 'fr':
        return f"J'ai vu {len(items)} panneaux : " + ' ; '.join(items) + '. Lequel voulez-vous ?'
    if language == 'ar':
        return f'شفت {len(items)} لافتات: ' + '؛ '.join(items) + '. أي وحدة بتقصد؟'
    return f'I saw {len(items)} signs: ' + '; '.join(items) + '. Which one do you mean?'


def not_recorded(language):
    return {'en': 'I have no recorded sign that matches. The camera may not have captured it clearly.',
            'fr': "Je n'ai aucun panneau enregistré qui corresponde. La caméra ne l'a peut-être pas capté nettement.",
            'ar': 'ما عندي لافتة مسجلة بتطابق سؤالك. يمكن الكاميرا ما لقطتها بوضوح.'}.get(language, None) or \
        'I have no recorded sign that matches. The camera may not have captured it clearly.'
