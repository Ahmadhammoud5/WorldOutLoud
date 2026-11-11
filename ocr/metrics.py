"""Evaluation metrics only; never changes recognized output."""

import unicodedata


def edit_distance(reference: str, hypothesis: str) -> int:
    """Levenshtein edits on NFC Unicode code points (not visual glyph order)."""
    reference = unicodedata.normalize("NFC", reference)
    hypothesis = unicodedata.normalize("NFC", hypothesis)
    previous = list(range(len(hypothesis) + 1))
    for row, expected in enumerate(reference, 1):
        current = [row]
        for column, actual in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (expected != actual)))
        previous = current
    return previous[-1]


def character_errors(reference: str, hypothesis: str) -> dict:
    """CER = edits/reference code points, including spaces and punctuation.

    An empty reference with nonempty output has undefined CER (None).
    Pool edit/character counts across samples rather than averaging sample CERs.
    """
    count = len(unicodedata.normalize("NFC", reference))
    edits = edit_distance(reference, hypothesis)
    return {"edits": edits, "characters": count,
            "cer": edits / count if count else (0.0 if not edits else None)}


def fixture_rows(lines: list[dict], row_count: int) -> list[str]:
    """Diagnostic alignment for our renderer's known rows; not product ordering.

    Assign by vertical center, then sort RTL segments by horizontal center.
    This uses fixture geometry only, never expected text to select/repair output.
    """
    rows = [[] for _ in range(row_count)]
    for line in lines:
        points = line["coordinates"]
        x = sum(point[0] for point in points) / len(points)
        y = sum(point[1] for point in points) / len(points)
        row = min(range(row_count), key=lambda index: abs(y - (80 + 170 * index)))
        rows[row].append((x, line["text"]))
    return [" ".join(text for _, text in sorted(row, key=lambda value: -value[0]))
            for row in rows]
