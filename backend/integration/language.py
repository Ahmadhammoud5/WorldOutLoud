"""Lightweight answer-language check (no model): is a generated sentence in the session language?

Arabic is decided by script (Arabic letters vs Latin letters); English vs French by function words.
Quoted text («...», "...", “...”) and known source strings (OCR text, product names) are removed first,
so "على القنينة مكتوب «Coca-Cola»" is Arabic. Numbers, units and short Latin tokens (ml, EXP, Wi-Fi)
do not count. Used before a streamed sentence is released to speech, and on the final answer.
"""
import re

ARABIC = re.compile(r'[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]')
LATIN = re.compile(r'[A-Za-zÀ-ÖØ-öø-ÿŒœ]')
# Single quotes count only outside words: the apostrophes of French elisions and English contractions are not
# quotation marks (2026-11-28: "Qu'est-ce que j'ai vu tout à l'heure ?" lost "est-ce que" as a "quotation", so the
# question no longer read as French and the session language decided its answer language).
QUOTED = re.compile(r'«[^»]{0,200}»|"[^"]{0,200}"|“[^”]{0,200}”|„[^“”]{0,200}[“”]|(?<!\w)\'[^\']{2,80}\'(?!\w)')
EN_WORDS = {'the', 'is', 'are', 'a', 'an', 'and', 'there', 'it', 'of', 'to', 'in', 'on', 'with', 'you', 'your', 'i', 'can',
            'see', 'this', 'that', 'not', 'what', 'have', 'has', 'be', 'at', 'it\'s', 'there\'s', 'i\'m', 'for', 'which'}
FR_WORDS = {'le', 'la', 'les', 'un', 'une', 'des', 'est', 'sont', 'et', 'il', 'elle', 'y', 'a', 'de', 'du', 'vous', 'votre',
            'je', 'vois', 'sur', 'dans', 'avec', 'pas', 'ne', 'c\'est', 'il y a', 'qui', 'que', 'au', 'aux', 'à', 'ce', 'cette'}


def _strip(text, quoted=()):
    text = QUOTED.sub(' ', text)
    for source in quoted:
        for part in str(source or '').split():
            if len(part) >= 2:
                text = re.sub(r'(?<!\w)' + re.escape(part) + r'(?!\w)', ' ', text, flags=re.IGNORECASE)
    # Short Latin tokens inside another language (units, brands, acronyms: ml, EXP, TV, Wi-Fi) do not decide.
    return ' '.join(w for w in text.split() if not (LATIN.search(w) and len(LATIN.findall(w)) <= 3))


def script_language(text, quoted=()):
    """'ar' | 'en' | 'fr' | 'latin' (Latin script, function words undecided) | 'mixed' | 'none'."""
    rest = _strip(text or '', quoted)
    arabic, latin = len(ARABIC.findall(rest)), len(LATIN.findall(rest))
    if arabic + latin == 0:
        return 'none'
    if arabic >= 0.75 * (arabic + latin):
        return 'ar'
    # An Arabic sentence quoting an unquoted name or sign ("على القنينة مكتوب Coca-Cola") is Arabic: the Latin
    # part then has no English/French function words, which every English or French sentence has.
    latin_words = [w.casefold().strip('.,;:!?') for w in QUOTED.sub(' ', text or '').split() if LATIN.search(w)]
    function = sum(w in EN_WORDS or w in FR_WORDS for w in latin_words)
    if arabic >= 0.3 * (arabic + latin) and function <= 1:
        return 'ar'
    if latin >= 0.75 * (arabic + latin):
        # Function words are short: count them on the text before short tokens were removed.
        words = re.findall(r"[a-zà-ÿ']+", QUOTED.sub(' ', text or '').casefold())
        en, fr = sum(w in EN_WORDS for w in words), sum(w in FR_WORDS for w in words)
        return 'fr' if fr > en else 'en' if en else 'latin'
    return 'mixed'


def written_language(text):
    """'en' or 'fr' when a (question) transcript reads clearly as that language — at least two of its function words
    and more than the other language's — else None. Used to pick the answer language in automatic mode."""
    words = re.findall(r"[a-zà-ÿ']+", QUOTED.sub(' ', text or '').casefold())
    en, fr = sum(w in EN_WORDS for w in words), sum(w in FR_WORDS for w in words)
    if max(en, fr) < 2 or en == fr:
        return None
    return 'fr' if fr > en else 'en'


HYBRID = re.compile(r'[؀-ۿ][A-Za-z]|[A-Za-z][؀-ۿ]')   # "البottle": a broken half-translation


def matches(text, language, quoted=()):
    """True when ``text`` may be spoken by a ``language`` voice (or carries no deciding words)."""
    if HYBRID.search(_strip(text or '', quoted)):
        return False
    found = script_language(text, quoted)
    if found == 'none':
        return True
    if language == 'ar':
        return found == 'ar'
    if language in ('en', 'fr'):
        return found in (language, 'latin')
    return True


# The last instruction before the question (the 4B model follows the final instruction best).
DIRECTIVE = {
    'ar': ("Language rule: reply only in Arabic (أجب باللغة العربية فقط), even if earlier answers, object names or "
           "visible text are in English. Use simple, natural spoken Arabic; when the question is in Lebanese Arabic, "
           "answer in the same friendly Lebanese way (for example «في كرسي وطاولة» rather than «يوجد كرسي وطاولة»). "
           "Keep names and text written on things exactly as written, in quotation marks."),
    'fr': ("Language rule: reply only in French (réponds uniquement en français), even if earlier answers, object names or "
           "visible text are in another language. Keep names and text written on things exactly as written."),
    'en': ("Language rule: reply only in English, even if earlier answers or visible text are in another language. "
           "Keep names and text written on things exactly as written."),
}
# Said instead of a wrong-language answer that could not be rewritten (never the wrong language aloud).
FALLBACK = {
    'ar': 'عذرًا، لم أتمكن من صياغة الإجابة بالعربية. أعد السؤال من فضلك.',
    'fr': "Désolé, je n'ai pas pu formuler la réponse en français. Reposez la question, s'il vous plaît.",
    'en': "Sorry, I couldn't put the answer into English. Please ask again.",
}
# An explicit request for another ANSWER language ("answer in English", "جاوبني بالفرنسي"). A verb is required:
# "What is written in English?" / "شو مكتوب بالانجليزي؟" ask about the text, not for another answer language.
_VERB_EN = r"\b(answer|reply|respond|say( it| that)?|speak|tell me|talk)\b[^.?!]{0,20}"
_VERB_FR = r"\b(r[ée]ponds?|r[ée]pondez|dis|dites|parle|parlez)(-moi)?\b[^.?!]{0,20}"
_VERB_AR = r"(جاوب|جاوبني|أجب|اجب|أجبني|اجبني|رد|ردّ|احكي|احكيلي|احكِ|قول|قولي|قلي|قل لي|تكلم|تكلّم|تحدث|تحدّث)[^.?!؟]{0,15}"
REQUEST = {
    'en': re.compile(_VERB_EN + r"\bin english\b|\bin english,? please\b|" + _VERB_FR + r"\ben anglais\b|"
                     + _VERB_AR + r"(بالانجليزي|بالإنجليزي|بالانكليزي|بالإنكليزي|بالانجليزية|بالإنجليزية|باللغة الانجليزية|باللغة الإنجليزية)", re.I),
    'fr': re.compile(_VERB_EN + r"\bin french\b|\bin french,? please\b|" + _VERB_FR + r"\ben fran[cç]ais\b|"
                     + _VERB_AR + r"(بالفرنسي|بالفرنسية|باللغة الفرنسية)", re.I),
    'ar': re.compile(_VERB_EN + r"\bin arabic\b|\bin arabic,? please\b|" + _VERB_FR + r"\ben arabe\b|"
                     + _VERB_AR + r"(بالعربي|بالعربية|باللغة العربية)", re.I),
}


def requested_language(question):
    """The answer language the person explicitly asked for, else None (the session language applies)."""
    found = [code for code, pattern in REQUEST.items() if pattern.search(question or '')]
    return found[0] if len(found) == 1 else None
