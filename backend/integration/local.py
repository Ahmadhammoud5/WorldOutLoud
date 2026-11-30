"""Loopback launcher capability -> ephemeral HttpOnly cookie -> scoped session.

Never enabled by the network/iPhone command. No operator credential is returned.

Optional LAN mode (``start-worldoutloud.ps1 -Lan``): a phone on the same private network opens
``https://<laptop private IPv4>:PORT/dashboard/`` and pairs with a short single-use code shown on
the laptop. Pairing yields the same HttpOnly cookie grant, CSRF token and per-grant session as the
loopback launcher; it never exposes the operator key, and the loopback origin keeps its own rules.
"""
import hashlib
import hmac
import ipaddress
from pathlib import Path
import secrets
import ssl
import time
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from backend.integration.routes import Consent, service

router = APIRouter(prefix="/local", tags=["Windows loopback application"])
COOKIE = "wol_local"
PAIRING_SECONDS = 15 * 60
PAIRING_FAILURES = 5        # wrong codes before the code is replaced and pairing pauses
PAIRING_LOCK_SECONDS = 30
LAN_V4 = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
LAN_V6 = [ipaddress.ip_network(n) for n in ("fc00::/7", "fe80::/10")]


def launch_code(key, origin, stamp=None):
    stamp = int(time.time()) if stamp is None else stamp
    signature = hmac.new(key.encode(), f"local-launch:{origin}:{stamp}".encode(), hashlib.sha256).hexdigest()
    return f"{stamp}.{signature}"


def lan_origin_valid(origin, port):
    """Exact ``https://<private IPv4>:PORT`` with the loopback origin's port; nothing else."""
    parsed = urlsplit(origin)
    try:
        address = ipaddress.ip_address(parsed.hostname or "")
    except ValueError:
        return False
    return (parsed.scheme == "https" and parsed.port == port and not parsed.path and not parsed.query
            and not parsed.fragment and not parsed.username and address.version == 4
            and any(address in net for net in LAN_V4) and origin == f"https://{address}:{port}")


class LocalAccess:
    def __init__(self, origin, key, clock=time.time, lan_origin=None, ca_path=None, announce=None):
        parsed = urlsplit(origin)
        if (parsed.scheme != "https" or parsed.hostname != "localhost" or not parsed.port
                or parsed.path or parsed.query or parsed.fragment or parsed.username):
            raise ValueError("WOL_LOCAL_ORIGIN must be an exact https://localhost:PORT origin")
        if lan_origin is not None and not lan_origin_valid(lan_origin, parsed.port):
            raise ValueError("WOL_LAN_ORIGIN must be an exact https://<private IPv4>:PORT origin on the same port")
        self.origin, self.key, self.clock = origin, key, clock
        self.lan_origin = lan_origin
        self.ca_path = Path(ca_path) if (lan_origin and ca_path) else None
        self.announce = announce or (lambda message: print(message, flush=True))
        self.cookies = {}  # Bounded, process-local; restart invalidates every grant.
        self.pairing = {"code": None, "expires": 0.0, "failures": 0, "locked_until": 0.0}

    def matched(self, request):
        """(origin, lan) for the origin this request was addressed to, or None."""
        base = str(request.base_url).rstrip("/")
        if base == self.origin:
            return self.origin, False
        if self.lan_origin and base == self.lan_origin:
            return self.lan_origin, True
        return None

    @staticmethod
    def lan_client(address):
        """Home/office private networks only (RFC 1918, IPv6 unique/link-local) or this machine."""
        if address is None:
            return False
        if address.version == 6 and address.ipv4_mapped:
            address = address.ipv4_mapped
        nets = LAN_V4 if address.version == 4 else LAN_V6
        return address.is_loopback or any(address in net for net in nets)

    @staticmethod
    def client_address(request):
        try:
            return ipaddress.ip_address(request.client.host)
        except (ValueError, AttributeError, TypeError):
            return None

    def guard(self, request):
        """Rejects anything but a same-origin local request; returns True for the LAN origin."""
        matched, address = self.matched(request), self.client_address(request)
        allowed = matched is not None and address is not None and (
            address.is_loopback if not matched[1] else self.lan_client(address))
        if (not allowed or request.headers.get("x-wol-local") != "1"
                or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"):
            raise HTTPException(403, "Local launch access requires the configured loopback HTTPS origin.")
        # All mutations require an explicit Origin (including non-browser clients).
        if request.method != "GET" and request.headers.get("origin") != matched[0]:
            raise HTTPException(403, "Same-origin local request required.")
        for cookie, grant in list(self.cookies.items()):
            if grant["expires"] <= self.clock():
                del self.cookies[cookie]
        return matched[1]

    def grant(self, request, csrf=False):
        self.guard(request)
        grant = self.cookies.get(request.cookies.get(COOKIE, ""))
        if not grant:
            raise HTTPException(401, "Open WorldOutLoud using start-worldoutloud.ps1 to authorize this browser.")
        if csrf and not secrets.compare_digest(request.headers.get("x-wol-csrf", ""), grant["csrf"]):
            raise HTTPException(403, "Local request verification failed. Reload the application.")
        return grant

    # ---- LAN pairing (single-use six-digit code, shown on the laptop only) ----
    def pairing_code(self, renew=False):
        state, now = self.pairing, self.clock()
        if renew or not state["code"] or state["expires"] <= now:
            state.update(code=f"{secrets.randbelow(10**6):06d}", expires=now + PAIRING_SECONDS, failures=0)
        return state["code"], state["expires"]

    def redeem(self, code):
        state, now = self.pairing, self.clock()
        if now < state["locked_until"]:
            raise HTTPException(429, "Too many wrong pairing codes. Wait 30 seconds, then use the new code shown on the laptop.")
        current = state["code"]
        if current and state["expires"] > now and secrets.compare_digest(code.encode(), current.encode()):
            state.update(code=None, expires=0.0, failures=0)  # single use: a second phone needs a new code
            self.announce("A phone was paired. For another phone, open Settings > Use your phone on the laptop for a new code.")
            return
        state["failures"] += 1
        if state["failures"] >= PAIRING_FAILURES:
            state.update(locked_until=now + PAIRING_LOCK_SECONDS)
            new, _ = self.pairing_code(renew=True)
            self.announce(f"Too many wrong phone pairing codes; pairing paused 30 s. New pairing code: {new}")
        raise HTTPException(401, "Pairing code is wrong or expired. Use the code shown on the laptop.")


def access(request):
    value = getattr(request.app.state, "local_access", None)
    if value is None:
        raise HTTPException(404, "Local launch is disabled. Use authenticated session pairing on network deployments.")
    return value


def issue_grant(local):
    if len(local.cookies) >= 4:
        raise HTTPException(429, "Four local browser grants already exist. Use the existing browser or restart the application.")
    cookie, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    local.cookies[cookie] = {"csrf": csrf, "expires": local.clock()+8*3600, "session": None}
    response = JSONResponse({"csrf": csrf})
    response.set_cookie(COOKIE, cookie, secure=True, httponly=True, samesite="strict", path="/local")
    return response


@router.post("/bootstrap")
async def bootstrap(request: Request):
    local = access(request)
    lan = local.guard(request)
    old = request.cookies.get(COOKIE, "")
    if lan:
        # A phone that is already paired keeps its grant; otherwise the single-use code is required.
        if old in local.cookies and request.headers.get("x-wol-pair") is None:
            return {"csrf": local.cookies[old]["csrf"]}
        code = request.headers.get("x-wol-pair", "")
        if len(code) != 6 or not code.isdigit():
            raise HTTPException(401, "Enter the six-digit pairing code shown on the laptop.")
        if len(local.cookies) >= 4 and old not in local.cookies:
            raise HTTPException(429, "Four local browser grants already exist. Restart the application to pair another phone.")
        local.redeem(code)
        if old in local.cookies:
            return {"csrf": local.cookies[old]["csrf"]}
        return issue_grant(local)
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
    if old in local.cookies:
        grant = local.cookies[old]
        return {"csrf": grant["csrf"]}
    return issue_grant(local)


@router.get("/bootstrap")
async def existing_bootstrap(request: Request):
    local = access(request)
    lan = local.guard(request)
    return {"csrf": local.grant(request)["csrf"], "network": "lan" if lan else "loopback"}


@router.get("/pairing")
async def pairing(request: Request):
    """Laptop only (loopback grant): the phone address and a valid pairing code."""
    local = access(request)
    if local.guard(request):
        raise HTTPException(403, "Pairing codes are shown on the laptop only.")
    local.grant(request)
    if not local.lan_origin:
        raise HTTPException(404, "Phone access is off. Start with start-worldoutloud.ps1 -Lan to use a phone.")
    code, expires = local.pairing_code()
    return {"url": f"{local.lan_origin}/dashboard/", "code": code,
            "expires_in": max(0, int(expires - local.clock())),
            "certificate_url": f"{local.lan_origin}/local/ca.crt" if local.ca_path else None}


@router.get("/ca.crt", include_in_schema=False)
async def development_ca(request: Request):
    """The local development CA's PUBLIC certificate (DER), so a phone can be told to trust this laptop.

    LAN mode only, private-network clients only. The file must hold exactly one certificate and no
    private key; anything else is refused. The CA private key never leaves the laptop."""
    local = access(request)
    address = local.client_address(request)
    if (not local.lan_origin or local.ca_path is None or local.matched(request) is None
            or not local.lan_client(address)):
        raise HTTPException(404, "Not available.")
    try:
        text = local.ca_path.read_text(encoding="ascii")
    except (OSError, UnicodeDecodeError):
        raise HTTPException(404, "Not available.") from None
    if "PRIVATE KEY" in text or text.count("-----BEGIN CERTIFICATE-----") != 1:
        raise HTTPException(404, "Not available.")
    try:
        der = ssl.PEM_cert_to_DER_cert(text.strip())
    except ValueError:
        raise HTTPException(404, "Not available.") from None
    return Response(der, media_type="application/x-x509-ca-cert",
                    headers={"Content-Disposition": 'attachment; filename="WorldOutLoud-local-CA.crt"'})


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
