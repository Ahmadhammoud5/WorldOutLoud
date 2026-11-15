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


def word_errors(reference: str, hypothesis: str) -> dict:
    """Whitespace-token WER after NFC; case, accents, punctuation and digits stay.

    This is not an Arabic morphological tokenizer. Empty-reference insertions
    have undefined WER (None); both empty has WER zero. WER may exceed one.
    """
    expected = unicodedata.normalize("NFC", reference).split()
    actual = unicodedata.normalize("NFC", hypothesis).split()
    previous = list(range(len(actual) + 1))
    for row, token in enumerate(expected, 1):
        current = [row]
        for column, other in enumerate(actual, 1):
            current.append(min(current[-1] + 1, previous[column] + 1,
                               previous[column - 1] + (token != other)))
        previous = current
    edits, count = previous[-1], len(expected)
    return {"edits": edits, "words": count,
            "wer": edits / count if count else (0.0 if not edits else None)}


def recognition_metrics(reference: str, hypothesis: str) -> dict:
    """Score raw API-order text; normalize only for scoring, never OCR evidence."""
    return {"character": character_errors(reference, hypothesis),
            "word": word_errors(reference, hypothesis),
            "exact_match": unicodedata.normalize("NFC", reference) == unicodedata.normalize("NFC", hypothesis),
            "verbatim_exact_match": reference == hypothesis}


def aggregate_metrics(records: list[dict]) -> dict:
    """Micro-average independent image edit counts, not concatenated-page edits."""
    chars = sum(item["character"]["characters"] for item in records)
    char_edits = sum(item["character"]["edits"] for item in records)
    words = sum(item["word"]["words"] for item in records)
    word_edits = sum(item["word"]["edits"] for item in records)
    return {"images": len(records), "character_edits": char_edits, "reference_characters": chars,
            "cer": (char_edits / chars if chars else (0.0 if not char_edits else None)) if records else None,
            "word_edits": word_edits, "reference_words": words,
            "wer": (word_edits / words if words else (0.0 if not word_edits else None)) if records else None,
            "exact_matches": sum(item["exact_match"] for item in records),
            "exact_match_accuracy": sum(item["exact_match"] for item in records) / len(records) if records else None}
