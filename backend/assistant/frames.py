"""Integration boundary for Mira's future frame retrieval component."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VisualFrame:
    """Actual encoded image bytes and their MIME type; never a fabricated frame."""

    image: bytes
    content_type: str


@dataclass(frozen=True)
class FrameRequest:
    question: str
    language: str | None
    supplied_frame: VisualFrame


class FrameProvider(Protocol):
    async def retrieve(self, request: FrameRequest) -> VisualFrame | None:
        """Return one real relevant frame, or None when visual evidence is unavailable."""
        ...


class SuppliedImageProvider:
    async def retrieve(self, request: FrameRequest) -> VisualFrame:
        """Use only the uploaded image. No database lookup or simulated retrieval."""
        return request.supplied_frame
