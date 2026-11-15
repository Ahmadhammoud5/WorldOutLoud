"""Karim's standalone OCR library; independent of the FastAPI backend."""

from .extractor import (
    OCRError,
    OCRExtractor,
    OCRInferenceError,
    OCRInputError,
    OCRLine,
    OCRModelError,
)

from .evidence import build_evidence

__all__ = [
    "OCRError", "OCRExtractor", "OCRInferenceError", "OCRInputError",
    "OCRLine", "OCRModelError", "build_evidence",
]
