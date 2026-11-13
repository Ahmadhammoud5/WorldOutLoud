"""Local image OCR using a lazy, reusable PaddleOCR 3.x CPU pipeline."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import Lock
from types import MappingProxyType
from typing import Any
import warnings

import numpy as np
from PIL import Image

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
DEFAULT_MODEL_ROOT = Path(__file__).resolve().parents[1] / "models" / "ocr"
RECOGNITION_MODELS = MappingProxyType({
    "en": "en_PP-OCRv5_mobile_rec",
    "fr": "latin_PP-OCRv5_mobile_rec",
    "ar": "arabic_PP-OCRv5_mobile_rec",
})
ARABIC_PROFILES = MappingProxyType({
    "default": MappingProxyType({}),
    # Opt-in: measured on large synthetic Arabic signs. A held-out smaller-font
    # case regressed, so this must not replace the original default profile.
    "compact": MappingProxyType({"text_det_limit_side_len": 960,
                                  "text_det_limit_type": "max",
                                  "text_det_unclip_ratio": 2.0}),
    "binarized": MappingProxyType({}),
})


class OCRError(Exception):
    """Public, sanitized OCR failure; no source paths or media in messages."""


class OCRInputError(OCRError, ValueError):
    """Missing, invalid, or oversized image."""


class OCRModelError(OCRError, RuntimeError):
    """Local model configuration or initialization failed."""


class OCRInferenceError(OCRError, RuntimeError):
    """Inference failed or returned malformed output (distinct from no text)."""


@dataclass(frozen=True)
class OCRLine:
    text: str
    confidence: float
    coordinates: tuple[tuple[float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        """JSON-compatible values, without Paddle/NumPy objects."""
        return {
            "text": self.text,
            "confidence": self.confidence,
            "coordinates": [list(point) for point in self.coordinates],
        }


def _model_name(directory: Path) -> str:
    import yaml

    with (directory / "inference.yml").open(encoding="utf-8") as config_file:
        name = yaml.safe_load(config_file)["Global"]["model_name"]
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Missing local model name")
    return name


def _load_pipeline(detection_dir: Path, recognition_dir: Path):
    # PaddleX validates model names against the export manifest. Without explicit
    # names it would use the default language/model pair even with custom paths.
    detection_name = _model_name(detection_dir)
    recognition_name = _model_name(recognition_dir)
    # Importing this library or showing CLI help must not initialize Paddle.
    from paddleocr import PaddleOCR

    return PaddleOCR(
        text_detection_model_name=detection_name,
        text_detection_model_dir=str(detection_dir),
        text_recognition_model_name=recognition_name,
        text_recognition_model_dir=str(recognition_dir),
        device="cpu",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )


def _local_model_dir(value: str | Path) -> Path:
    try:
        path = Path(value).expanduser().resolve()
        # Require a complete local 3.x inference export before importing Paddle.
        required = ("inference.json", "inference.pdiparams", "inference.yml")
        if not all((path / name).is_file() and (path / name).stat().st_size
                   for name in required):
            raise ValueError
        return path
    except (OSError, TypeError, ValueError, RuntimeError):
        raise OCRModelError("Provide complete local PaddleOCR 3.x model directories.") from None


def _read_image(image: str | Path | np.ndarray) -> np.ndarray:
    if isinstance(image, (str, Path)):
        try:
            # Decode here so URLs, PDFs, batches and directories never reach Paddle.
            with Path(image).open("rb") as source:
                data = source.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                raise OCRInputError("Image must be at most 10 MiB.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as decoded:
                    if decoded.width * decoded.height > MAX_IMAGE_PIXELS:
                        raise OCRInputError("Image must be at most 20 megapixels.")
                    if getattr(decoded, "n_frames", 1) != 1:
                        raise OCRInputError("Provide one still image.")
                    array = np.asarray(decoded.convert("RGB"))[:, :, ::-1].copy()
        except OCRInputError:
            raise
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError,
                Image.DecompressionBombWarning):
            raise OCRInputError("Cannot read image. Use a local JPEG, PNG, or WebP file.") from None
    elif isinstance(image, np.ndarray):
        if image.dtype != np.uint8 or image.ndim not in (2, 3):
            raise OCRInputError("Array must be uint8 grayscale or HxWx3 BGR.")
        if image.ndim == 3 and image.shape[2] != 3:
            raise OCRInputError("Array must be uint8 grayscale or HxWx3 BGR.")
        if not image.shape[0] or not image.shape[1]:
            raise OCRInputError("Image must not be empty.")
        if image.shape[0] * image.shape[1] > MAX_IMAGE_PIXELS:
            raise OCRInputError("Image must be at most 20 megapixels.")
        array = (np.repeat(image[:, :, None], 3, axis=2) if image.ndim == 2
                 else image.copy(order="C"))
    else:
        raise OCRInputError("Provide a local image path or NumPy array.")
    return array


def _parse_prediction(predictions) -> list[OCRLine]:
    # One input image must yield exactly one result. Zero detections are represented
    # by empty aligned fields, not a missing result or a failed prediction.
    pages = list(predictions)
    if len(pages) != 1:
        raise ValueError("Expected one image result")
    page = pages[0]
    texts, scores, polygons = page["rec_texts"], page["rec_scores"], page["rec_polys"]
    if not len(texts) == len(scores) == len(polygons):
        raise ValueError("Unaligned OCR output")
    lines = []
    for text, score, polygon in zip(texts, scores, polygons):
        if not isinstance(text, str):
            raise ValueError("Invalid text")
        confidence = float(score)
        points = np.asarray(polygon, dtype=float)
        if (not np.isfinite(confidence) or not 0 <= confidence <= 1
                or points.shape != (4, 2) or not np.isfinite(points).all()):
            raise ValueError("Invalid confidence or coordinates")
        if text.strip():
            lines.append(OCRLine(text, confidence, tuple(
                (float(x), float(y)) for x, y in points
            )))
    return lines


def _binarize(image: np.ndarray) -> np.ndarray:
    """Opt-in OCR-only Otsu preprocessing; same size/coordinate space as input."""
    import cv2

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    return cv2.cvtColor(binary, cv2.COLOR_GRAY2BGR)


class OCRExtractor:
    """Reuse one instance per language/model pair; calls are serialized.

    Language explicitly selects a validated local recognition model. Keep one
    instance per language and reuse it across frames; no global media/model cache.
    """

    def __init__(self, *, detection_model_dir: str | Path | None = None,
                 recognition_model_dir: str | Path | None = None, language: str = "en",
                 model_root: str | Path = DEFAULT_MODEL_ROOT, arabic_profile: str = "default"):
        if not isinstance(language, str) or language.strip().lower() not in RECOGNITION_MODELS:
            raise ValueError("Unsupported OCR language. Choose en, fr, or ar.")
        self._language = language.strip().lower()
        if not isinstance(arabic_profile, str) or arabic_profile not in ARABIC_PROFILES:
            raise ValueError("Unsupported Arabic profile. Choose default, compact, or binarized.")
        if self.language != "ar" and arabic_profile != "default":
            raise ValueError("Arabic tuning profiles require language ar.")
        self._arabic_profile = arabic_profile
        root = Path(model_root)
        self._detection_dir = (detection_model_dir if detection_model_dir is not None
                               else root / "PP-OCRv5_mobile_det_infer")
        self._recognition_dir = (recognition_model_dir if recognition_model_dir is not None
                                 else root / f"{RECOGNITION_MODELS[self.language]}_infer")
        self._pipeline = None
        self._lock = Lock()

    @property
    def language(self) -> str:
        """Configured language, never an automatically detected language."""
        return self._language

    @property
    def arabic_profile(self) -> str:
        """Explicit immutable tuning profile; default preserves prior behavior."""
        return self._arabic_profile

    def initialize(self) -> None:
        """Optionally pre-load local models without an image; safe to call repeatedly.

        Construction remains lazy. This uses the inference lock so concurrent
        initialize/extract calls cannot load or access the same pipeline twice.
        """
        with self._lock:
            self._initialize_locked()

    def _initialize_locked(self) -> None:
        if self._pipeline is None:
            detection = _local_model_dir(self._detection_dir)
            recognition = _local_model_dir(self._recognition_dir)
            try:
                if _model_name(recognition) != RECOGNITION_MODELS[self.language]:
                    raise OCRModelError("Recognition model does not match the configured OCR language.")
                self._pipeline = _load_pipeline(detection, recognition)
            except OCRModelError:
                raise
            except Exception:
                raise OCRModelError("Unable to initialize local OCR models.") from None

    def extract_text(self, image: str | Path | np.ndarray) -> list[OCRLine]:
        """Extract lines, confidence scores and pixel polygons; [] means no text.

        Paths are local JPEG/PNG/WebP files. Arrays are uint8 grayscale or BGR.
        Does not retain images/results; CPU inference blocks the calling thread.
        """
        array = _read_image(image)
        with self._lock:
            self._initialize_locked()
            try:
                if self.arabic_profile == "binarized":
                    array = _binarize(array)
                options = ARABIC_PROFILES[self.arabic_profile] if self.language == "ar" else {}
                return _parse_prediction(self._pipeline.predict(input=array, **options))
            except Exception:
                # Do not expose paths, recognized text or vendor exception details.
                raise OCRInferenceError("OCR inference failed or returned invalid output.") from None
