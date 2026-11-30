"""Structured visual-memory events built from real OCR evidence of stored (redacted) frames.

An event is created only from OCR lines that were actually recognised on a
stored frame (confidence >= OCR_MIN_CONFIDENCE). Nothing is invented:

* ``kind`` comes from the recognised text itself (room-number pattern, exit
  words, direction words) — "text_pattern" in ``details.kind_basis``.
* ``details.door`` is ``text_on_door`` only when a door detector found a door
  box that contains the text, ``door_in_view`` when a door was detected
  elsewhere, ``not_detected`` when the detector ran and found none, and
  ``unknown`` when no door detector ran.
* Similar text seen again within ``MERGE_SECONDS`` updates the same event (the
  better reading is kept); a different text, even on an identical-looking door,
  is a new event.
"""
from difflib import SequenceMatcher
import re
import unicodedata

MIN_LINE_CONFIDENCE = 0.7
MERGE_SECONDS = 45.0
MERGE_SIMILARITY = 0.8
EVENT_LIMIT = 60          # per session; oldest events (and their protected frames) are released first

ROOM = re.compile(r'(?<![\w])(?:room|rm|salle|bureau|office|lab|labo|classe|class|porte|door|غرفة|قاعة|مكتب|مختبر)?\s*'
                  r'[#№]?\s*([a-z]?-?\d{1,4}[a-z]?)(?![\w])', re.IGNORECASE)
EXIT = ('exit', 'sortie', 'مخرج', 'emergency', 'secours', 'طوارئ')
DIRECTION = ('←', '→', '↑', '↓', '⬅', '➡', 'left', 'right', 'gauche', 'droite', 'يمين', 'يسار', 'this way', 'par ici')


def fold(text):
    """Case/diacritic/digit-script folding for comparisons (Arabic-Indic digits -> ASCII)."""
    text = ''.join(str(unicodedata.decimal(c)) if c.isdecimal() else c
                   for c in unicodedata.normalize('NFKD', text.casefold()) if not unicodedata.combining(c))
    return ' '.join(text.split())


def reading_order(lines, language):
    """Rows top-to-bottom; within a row left-to-right (right-to-left for Arabic)."""
    def centre(line):
        xs = [p[0] for p in line['coordinates']]; ys = [p[1] for p in line['coordinates']]
        return sum(xs) / 4, sum(ys) / 4, max(ys) - min(ys)
    placed = sorted(((centre(line), line) for line in lines), key=lambda item: item[0][1])
    rows = []
    for (x, y, h), line in placed:
        if rows and abs(rows[-1][0] - y) <= max(h, rows[-1][1]) * 0.6:
            rows[-1][2].append((x, line))
        else:
            rows.append([y, h, [(x, line)]])
    ordered = []
    for _, _, row in rows:
        ordered += [line for _, line in sorted(row, key=lambda item: -item[0] if language == 'ar' else item[0])]
    return ordered


def sign_text(evidence, min_confidence=MIN_LINE_CONFIDENCE):
    """(text, mean confidence, kept lines) from OCR evidence; ('', 0, []) if nothing reliable."""
    lines = [line for line in (evidence or {}).get('lines', [])
             if float(line.get('confidence', 0)) >= min_confidence and line.get('text', '').strip()]
    lines = reading_order(lines, (evidence or {}).get('language'))
    text = ' '.join(line['text'].strip() for line in lines)
    confidence = sum(float(line['confidence']) for line in lines) / len(lines) if lines else 0.0
    characters = [ch for ch in text if ch.isalnum()]
    # Fragments ("05", "NT") read from partial views or small plates were measured to pollute
    # "last door" answers: require 3+ characters, and 3+ confident digits for digits-only text.
    if len(characters) < 3 or (all(ch.isdigit() for ch in characters) and confidence < 0.85):
        return '', 0.0, []
    return text, confidence, lines


def classify(text):
    """(kind, room numbers) from the recognised text only."""
    folded = fold(text)
    # Printed quantities and dates ("500 ml", "EXP 12/2027") are not room numbers (measured: a bottle label
    # "MINERAL WATER 500 ml" was classed as a room sign and then answered door questions).
    for pattern in (EXPIRY, QUANTITY, DATE):
        folded = pattern.sub(' ', folded)
    numbers = sorted({match.group(1).replace('-', '') for match in ROOM.finditer(folded)
                      if any(ch.isdigit() for ch in match.group(1))})
    if any(word in folded for word in EXIT):
        return 'exit_sign', numbers
    if numbers:
        return 'room_sign', numbers
    if any(word in folded for word in DIRECTION):
        return 'direction_sign', numbers
    return 'text', numbers


def door_relation(lines, doors):
    """Relation of the text to detected doors (pixel boxes), or 'unknown' without a door detector."""
    if doors is None:
        return 'unknown'
    if not doors:
        return 'not_detected'
    for line in lines:
        xs = [p[0] for p in line['coordinates']]; ys = [p[1] for p in line['coordinates']]
        cx, cy = sum(xs) / 4, sum(ys) / 4
        for x1, y1, x2, y2 in doors:
            pad_x, pad_y = (x2 - x1) * 0.15, (y2 - y1) * 0.1   # plates are often just beside the frame
            if x1 - pad_x <= cx <= x2 + pad_x and y1 - pad_y <= cy <= y2 + pad_y:
                return 'text_on_door'
    return 'door_in_view'


def similar(a, b):
    return SequenceMatcher(None, fold(a), fold(b)).ratio() >= MERGE_SIMILARITY


# --- What the text was written on (2026-11-23) ---------------------------------------------------------------
# Detector class names (YOLOE-26n prompt-free vocabulary, COCO for YOLO26n) -> the object word used in answers.
# Only these carriers are named; anything else stays "unknown" (the text is still remembered).
CARRIERS = {
    'door': {'door', 'glass door', 'screen door', 'elevator door', 'bathroom door', 'garage door', 'shower door', 'barn door'},
    'bottle': {'bottle', 'glass bottle', 'beer bottle', 'wine bottle', 'baby bottle', 'thermos bottle', 'water bottle'},
    'can': {'can', 'beer can', 'milk can', 'tin'},
    'jar': {'jar', 'glass jar'},
    'box': {'box', 'cardboard box', 'carton', 'gift box', 'lunch box', 'cigar box', 'package'},
    'cup': {'cup', 'mug', 'coffee cup', 'paper cup'},
    'book': {'book', 'book cover', 'hardback book', 'paperback book', 'comic book', 'magazine'},
    'medicine': {'medicine'},
    'bag': {'bag', 'paper bag', 'shopping bag', 'grocery bag', 'gift bag'},
    'label': {'label', 'sticker'},
    'sign': {'sign', 'street sign', 'road sign', 'traffic sign', 'warning sign', 'parking sign', 'plaque', 'brass plaque',
             'placard', 'billboard', 'poster', 'movie poster', 'menu'},
    'paper': {'paper', 'document', 'envelope'},
    'screen': {'tv', 'television', 'monitor', 'computer monitor', 'laptop', 'cell phone', 'mobile phone'},
}
CARRIER_OF = {name: carrier for carrier, names in CARRIERS.items() for name in names}
# The door classes doors.DoorDetector.detect() used for the door relation (unchanged behaviour).
DOOR_CLASSES_FOR_EVENTS = {"door", "doorway", "glass door", "screen door", "elevator door", "bathroom door", "garage door",
                           "shower door"}
PRODUCTS = {'bottle', 'can', 'jar', 'box', 'cup', 'medicine', 'bag', 'label'}
CARRIER_MIN_CONFIDENCE = 0.25


def carrier_of(lines, objects, image_size):
    """The object the text was written on, or None. ``objects``: (class name, confidence, pixel box, source).

    The smallest named object whose box (padded 8%) contains the centres of most text lines wins; an object
    covering nearly the whole view says nothing about what the text is on. Measured support is reported."""
    width, height = image_size
    centres = []
    for line in lines:
        xs = [p[0] for p in line['coordinates']]; ys = [p[1] for p in line['coordinates']]
        centres.append((sum(xs) / len(xs), sum(ys) / len(ys)))
    if not centres:
        return None
    best = None
    for name, confidence, (x1, y1, x2, y2), source in objects:
        carrier = CARRIER_OF.get(str(name).lower())
        area = (x2 - x1) * (y2 - y1) / max(1.0, width * height)
        if carrier is None or float(confidence) < CARRIER_MIN_CONFIDENCE or area >= 0.9:
            continue
        pad_x, pad_y = 0.08 * (x2 - x1), 0.08 * (y2 - y1)
        inside = sum(x1 - pad_x <= cx <= x2 + pad_x and y1 - pad_y <= cy <= y2 + pad_y for cx, cy in centres) / len(centres)
        if inside < 0.6:
            continue
        key = (area, -float(confidence))   # the smallest containing object is what the text is on
        if best is None or key < best[0]:
            best = (key, {'label': carrier, 'detector_class': str(name).lower(), 'confidence': round(float(confidence), 2),
                          'source': source, 'lines_inside': round(inside, 2)}, (x1, y1, x2, y2))
    if best is None:
        return None
    if best[1]['label'] == 'label':
        # A detected label/sticker is printed on something: when a product box contains the label's centre,
        # the text is on that product ("the bottle"), measured end to end (YOLOE finds both boxes).
        lx1, ly1, lx2, ly2 = best[2]
        cx, cy = (lx1 + lx2) / 2, (ly1 + ly2) / 2
        holders = []
        for name, confidence, (x1, y1, x2, y2), source in objects:
            carrier = CARRIER_OF.get(str(name).lower())
            area = (x2 - x1) * (y2 - y1) / max(1.0, width * height)
            if (carrier in PRODUCTS and carrier != 'label' and float(confidence) >= CARRIER_MIN_CONFIDENCE and area < 0.9
                    and x1 <= cx <= x2 and y1 <= cy <= y2 and area > best[0][0]):
                holders.append((area, -float(confidence), carrier, name, confidence, source))
        if holders:
            area, _, carrier, name, confidence, source = min(holders)
            return {'label': carrier, 'detector_class': str(name).lower(), 'confidence': round(float(confidence), 2),
                    'source': source, 'lines_inside': best[1]['lines_inside'], 'via': 'label'}
    return best[1]


# Facts printed on labels, quoted exactly as read (never completed). A date is only explained when unambiguous.
QUANTITY = re.compile(r'(?<![\w.])(\d+(?:[.,]\d+)?)\s?(ml|mL|ML|cl|cL|l|L|ltr|litres?|liters?|g|gr|kg|mg|oz|fl\.? ?oz|مل|لتر|غ|غرام|كغ)(?![\w])')
EXPIRY = re.compile(r'(?:\b(?:exp(?:iry|\.)?|expires?|best before|bb|use by|dlc|dluo|à consommer avant|a consommer avant|'
                    r'à consommer de préférence avant|date limite)\b|صالح حتى|تاريخ الانتهاء|ينتهي|انتهاء)'
                    r'[\s:.]*(\d{1,2}\s?[/.\-]\s?\d{1,2}\s?[/.\-]\s?\d{2,4}|\d{1,2}\s?[/.\-]\s?\d{2,4}|\d{4}\s?[/.\-]\s?\d{1,2}(?:\s?[/.\-]\s?\d{1,2})?)',
                    re.IGNORECASE)
DATE = re.compile(r'(?<![\d/.\-])(\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{1,2}[/.\-]\d{4}|\d{4}[/.\-]\d{1,2}[/.\-]\d{1,2})(?![\d/.\-])')
MONTHS = {'en': ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
          'fr': ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'],
          'ar': ['كانون الثاني (يناير)', 'شباط (فبراير)', 'آذار (مارس)', 'نيسان (أبريل)', 'أيار (مايو)', 'حزيران (يونيو)',
                 'تموز (يوليو)', 'آب (أغسطس)', 'أيلول (سبتمبر)', 'تشرين الأول (أكتوبر)', 'تشرين الثاني (نوفمبر)', 'كانون الأول (ديسمبر)']}


def label_facts(text):
    """[{'type': 'quantity'|'expiry'|'date', 'text': exactly as read}] found in recognised text."""
    found, seen = [], set()
    for match in EXPIRY.finditer(text):
        found.append({'type': 'expiry', 'text': match.group(0).strip()}); seen.add(match.group(1).replace(' ', ''))
    for match in QUANTITY.finditer(text):
        found.append({'type': 'quantity', 'text': match.group(0).strip()})
    for match in DATE.finditer(text):
        if match.group(1).replace(' ', '') not in seen:
            found.append({'type': 'date', 'text': match.group(1)})
    return found


def explain_date(value, language):
    """'December 2027' only for an unambiguous month/year ("12/2027", "2027-12"); otherwise None (quote it)."""
    compact = value.replace(' ', '')
    match = re.fullmatch(r'(\d{1,2})[/.\-](\d{4})', compact) or re.fullmatch(r'(\d{4})[/.\-](\d{1,2})', compact)
    if not match:
        return None
    first, second = match.groups()
    month, year = (int(first), second) if len(second) == 4 else (int(second), first)
    if not 1 <= month <= 12:
        return None
    return f'{MONTHS[language][month - 1]} {year}'
