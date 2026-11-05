"""JSON responses exposed to mobile and other API clients."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    status: str = "ok"


class AnswerResponse(BaseModel):
    answer: str
    model: str


class TranscriptionResponse(BaseModel):
    text: str
    language: str | None
    transcription_seconds: float
