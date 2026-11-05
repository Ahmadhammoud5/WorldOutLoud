"""Compose the existing speech and vision services without calling HTTP endpoints."""

import logging
from time import perf_counter

from starlette.concurrency import run_in_threadpool

from backend.ai.ollama_client import VisualAssistant
from backend.assistant.frames import FrameProvider, FrameRequest, VisualFrame
from backend.images import SUPPORTED_CONTENT_TYPES, validate_image
from backend.schemas import AssistantResponse
from backend.speech.transcriber import SpeechTranscriber

logger = logging.getLogger(__name__)
MAX_QUESTION_CHARACTERS = 2000


class WorkflowError(Exception):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code


async def validate_frame(frame: VisualFrame) -> None:
    if frame.content_type not in SUPPORTED_CONTENT_TYPES:
        raise WorkflowError(415, "Use a JPEG, PNG, or WebP image.")
    await run_in_threadpool(validate_image, frame.image)


class AssistantWorkflow:
    def __init__(
        self,
        transcriber: SpeechTranscriber,
        vision: VisualAssistant,
        frames: FrameProvider,
    ) -> None:
        self.transcriber = transcriber
        self.vision = vision
        self.frames = frames

    async def ask(self, audio: bytes, supplied_frame: VisualFrame) -> AssistantResponse:
        started = perf_counter()
        # Reject invalid visual evidence before spending time on either model.
        await validate_frame(supplied_frame)
        transcription = await run_in_threadpool(self.transcriber.transcribe, audio)
        question = transcription.text.strip()
        if not question:
            raise WorkflowError(422, "No speech was recognized. Record a question and retry.")
        if len(question) > MAX_QUESTION_CHARACTERS:
            raise WorkflowError(422, "Recognized question must be at most 2000 characters.")

        try:
            frame = await self.frames.retrieve(FrameRequest(question, transcription.language, supplied_frame))
        except Exception as exc:
            logger.exception("Visual evidence selection failed")
            raise WorkflowError(503, "Visual evidence is unavailable. Retry or check the backend logs.") from exc
        if frame is None:
            raise WorkflowError(404, "No visual evidence is available for this question.")
        if frame is not supplied_frame:
            await validate_frame(frame)

        answering_started = perf_counter()
        answer = await self.vision.answer(frame.image, question)
        answering_finished = perf_counter()
        return AssistantResponse(
            question=question,
            language=transcription.language,
            answer=answer,
            speech_model=self.transcriber.model_name,
            vision_model=self.vision.model,
            transcription_seconds=transcription.transcription_seconds,
            answering_seconds=round(answering_finished - answering_started, 3),
            total_seconds=round(answering_finished - started, 3),
        )
