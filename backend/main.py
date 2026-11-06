"""Run from the repository root: python -m uvicorn backend.main:app --reload."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from ollama import AsyncClient
from starlette.concurrency import run_in_threadpool

from backend.ai.ollama_client import AssistantError, VisualAssistant
from backend.assistant.frames import FrameProvider, SuppliedImageProvider, VisualFrame
from backend.assistant.orchestrator import AssistantWorkflow, WorkflowError
from backend.config import Settings
from backend.images import MAX_IMAGE_BYTES, SUPPORTED_CONTENT_TYPES, validate_image
from backend.schemas import AnswerResponse, AssistantResponse, HealthResponse, TranscriptionResponse
from backend.speech.transcriber import MAX_AUDIO_BYTES, SpeechTranscriber, TranscriptionError


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    app.state.settings = settings
    client = AsyncClient(
        host=settings.ollama_host,
        timeout=httpx.Timeout(settings.ollama_timeout_seconds, connect=5.0),
        trust_env=False,
    )
    app.state.assistant = VisualAssistant(client, settings.model)
    app.state.transcriber = SpeechTranscriber()
    app.state.frame_provider = SuppliedImageProvider()
    try:
        yield
    finally:
        await client.close()


app = FastAPI(title="WorldOutLoud AI Backend", version="0.3.0", lifespan=lifespan)
TEST_UI_DIRECTORY = Path(__file__).resolve().parents[1] / "web" / "local-test"
app.mount("/test-assets", StaticFiles(directory=TEST_UI_DIRECTORY), name="test-assets")


@app.get("/test", include_in_schema=False)
async def local_test_page() -> FileResponse:
    return FileResponse(TEST_UI_DIRECTORY / "index.html")


def get_assistant(request: Request) -> VisualAssistant:
    return request.app.state.assistant


def get_transcriber(request: Request) -> SpeechTranscriber:
    return request.app.state.transcriber


def get_frame_provider(request: Request) -> FrameProvider:
    return request.app.state.frame_provider


def get_assistant_workflow(
    request: Request,
    transcriber: Annotated[SpeechTranscriber, Depends(get_transcriber)],
    vision: Annotated[VisualAssistant, Depends(get_assistant)],
    frames: Annotated[FrameProvider, Depends(get_frame_provider)],
) -> AssistantWorkflow:
    return AssistantWorkflow(
        transcriber, vision, frames,
        retrieval_timeout_seconds=request.app.state.settings.frame_retrieval_timeout_seconds,
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    """Server liveness only; this does not load or check the model."""
    return HealthResponse()


@app.post("/ask", response_model=AnswerResponse)
async def ask(
    image: Annotated[UploadFile, File(description="JPEG, PNG, or WebP; at most 10 MiB / 20 MP")],
    question: Annotated[str, Form(min_length=1, max_length=2000)],
    assistant: Annotated[VisualAssistant, Depends(get_assistant)],
) -> AnswerResponse:
    question = question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be blank.")
    if image.content_type not in SUPPORTED_CONTENT_TYPES:
        raise HTTPException(status_code=415, detail="Use a JPEG, PNG, or WebP image.")

    # Bound the bytes read into application memory; never retain the upload.
    try:
        image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
    finally:
        await image.close()
    await run_in_threadpool(validate_image, image_bytes)

    try:
        answer = await assistant.answer(image_bytes, question)
    except AssistantError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return AnswerResponse(answer=answer, model=assistant.model)


@app.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe(
    audio: Annotated[UploadFile, File(description="Audio recording; at most 10 MiB and 60 seconds")],
    transcriber: Annotated[SpeechTranscriber, Depends(get_transcriber)],
) -> TranscriptionResponse:
    try:
        audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    finally:
        await audio.close()

    try:
        return await run_in_threadpool(transcriber.transcribe, audio_bytes)
    except TranscriptionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@app.post("/assistant/ask", response_model=AssistantResponse)
async def assistant_ask(
    audio: Annotated[UploadFile, File(description="Question recording; at most 10 MiB and 60 seconds")],
    image: Annotated[UploadFile, File(description="Visual evidence: JPEG, PNG, or WebP; at most 10 MiB / 20 MP")],
    workflow: Annotated[AssistantWorkflow, Depends(get_assistant_workflow)],
) -> AssistantResponse:
    try:
        image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
        audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    finally:
        await image.close()
        await audio.close()

    try:
        return await workflow.ask(audio_bytes, VisualFrame(image_bytes, image.content_type or ""))
    except (TranscriptionError, AssistantError, WorkflowError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
