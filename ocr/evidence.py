"""Versioned evidence conversion only: no inference, networking or persistence."""

import math
from numbers import Real
from typing import Sequence

from .extractor import ARABIC_PROFILES, RECOGNITION_MODELS, OCRLine


def _number(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("OCR evidence requires finite numeric values.")
    try:
        number = float(value)
    except (ValueError, OverflowError):
        raise ValueError("OCR evidence requires finite numeric values.") from None
    if not math.isfinite(number):
        raise ValueError("OCR evidence requires finite numeric values.")
    return number


def build_evidence(lines: Sequence[OCRLine], *, language: str, arabic_profile: str = "default",
                   image_size: tuple[int, int] | None = None,
                   processing_seconds: float | None = None) -> dict:
    """Convert existing lines without sorting, normalization, clipping or inference.

    Language/profile are configured, not detected. image_size is caller-supplied
    (width, height) in the exact OCR input space. No owner/frame IDs or timestamps
    are invented. Optional metadata describes this call, not current-scene truth.
    """
    if not isinstance(language, str) or language.strip().lower() not in RECOGNITION_MODELS:
        raise ValueError("Unsupported OCR language. Choose en, fr, or ar.")
    language = language.strip().lower()
    if not isinstance(arabic_profile, str) or arabic_profile not in ARABIC_PROFILES:
        raise ValueError("Unsupported Arabic profile.")
    if language != "ar" and arabic_profile != "default":
        raise ValueError("Arabic tuning profiles require language ar.")
    if not isinstance(lines, Sequence) or isinstance(lines, (str, bytes)):
        raise ValueError("Provide a sequence of OCRLine values.")
    converted = []
    for line in lines:
        if not isinstance(line, OCRLine) or not isinstance(line.text, str) or not line.text.strip():
            raise ValueError("Provide nonblank OCRLine values.")
        score = _number(line.confidence)
        if not 0 <= score <= 1:
            raise ValueError("OCR confidence must be between zero and one.")
        if (not isinstance(line.coordinates, (tuple, list)) or len(line.coordinates) != 4
                or any(not isinstance(point, (tuple, list)) or len(point) != 2 for point in line.coordinates)):
            raise ValueError("OCR polygons must have four x/y points.")
        converted.append({"text": line.text, "confidence": score,
                          "coordinates": [[_number(x), _number(y)] for x, y in line.coordinates]})
    result = {"schema_version": "1.0", "engine": "paddleocr", "language": language,
              "arabic_profile": arabic_profile, "text": "\n".join(line["text"] for line in converted),
              "lines": converted,
              "coordinate_system": {"units": "pixels", "origin": "top_left", "x_direction": "right",
                                    "y_direction": "down", "reference": "ocr_input",
                                    "polygon_order": "vendor", "reading_order": "vendor_unmodified"}}
    metadata = {}
    if image_size is not None:
        if (not isinstance(image_size, (tuple, list)) or len(image_size) != 2
                or any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in image_size)):
            raise ValueError("Image size must contain positive integer width and height.")
        metadata["image_size"] = dict(zip(("width", "height"), image_size))
    if processing_seconds is not None:
        seconds = _number(processing_seconds)
        if seconds < 0:
            raise ValueError("Processing time must be nonnegative.")
        metadata["processing_seconds"] = seconds
    if metadata:
        result["metadata"] = metadata
    return result
