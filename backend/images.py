"""Validate uploaded images before passing their bytes to Ollama."""

from io import BytesIO

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
SUPPORTED_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}


def validate_image(data: bytes) -> None:
    if not data:
        raise HTTPException(status_code=400, detail="The image file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image must be at most 10 MiB.")

    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > MAX_IMAGE_PIXELS:
                raise HTTPException(status_code=413, detail="Image must be at most 20 megapixels.")
            image.verify()
        # verify() checks structure; decoding also catches truncated image data.
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            image.load()
    except Image.DecompressionBombError as exc:
        raise HTTPException(status_code=413, detail="Image dimensions are too large.") from exc
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError) as exc:
        raise HTTPException(
            status_code=400, detail="Invalid or damaged image. Use a JPEG, PNG, or WebP file."
        ) from exc
