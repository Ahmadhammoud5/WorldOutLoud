"""Loopback launcher capability -> ephemeral HttpOnly cookie -> scoped session.

Never enabled by the network/iPhone command. No operator credential is returned.
"""
import hashlib
import hmac
import ipaddress
import secrets
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from backend.integration.routes import Consent, service

router = APIRouter(prefix="/local", tags=["Windows loopback application"])
COOKIE = "wol_local"


def launch_code(key, origin, stamp=None):
    stamp = int(time.time()) if stamp is None else stamp
    signature = hmac.new(key.encode(), f"local-launch:{origin}:{stamp}".encode(), hashlib.sha256).hexdigest()
    return f"{stamp}.{signature}"


class LocalAccess:
    def __init__(self, origin, key, clock=time.time):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or parsed.hostname != "localhost" or not parsed.port
                or parsed.path or parsed.query or parsed.fragment or parsed.username):
            raise ValueError("WOL_LOCAL_ORIGIN must be an exact https://localhost:PORT origin")
        self.origin, self.key, self.clock = origin, key, clock
        self.cookies = {}  # Bounded, process-local; restart invalidates every grant.

    def guard(self, request):
        try:
            loopback = ipaddress.ip_address(request.client.host).is_loopback
        except (ValueError, AttributeError):
            loopback = False
        if (not loopback or str(request.base_url).rstrip("/") != self.origin
                or request.headers.get("x-wol-local") != "1"
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"):
            raise HTTPException(403, "Local launch access requires the configured loopback HTTPS origin.")
        # All mutations require an explicit Origin (including non-browser clients).
        if request.method != "GET" and request.headers.get("origin") != self.origin:
            raise HTTPException(403, "Same-origin local request required.")
        for cookie, grant in list(self.cookies.items()):
            if grant["expires"] <= self.clock():
                del self.cookies[cookie]

    def grant(self, request, csrf=False):
        self.guard(request)
        grant = self.cookies.get(request.cookies.get(COOKIE, ""))
        if not grant:
            raise HTTPException(401, "Open WorldOutLoud using start-worldoutloud.ps1 to authorize this browser.")
        if csrf and not secrets.compare_digest(request.headers.get("x-wol-csrf", ""), grant["csrf"]):
            raise HTTPException(403, "Local request verification failed. Reload the application.")
        return grant


def access(request):
    value = getattr(request.app.state, "local_access", None)
    if value is None:
        raise HTTPException(404, "Local launch is disabled. Use authenticated session pairing on network deployments.")
    return value


@router.post("/bootstrap")
async def bootstrap(request: Request):
    local = access(request)
    local.guard(request)
    code = request.headers.get("authorization", "").removeprefix("Bearer ")
    try:
        stamp = int(code.split(".")[0])
        valid = 0 <= local.clock() - stamp <= 60 and hmac.compare_digest(code, launch_code(local.key, local.origin, stamp))
    except (ValueError, TypeError):
        valid = False
    if not valid:
        raise HTTPException(401, "Local launch link expired. Run start-worldoutloud.ps1 again.")
    if request.headers.get("x-wol-check") == "1":
        return {"ready": True}  # Launcher probe must not consume a browser grant.
    old = request.cookies.get(COOKIE, "")
    if old in local.cookies:
        grant = local.cookies[old]
        return {"csrf": grant["csrf"]}
    if len(local.cookies) >= 4:
        raise HTTPException(429, "Four local browser grants already exist. Use the existing browser or restart the application.")
    cookie, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    local.cookies[cookie] = {"csrf": csrf, "expires": local.clock()+8*3600, "session": None}
    response = JSONResponse({"csrf": csrf})
    response.set_cookie(COOKIE, cookie, secure=True, httponly=True, samesite="strict", path="/local")
    return response


@router.get("/bootstrap")
async def existing_bootstrap(request: Request):
    return {"csrf": access(request).grant(request)["csrf"]}


@router.post("/session", status_code=201)
async def local_session(request: Request, body: Consent):
    grant = access(request).grant(request, csrf=True)
    integration = service(request)
    existing = grant["session"]
    if existing:
        try:
            await integration.control("authorize", existing["id"], existing["token"])
            return existing  # Lost response/repeated Start cannot leak sessions.
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
        await integration.control("delete", existing["id"])
        grant["session"] = None
    result = await integration.control("create", body.language)
    grant["session"] = result
    from backend.integration.routes import warm_question_models
    warm_question_models(request, body.language)  # Whisper + Qwen ready before the first question
    return result


@router.delete("/session", status_code=204)
async def stop_local(request: Request):
    grant = access(request).grant(request, csrf=True)
    if grant["session"]:
        await service(request).control("delete", grant["session"]["id"])
        grant["session"] = None
    return Response(status_code=204)
