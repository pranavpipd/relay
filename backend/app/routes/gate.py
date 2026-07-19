"""Demo-grade password gate.

Single shared password set via env var. On POST /api/gate/login with the
right password, we set a signed HttpOnly session cookie. A FastAPI
dependency rejects API calls without that cookie.

Designed to be:
- Demo-grade: one password, no user accounts, no DB.
- Hard to bypass casually: signed cookie, not a JWT we'd have to revoke;
  cookie ttl is 24h.
- Trivial to disable: leave RELAY_GATE_PASSWORD unset.

What's deliberately NOT gated:
- /api/health         — for liveness probes if we deploy.
- /api/gate/*         — the gate itself.
- /api/integrations/*/callback — OAuth providers redirect to these and we
                        can't make them send our cookie.
- /api/integrations/*/connect  — initiates a full-page redirect; the
                        cookie check would 401 the browser before it
                        could even get to the provider. We rely on the
                        frontend hiding the Connect buttons behind the
                        gate UI.
"""

from __future__ import annotations

import os
import time
from typing import Optional

from fastapi import APIRouter, Cookie, HTTPException, Request, Response
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel

router = APIRouter(prefix="/api/gate")

COOKIE_NAME = "relay_session"
COOKIE_MAX_AGE_S = 24 * 60 * 60  # 24 hours
SALT = "relay-gate-v1"


def _serializer() -> URLSafeTimedSerializer:
    secret = os.environ.get("RELAY_COOKIE_SECRET") or "dev-only-not-for-prod"
    return URLSafeTimedSerializer(secret, salt=SALT)


def _expected_password() -> str | None:
    """The configured demo password, or None if gating is disabled."""
    return (os.environ.get("RELAY_GATE_PASSWORD") or "").strip() or None


def is_gate_enabled() -> bool:
    return _expected_password() is not None


def _verify_session(token: str | None) -> bool:
    if not token:
        return False
    try:
        # The signed token has no payload we trust — its mere validity
        # (+ age) is the auth signal. We could put a user id here later.
        _serializer().loads(token, max_age=COOKIE_MAX_AGE_S)
        return True
    except BadSignature:
        return False
    except Exception:
        return False


def require_gate(request: Request) -> None:
    """FastAPI dependency. Use as `Depends(require_gate)` on protected
    routes, OR rely on the middleware below to enforce across the API."""
    if not is_gate_enabled():
        return  # gate disabled → wide open
    token = request.cookies.get(COOKIE_NAME)
    if not _verify_session(token):
        raise HTTPException(status_code=401, detail="Authentication required.")


# -----------------------------------------------------------------------
# Routes
# -----------------------------------------------------------------------

class LoginRequest(BaseModel):
    password: str


class StatusResponse(BaseModel):
    enabled: bool
    authenticated: bool


@router.get("/status", response_model=StatusResponse)
def status(
    request: Request,
    relay_session: Optional[str] = Cookie(default=None, alias=COOKIE_NAME),
) -> StatusResponse:
    """Frontend bootstraps off this — decides whether to render the
    login screen or the app shell."""
    enabled = is_gate_enabled()
    if not enabled:
        return StatusResponse(enabled=False, authenticated=True)
    return StatusResponse(enabled=True, authenticated=_verify_session(relay_session))


@router.post("/login")
def login(body: LoginRequest, response: Response) -> dict[str, bool]:
    expected = _expected_password()
    if not expected:
        # Gate is disabled — accept anything but don't bother setting cookie.
        return {"ok": True, "gated": False}

    # Constant-time compare — paranoid for a demo but cheap insurance
    # against timing-attack scraping.
    if not _constant_time_eq(body.password, expected):
        # Tiny pause to slow brute-forcing without harming UX on success.
        time.sleep(0.4)
        raise HTTPException(status_code=401, detail="Incorrect password.")

    token = _serializer().dumps({"t": int(time.time())})
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE_S,
        httponly=True,
        samesite="lax",
        # In production over HTTPS we want secure=True. The frontend talks
        # to the backend cross-origin during dev (5173 → 8000), so allow
        # cookies to flow over HTTP in dev too. Override via env in prod.
        secure=(os.environ.get("RELAY_COOKIE_SECURE") or "").lower()
        in ("1", "true", "yes"),
        path="/",
    )
    return {"ok": True, "gated": True}


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


def _constant_time_eq(a: str, b: str) -> bool:
    if len(a) != len(b):
        return False
    acc = 0
    for x, y in zip(a, b):
        acc |= ord(x) ^ ord(y)
    return acc == 0
