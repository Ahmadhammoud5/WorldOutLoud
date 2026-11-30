"""Run from the repository root: python -m uvicorn backend.main:app --reload."""

from contextlib import asynccontextmanager
import asyncio
import os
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
from backend.speech.transcriber import MAX_AUDIO_BYTES, SpeechTranscriber, TranscriptionError, arabic_selection, whisper_selection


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
    app.state.transcriber = SpeechTranscriber(*whisper_selection(), arabic=arabic_selection())
    from backend.integration.gpu_budget import GpuBudget
    app.state.gpu_budget = GpuBudget(app.state.assistant, app.state.transcriber)
    app.state.frame_provider = SuppliedImageProvider()
    app.state.integration = None
    app.state.local_access = None
    cleanup_task = None
    try:
        if os.environ.get("WOL_INTEGRATION_ENABLED") == "1":
            from backend.integration.service import IntegrationService, IntegrationSettings
            integration = IntegrationService(IntegrationSettings.from_env())
            app.state.integration = integration
            await integration.start()
            if os.environ.get("WOL_LOCAL_ORIGIN"):
                from backend.integration.local import LocalAccess
                app.state.local_access = LocalAccess(os.environ["WOL_LOCAL_ORIGIN"], integration.settings.key,
                                                     lan_origin=os.environ.get("WOL_LAN_ORIGIN") or None,
                                                     ca_path=os.environ.get("WOL_LAN_CA") or None)
                from backend.integration.native import configure_origin
                configure_origin(app.state.local_access, os.environ.get("WOL_NATIVE_ORIGIN"))
                if app.state.local_access.lan_origin:
                    # Opt-in phone access (start-worldoutloud.ps1 -Lan). The code is shown here and in the
                    # laptop app's Settings; it is single-use and never written to logs or files.
                    code, _ = app.state.local_access.pairing_code()
                    print(f"\nPhone on the same Wi-Fi: {app.state.local_access.lan_origin}/dashboard/\n"
                          f"Phone pairing code: {code} (single use, valid 15 minutes; Settings > Use your phone "
                          f"on the laptop shows a new one)\n", flush=True)

            async def cleanup():
                while True:
                    await asyncio.sleep(5)
                    try:
                        await integration.call("sweep")
                    except HTTPException:
                        pass  # Busy/failed worker: expiry still enforced on every access.
            cleanup_task = asyncio.create_task(cleanup())
        yield
    finally:
        if cleanup_task:
            cleanup_task.cancel()
            try:
                await cleanup_task
            except asyncio.CancelledError:
                pass
        try:
            if app.state.integration:
                await app.state.integration.close()
        finally:
            await client.close()


app = FastAPI(title="WorldOutLoud AI Backend", version="0.3.0", lifespan=lifespan)
from backend.integration.routes import router as session_router
app.include_router(session_router)
from backend.integration.local import router as local_router
app.include_router(local_router)
from backend.integration.native import router as native_router
app.include_router(native_router)
DASHBOARD_DIRECTORY = Path(__file__).resolve().parents[1] / "web" / "dashboard" / "dist"
if DASHBOARD_DIRECTORY.is_dir():
    app.mount("/dashboard", StaticFiles(directory=DASHBOARD_DIRECTORY, html=True), name="dashboard")


@app.middleware("http")
async def integration_security(request: Request, call_next):
    from fastapi.responses import JSONResponse
    integration = getattr(request.app.state, "integration", None)
    scoped = (request.url.path == "/sessions" or request.url.path.startswith("/sessions/")
              or request.url.path.startswith("/local/") or request.url.path.startswith("/native/"))
    legacy = request.url.path in {"/ask", "/transcribe", "/assistant/ask"}
    if integration and (scoped or legacy):
        # Trust no forwarded scheme unless Uvicorn was explicitly configured for
        # a trusted proxy. The documented direct-TLS command disables proxy headers.
        if request.url.scheme != "https":
            return JSONResponse({"detail": "HTTPS is required."}, status_code=400)
        try:
            length = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
        if length < 0 or length > 21 * 1024 * 1024:
            return JSONResponse({"detail": "Multipart request exceeds 21 MiB."}, status_code=413)
        if legacy:
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            try:
                await integration.call("authorize", request.headers.get("x-wol-session", ""), token)
            except HTTPException as exc:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)
        if request.method in {"POST", "PUT", "PATCH"}:
            chunks, total = [], 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > 21 * 1024 * 1024:
                    return JSONResponse({"detail": "Multipart request exceeds 21 MiB."}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
    response = await call_next(request)
    if scoped or (integration and legacy):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
    return response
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
    request: Request,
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
    integration = getattr(request.app.state, "integration", None)
    if integration:
        # Session mode: the VLM only sees face-redacted pixels (fails closed with 503).
        image_bytes = await integration.control("protect_image", image_bytes)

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
    request: Request,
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

    content_type = image.content_type or ""
    integration = getattr(request.app.state, "integration", None)
    if integration and content_type in SUPPORTED_CONTENT_TYPES and 0 < len(image_bytes) <= MAX_IMAGE_BYTES:
        # Session mode: the VLM only sees face-redacted pixels (fails closed with 503).
        image_bytes, content_type = await integration.control("protect_image", image_bytes), "image/jpeg"
    try:
        return await workflow.ask(audio_bytes, VisualFrame(image_bytes, content_type))
    except (TranscriptionError, AssistantError, WorkflowError) as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
