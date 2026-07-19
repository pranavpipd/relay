"""Read.ai OAuth 2.1 client (Hydra-backed at authn.read.ai).

Implements:
- Authorization Code + PKCE (S256) flow
- client_secret_basic on the token endpoint
- Repeated `audience` query params for both /authorize and /token
- Atomic single-use refresh-token rotation
- userinfo lookup for the "Connected as <email>" display
- Token revocation on disconnect
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from . import store


def _form_post_kwargs(data: list[tuple[str, str]]) -> dict[str, Any]:
    """Build kwargs for httpx.AsyncClient.post() that send url-encoded form data.

    Workaround for httpx 0.27.2: passing data= as a list-of-tuples falls into a
    sync codepath inside AsyncClient and raises "Attempted to send an sync
    request with an AsyncClient instance." Encoding ourselves and passing
    content= avoids the bug while preserving repeated keys (which we need for
    multiple `audience` values).
    """
    body = urlencode(data, doseq=True)
    return {
        "content": body,
        "headers": {"Content-Type": "application/x-www-form-urlencoded"},
    }

INTEGRATION = "readai"

# Refresh access tokens this many seconds before they expire.
REFRESH_LEEWAY_SECONDS = 60


@dataclass(frozen=True)
class ReadaiConfig:
    client_id: str
    client_secret: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    revoke_url: str
    redirect_uri: str
    scope: str
    audiences: list[str]
    api_base: str
    post_login_redirect: str

    @classmethod
    def from_env(cls) -> "ReadaiConfig":
        def need(key: str) -> str:
            v = os.environ.get(key, "").strip()
            if not v:
                raise RuntimeError(f"Missing required env var: {key}")
            return v

        return cls(
            client_id=need("READAI_CLIENT_ID"),
            client_secret=need("READAI_CLIENT_SECRET"),
            authorize_url=need("READAI_AUTHORIZE_URL"),
            token_url=need("READAI_TOKEN_URL"),
            userinfo_url=need("READAI_USERINFO_URL"),
            revoke_url=need("READAI_REVOKE_URL"),
            redirect_uri=need("READAI_REDIRECT_URI"),
            scope=need("READAI_SCOPE"),
            audiences=[a for a in need("READAI_AUDIENCES").split() if a],
            api_base=need("READAI_API_BASE"),
            post_login_redirect=need("READAI_POST_LOGIN_REDIRECT"),
        )


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_pkce_pair() -> tuple[str, str]:
    """Return (verifier, challenge) for PKCE S256."""
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def make_state() -> str:
    return _b64url(secrets.token_bytes(24))


def build_authorize_url(cfg: ReadaiConfig, state: str, code_challenge: str) -> str:
    params: list[tuple[str, str]] = [
        ("client_id", cfg.client_id),
        ("response_type", "code"),
        ("redirect_uri", cfg.redirect_uri),
        ("scope", cfg.scope),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
    ]
    # Hydra accepts repeated `audience` params.
    for aud in cfg.audiences:
        params.append(("audience", aud))
    return f"{cfg.authorize_url}?{urlencode(params, doseq=True)}"


def _basic_auth_header(cfg: ReadaiConfig) -> str:
    """Build the client_secret_basic Authorization header manually.

    httpx 0.27 has a quirk where passing auth=(user, pass) to AsyncClient can
    fall into a sync codepath under certain server responses. Building the
    header ourselves sidesteps the auth flow entirely.
    """
    raw = f"{cfg.client_id}:{cfg.client_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


async def exchange_code(
    cfg: ReadaiConfig, code: str, code_verifier: str
) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("grant_type", "authorization_code"),
        ("code", code),
        ("redirect_uri", cfg.redirect_uri),
        ("code_verifier", code_verifier),
    ]
    for aud in cfg.audiences:
        data.append(("audience", aud))
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(cfg.token_url, **kwargs)
    if r.status_code != 200:
        raise RuntimeError(f"token exchange failed: {r.status_code} {r.text}")
    return r.json()


async def refresh_tokens(cfg: ReadaiConfig, refresh_token: str) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("grant_type", "refresh_token"),
        ("refresh_token", refresh_token),
        ("scope", cfg.scope),
    ]
    for aud in cfg.audiences:
        data.append(("audience", aud))
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(cfg.token_url, **kwargs)
    if r.status_code != 200:
        raise RuntimeError(f"token refresh failed: {r.status_code} {r.text}")
    return r.json()


async def revoke(cfg: ReadaiConfig, token: str, token_type_hint: str) -> None:
    data: list[tuple[str, str]] = [
        ("token", token),
        ("token_type_hint", token_type_hint),
    ]
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.post(cfg.revoke_url, **kwargs)


async def mcp_call(
    cfg: ReadaiConfig,
    access_token: str,
    method: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Make a JSON-RPC call against Read.ai's MCP server.

    Read.ai serves MCP at <api_base>/mcp. Responses come back as SSE-formatted
    text (a single `data: {...json...}` line); we parse out the JSON payload.
    The server is stateless — no `initialize` handshake needed before tool calls.
    """
    import re
    import uuid

    body = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method}
    if params is not None:
        body["params"] = params

    url = f"{cfg.api_base.rstrip('/')}/mcp"
    async with httpx.AsyncClient(timeout=30.0) as client:
        r = await client.post(
            url,
            json=body,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"MCP {method} failed: {r.status_code} {r.text[:400]}")

    text = r.text
    # Read.ai returns: `event: message\ndata: {...}\n\n`
    m = re.search(r"^data: (.+)$", text, re.MULTILINE)
    payload = json.loads(m.group(1)) if m else json.loads(text)
    if "error" in payload:
        raise RuntimeError(f"MCP {method} error: {payload['error']}")
    return payload.get("result", {})


async def mcp_list_meetings(
    cfg: ReadaiConfig, access_token: str, limit: int = 10
) -> list[dict[str, Any]]:
    """Call the list_meetings tool. Returns a flat list of meeting dicts."""
    res = await mcp_call(
        cfg,
        access_token,
        "tools/call",
        {"name": "list_meetings", "arguments": {"limit": min(max(limit, 1), 10)}},
    )
    # MCP tool results come back as `content: [{type:'text', text:'<json string>'}]`.
    content = res.get("content") or []
    payload: dict[str, Any] = {}
    for item in content:
        if item.get("type") == "text":
            try:
                payload = json.loads(item.get("text") or "{}")
                break
            except json.JSONDecodeError:
                continue
    data = payload.get("data")
    return data if isinstance(data, list) else []


async def mcp_get_meeting_by_id(
    cfg: ReadaiConfig, access_token: str, meeting_id: str
) -> dict[str, Any]:
    """Fetch one meeting with its transcript expanded.

    The `transcript` field on the bare meeting object is None until you ask for
    it via `expand`. We always request transcript + summary so callers can
    surface either. Note: `expand` must be a JSON list — passing a string makes
    the server emit a malformed response that fails to parse.
    """
    res = await mcp_call(
        cfg,
        access_token,
        "tools/call",
        {
            "name": "get_meeting_by_id",
            "arguments": {
                "id": meeting_id,
                "expand": ["transcript", "summary"],
            },
        },
    )
    for item in res.get("content") or []:
        if item.get("type") == "text":
            try:
                return json.loads(item.get("text") or "{}")
            except json.JSONDecodeError:
                continue
    return {}


async def fetch_userinfo(cfg: ReadaiConfig, access_token: str) -> dict[str, Any]:
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            cfg.userinfo_url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"userinfo failed: {r.status_code} {r.text}")
    return r.json()


def _store_state(token_response: dict[str, Any], userinfo: dict[str, Any] | None) -> dict[str, Any]:
    """Shape a fresh token response into our persisted record."""
    now = int(time.time())
    expires_in = int(token_response.get("expires_in", 600))
    record: dict[str, Any] = {
        "access_token": token_response["access_token"],
        "access_token_expires_at": now + expires_in,
        "scope": token_response.get("scope"),
        "token_type": token_response.get("token_type", "Bearer"),
        "obtained_at": now,
    }
    # Refresh tokens rotate; only persist a new one if returned.
    if "refresh_token" in token_response:
        record["refresh_token"] = token_response["refresh_token"]
    if userinfo:
        record["user"] = {
            "email": userinfo.get("email") or userinfo.get("preferred_username"),
            "name": userinfo.get("name"),
            "sub": userinfo.get("sub"),
        }
    return record


def persist_initial(token_response: dict[str, Any], userinfo: dict[str, Any]) -> dict[str, Any]:
    record = _store_state(token_response, userinfo)
    store.set_(INTEGRATION, record)
    return record


def persist_refreshed(
    previous: dict[str, Any], token_response: dict[str, Any]
) -> dict[str, Any]:
    """Atomic rotation. If the response omits refresh_token, keep the previous one
    (servers that don't rotate); if present, replace. Write before clearing."""
    record = dict(previous)
    record.update(_store_state(token_response, userinfo=None))
    if "refresh_token" not in token_response and "refresh_token" in previous:
        record["refresh_token"] = previous["refresh_token"]
    if "user" in previous:
        record["user"] = previous["user"]
    store.set_(INTEGRATION, record)
    return record


def get_record() -> dict[str, Any]:
    return store.get(INTEGRATION)


def clear_record() -> None:
    store.delete(INTEGRATION)


async def get_valid_access_token(cfg: ReadaiConfig) -> str:
    """Return a valid access token, refreshing if it's about to expire.

    Raises RuntimeError if no record exists or refresh fails terminally.
    """
    record = get_record()
    if not record:
        raise RuntimeError("Read.ai is not connected.")
    now = int(time.time())
    exp = int(record.get("access_token_expires_at", 0))
    if record.get("access_token") and exp > now + REFRESH_LEEWAY_SECONDS:
        return record["access_token"]

    refresh_token = record.get("refresh_token")
    if not refresh_token:
        raise RuntimeError("No refresh token on file; reconnect required.")

    token_response = await refresh_tokens(cfg, refresh_token)
    new_record = persist_refreshed(record, token_response)
    return new_record["access_token"]
