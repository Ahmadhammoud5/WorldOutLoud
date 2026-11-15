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
