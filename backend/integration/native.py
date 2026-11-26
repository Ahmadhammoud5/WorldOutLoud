"""Native LAN capability adapter; browser cookie/Origin/CSRF rules remain unchanged.

Uses the existing code, global lockout and four-grant budget. No cookies or operator
key leave this adapter. Grants are memory-only, eight hours, invalid after restart.
"""
import secrets
import asyncio
import re
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from backend.integration.local import access
from backend.integration.routes import Consent, service, warm_question_models

router = APIRouter(prefix="/native", tags=["native LAN pairing"])

class PairCode(BaseModel):
    code: str = Field(pattern=r"^[0-9]{6}$")

def configure_origin(local, origin):
    """Optional explicit mDNS alias for native clients only; browser origins stay exact."""
    if not origin:
        local.native_origin = None
        return
    parts = urlsplit(origin)
    host = parts.hostname or ""
    if (parts.scheme != "https" or parts.port != urlsplit(local.origin).port
            or not host.endswith(".local") or len(host) > 253
            or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split("."))
            or origin != f"https://{host}:{parts.port}" or not local.lan_origin):
        raise ValueError("Native hostname must be an explicit HTTPS .local origin on the LAN port")
    local.native_origin = origin

def guard(request):
    local = access(request)
    matched = local.matched(request)
    if str(request.base_url).rstrip("/") == getattr(local, "native_origin", None):
        matched = (local.native_origin, True)
    if (not matched or not matched[1] or request.url.scheme != "https"
            or not local.lan_client(local.client_address(request))
            or "origin" in request.headers
            or any(k.startswith("sec-fetch-") for k in request.headers)):
        raise HTTPException(403, "Native pairing requires the configured private LAN HTTPS address.")
    # Browsers cannot send this custom header cross-origin without a CORS preflight.
    # No CORS permission is granted. Cookie authentication is never consulted.
    if request.headers.get("x-wol-native") != "1":
        raise HTTPException(403, "Native client verification is required.")
    for token, grant in list(local.cookies.items()):
        if grant["expires"] <= local.clock():
            del local.cookies[token]
    return local

def grant(request):
    local = guard(request)
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.startswith("Bearer ") and len(auth) <= 512 else ""
    value = local.cookies.get(token)
    if not value or value.get("kind") != "native":
        raise HTTPException(401, "Device pairing expired. Pair again using a new code.")
    return local, token, value

@router.post("/pair")
async def pair(request: Request, body: PairCode):
    local = guard(request)
    if len(local.cookies) >= 4:
        raise HTTPException(429, "Four device grants already exist. Disconnect a native device or restart the backend.")
    local.redeem(body.code)
    token = secrets.token_urlsafe(32)
    local.cookies[token] = {"kind": "native", "csrf": secrets.token_urlsafe(32),
                           "expires": local.clock()+8*3600, "session": None, "lock": asyncio.Lock()}
    return {"token": token, "expires_in": 8*3600, "protocol": "1.0"}

@router.post("/session", status_code=201)
async def session(request: Request, body: Consent):
    local, token, value = grant(request)
    async with value["lock"]:
        if local.cookies.get(token) is not value:
            raise HTTPException(401, "Device pairing expired.")
        integration = service(request)
        if value["session"]:
            old = value["session"]
            try:
                await integration.control("authorize", old["id"], old["token"])
                return old
            except HTTPException as exc:
                if exc.status_code != 401: raise
            await integration.control("delete", old["id"])
            value["session"] = None
        result = await integration.control("create", body.language)
        value["session"] = result
        warm_question_models(request, body.language)
        return result

@router.delete("/session", status_code=204)
async def stop(request: Request):
    local, token, value = grant(request)
    async with value["lock"]:
        if local.cookies.get(token) is not value:
            raise HTTPException(401, "Device pairing expired.")
        if value["session"]:
            await service(request).control("delete", value["session"]["id"])
            value["session"] = None
        return Response(status_code=204)

@router.delete("/grant", status_code=204)
async def disconnect(request: Request):
    local, token, value = grant(request)
    async with value["lock"]:
        if local.cookies.get(token) is not value:
            raise HTTPException(401, "Device pairing expired.")
        if value["session"]:
            await service(request).control("delete", value["session"]["id"])
        del local.cookies[token]
        return Response(status_code=204)
