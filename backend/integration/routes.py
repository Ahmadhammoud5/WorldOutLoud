"""Version 1 HTTPS multipart ingestion and session-scoped dashboard APIs."""

from typing import Annotated, Literal
import secrets

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from backend.assistant.frames import VisualFrame
from backend.assistant.orchestrator import AssistantWorkflow
from backend.integration.service import iso
from backend.images import MAX_IMAGE_BYTES
from backend.speech.transcriber import MAX_AUDIO_BYTES

router = APIRouter(prefix="/sessions", tags=["consented integration demo"])


def service(request: Request):
    value = getattr(request.app.state, "integration", None)
    if value is None:
        raise HTTPException(503, "Session integration is disabled.")
    return value


def bearer(authorization: Annotated[str | None, Header()] = None):
    if not authorization or not authorization.startswith("Bearer ") or len(authorization) > 512:
        raise HTTPException(401, "Bearer authorization is required.")
    return authorization[7:]


async def authorized(request: Request, sid: str, token=Depends(bearer)):
    await service(request).call("authorize", sid, token)
    return token


class Consent(BaseModel):
    consent: Literal[True]
    language: Literal["en", "fr", "ar"] = "en"


@router.post("", status_code=201)
async def create(request: Request, body: Consent, token=Depends(bearer)):
    integration = service(request)
    if not secrets.compare_digest(token.encode(), integration.settings.key.encode()):
        raise HTTPException(401, "Operator authorization is required.")
    return await integration.call("create", body.language)


@router.get("/{sid}")
async def status(request: Request, sid: str, token=Depends(authorized)):
    integration = service(request)
    row = await integration.call("authorize", sid, token)
    return {"id": sid, "expires_at": iso(row["expires_at"]), "last_sequence": row["last_sequence"],
            "language": row["language"], "detector": integration.settings.detector,
            "ocr_enabled": integration.settings.ocr, "model_readiness": "unknown",
            "protocol": "1.0", "max_image_bytes": MAX_IMAGE_BYTES, "max_pixels": 20_000_000,
            "sampling_time_basis": "client_sample_receipt", "current_max_age_seconds": 5}


@router.delete("/{sid}", status_code=204)
async def delete(request: Request, sid: str, token=Depends(authorized)):
    await service(request).call("delete", sid)
    return Response(status_code=204)


@router.post("/{sid}/frames")
async def ingest(request: Request, sid: str,
                 image: Annotated[UploadFile, File()],
                 sequence: Annotated[int, Form(ge=0, le=2**53-1)],
                 sampled_at: Annotated[float, Form(allow_inf_nan=False)],
                 token=Depends(authorized)):
    try:
        if image.content_type != "image/jpeg":
            raise HTTPException(415, "Streaming requires upright JPEG pixels.")
        data = await image.read(MAX_IMAGE_BYTES + 1)
    finally:
        await image.close()
    return await service(request).call("ingest", sid, token, data, sequence, sampled_at)


@router.get("/{sid}/frames")
async def frames(request: Request, sid: str, text: str = Query("", max_length=200),
                 objects: list[str] = Query(default=[], max_length=10),
                 start: float | None = Query(None, allow_inf_nan=False),
                 end: float | None = Query(None, allow_inf_nan=False),
                 limit: int = Query(100, ge=1, le=100), token=Depends(authorized)):
    if start is not None and end is not None and start > end:
        raise HTTPException(422, "start must be before end.")
    return await service(request).call("frames", sid, token, text, objects, start, end, limit)


@router.get("/{sid}/frames/{frame_id}/image")
async def image(request: Request, sid: str, frame_id: int, token=Depends(authorized)):
    data = await service(request).call("image", sid, token, frame_id)
    return Response(data, media_type="image/jpeg")


@router.get("/{sid}/live")
async def live(request: Request, sid: str, token=Depends(authorized)):
    item = await service(request).call("live", sid, token)
    return Response(item["image"], media_type="image/jpeg", headers={
        "X-WOL-Sequence": str(item["sequence"]), "X-WOL-Sampled-At": item["sampled_at"],
        "X-WOL-Received-At": item["received_at"], "X-WOL-Frame-Id": str(item["frame_id"] or "")})


@router.get("/{sid}/questions")
async def questions(request: Request, sid: str, token=Depends(authorized)):
    rows = await service(request).call("questions", sid, token)
    return [{**row, "received_at": iso(row["received_at"])} for row in rows]


class ScopedProvider:
    def __init__(self, integration, sid, token, mode, frame_id, supplied=None):
        self.integration, self.sid, self.token = integration, sid, token
        self.mode, self.frame_id, self.supplied = mode, frame_id, supplied
        self.sampled_at = None

    async def retrieve(self, request):
        if self.supplied:
            await self.integration.call("authorize", self.sid, self.token)
            return self.supplied
        try:
            frame, self.frame_id, self.sampled_at = await self.integration.call(
                "select", self.sid, self.token, self.mode, self.frame_id)
        except HTTPException as exc:
            if exc.status_code == 404:
                return None
            raise
        return frame


class EvidenceVision:
    def __init__(self, vision, provider):
        self.vision, self.provider, self.model = vision, provider, vision.model

    async def answer(self, image, question):
        context = ("The evidence is a supplied snapshot with unverified capture time."
                   if self.provider.supplied else
                   f"Evidence mode: {self.provider.mode}; client sample receipt: {self.provider.sampled_at}.")
        return await self.vision.answer(image, context +
            " Describe only this image. Historical/snapshot evidence cannot establish current surroundings.\nQuestion: " + question)


@router.post("/{sid}/assistant/ask")
async def ask(request: Request, sid: str, audio: Annotated[UploadFile, File()],
              image: Annotated[UploadFile | None, File()] = None,
              mode: Annotated[Literal["current", "historical"], Form()] = "current",
              frame_id: Annotated[int | None, Form(ge=1)] = None, token=Depends(authorized)):
    from backend.main import get_assistant, get_transcriber
    from backend.ai.ollama_client import AssistantError
    from backend.assistant.orchestrator import WorkflowError
    from backend.speech.transcriber import TranscriptionError
    integration = service(request)
    try:
        audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
        supplied = VisualFrame(await image.read(MAX_IMAGE_BYTES + 1), image.content_type or "") if image else None
    finally:
        await audio.close()
        if image:
            await image.close()
    if supplied and (mode != "current" or frame_id is not None):
        raise HTTPException(422, "A supplied snapshot cannot be combined with historical selection.")
    provider = ScopedProvider(integration, sid, token, mode, frame_id, supplied)
    # A real starting frame, never a fabricated placeholder. Selection is repeated
    # after STT by the provider, so recording/transcription cannot age current evidence.
    initial = supplied
    if initial is None:
        initial, _, _ = await integration.call("select", sid, token, mode, frame_id)
    workflow = AssistantWorkflow(get_transcriber(request), EvidenceVision(get_assistant(request), provider),
                                 provider, retrieval_timeout_seconds=request.app.state.settings.frame_retrieval_timeout_seconds)
    try:
        result = (await workflow.ask(audio_bytes, initial)).model_dump()
    except (AssistantError, WorkflowError, TranscriptionError) as exc:
        raise HTTPException(exc.status_code, str(exc)) from None
    evidence_mode = "snapshot" if supplied else mode
    response = {**result, "evidence_mode": evidence_mode, "frame_id": provider.frame_id,
                "sampled_at": provider.sampled_at}
    await integration.call("save_question", sid, token, response, evidence_mode, provider.frame_id)
    return response
