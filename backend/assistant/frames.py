"""Integration boundary for Mira's future frame retrieval component."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VisualFrame:
    """One real camera or stored image, encoded as JPEG/PNG/WebP, never a placeholder.

    Bytes must be materialized by the adapter, not a path, URL, base64 string,
    object label or OCR result. The provider owns relevance and temporal scope;
    these bytes alone do not establish that a stored scene is still current.
    """

    image: bytes
    content_type: str


@dataclass(frozen=True)
class FrameRequest:
    """Validated upload and trimmed, untranslated question for one independent call.

    No user identity, authorized search scope or capture timestamp is supplied.
    Adapters must not infer permission to search other users' stored frames.
    """

    question: str
    language: str | None
    supplied_frame: VisualFrame


class FrameProvider(Protocol):
    async def retrieve(self, request: FrameRequest) -> VisualFrame | None:
        """Select supplied or stored evidence; None means no suitable evidence.

        Raise on retrieval/service failure. Use async I/O or offload blocking
        work, support cancellation and concurrent calls, and retain no request
        media. Never silently substitute stale evidence for a current view.
        """
        ...


class SuppliedImageProvider:
    async def retrieve(self, request: FrameRequest) -> VisualFrame:
        """Use only the uploaded image. No database lookup or simulated retrieval."""
        return request.supplied_frame
