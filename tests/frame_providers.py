"""Test-only retrieval adapters. Never imported by the production backend."""

import asyncio
from collections import deque

from backend.assistant.frames import FrameRequest, VisualFrame


class MockFrameProvider:
    """Script real fixture bytes, missing evidence (None), or retrieval failures."""

    def __init__(self, *outcomes: VisualFrame | None | Exception):
        self.outcomes = deque(outcomes)
        self.requests: list[FrameRequest] = []

    async def retrieve(self, request: FrameRequest) -> VisualFrame | None:
        self.requests.append(request)
        if not self.outcomes:
            raise AssertionError("Unexpected extra retrieval call")
        outcome = self.outcomes.popleft()
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class WaitingFrameProvider:
    """Simulate an unavailable service that never responds, until cancelled."""

    def __init__(self):
        self.cancelled = False

    async def retrieve(self, request: FrameRequest) -> VisualFrame | None:
        try:
            await asyncio.Event().wait()
        finally:
            self.cancelled = True
