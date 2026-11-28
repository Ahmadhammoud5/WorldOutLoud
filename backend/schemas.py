"""JSON responses exposed to mobile and other API clients."""

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str = "ok"


class AnswerResponse(BaseModel):
    answer: str
    model: str


class TranscriptionResponse(BaseModel):
    text: str
    language: str | None
    transcription_seconds: float
    # Internal (excluded to keep the /transcribe shape): the Whisper model that produced this text (null when
    # no inference ran) and why a requested Arabic model was not used.
    model: str | None = Field(default=None, exclude=True)
    model_note: str | None = Field(default=None, exclude=True)
    device: str | None = Field(default=None, exclude=True)  # "gpu" or "cpu"
    breakdown: dict | None = Field(default=None, exclude=True)  # wait/decode/model seconds
    # Automatic language only: Whisper's own detection, its en/fr/ar probabilities, the chosen language and whether
    # the audio was decoded again in it (diagnostics; never audio or the transcript).
    detection: dict | None = Field(default=None, exclude=True)


class AssistantResponse(BaseModel):
    question: str = Field(min_length=1, max_length=2000, description="Recognized question, without translation")
    language: str | None = Field(description="Whisper language code; null if unavailable")
    answer: str = Field(min_length=1)
    speech_model: str
    vision_model: str
    transcription_seconds: float = Field(ge=0)
    retrieval_seconds: float = Field(
        default=0.0, ge=0, description="Frame-provider elapsed time, excluding image validation"
    )
    answering_seconds: float = Field(ge=0)
    total_seconds: float = Field(ge=0)
