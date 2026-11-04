"""Run from the repository root: python -m uvicorn backend.main:app --reload."""

from contextlib import asynccontextmanager
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from ollama import AsyncClient
from starlette.concurrency import run_in_threadpool

from backend.ai.ollama_client import AssistantError, VisualAssistant
from backend.config import Settings
from backend.images import MAX_IMAGE_BYTES, SUPPORTED_CONTENT_TYPES, validate_image
from backend.schemas import AnswerResponse, HealthResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    client = AsyncClient(
        host=settings.ollama_host,
        timeout=httpx.Timeout(settings.ollama_timeout_seconds, connect=5.0),
        trust_env=False,
    )
    app.state.assistant = VisualAssistant(client, settings.model)
    try:
        yield
    finally:
        await client.close()


app = FastAPI(title="WorldOutLoud AI Backend", version="0.1.0", lifespan=lifespan)


def get_assistant(request: Request) -> VisualAssistant:
    return request.app.state.assistant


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
