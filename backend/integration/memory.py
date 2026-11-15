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
      r'(قبل قليل|من قبل|سابق|مررت|مررنا|رايت|تتذكر|مكتوبا|منذ)')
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
