"""Salesforce OAuth 2.1 client + Hosted MCP wrapper.

Implements:
- Authorization Code + PKCE (S256) flow against an SF org's /services/oauth2/*
- client_secret_basic on the token endpoint
- Atomic refresh-token persistence (SF refresh tokens are typically long-lived
  and not single-use, but we handle rotation gracefully if the org enables it)
- userinfo lookup via the per-user `id` URL SF returns in the token response
- Token revocation on disconnect
- MCP client for Salesforce Hosted MCP (sobject-all), reusing the same JSON-RPC
  pattern as Read.ai's MCP
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from . import store

INTEGRATION = "salesforce"

# Refresh access tokens this many seconds before our local "expires_at" estimate.
REFRESH_LEEWAY_SECONDS = 60

# SF tokens don't carry expires_in in the response. Default lifetime assumption
# (2h is the SF default session timeout); we refresh proactively before that.
DEFAULT_ACCESS_TOKEN_LIFETIME_S = 60 * 60  # 1h conservative; SF default is 2h


@dataclass(frozen=True)
class SalesforceConfig:
    client_id: str
    client_secret: str
    login_host: str  # e.g. yourcompany.my.salesforce.com
    redirect_uri: str
    scope: str
    mcp_url: str
    post_login_redirect: str

    @property
    def authorize_url(self) -> str:
        return f"https://{self.login_host}/services/oauth2/authorize"

    @property
    def token_url(self) -> str:
        return f"https://{self.login_host}/services/oauth2/token"

    @property
    def revoke_url(self) -> str:
        return f"https://{self.login_host}/services/oauth2/revoke"

    @classmethod
    def from_env(cls) -> "SalesforceConfig":
        def need(key: str) -> str:
            v = os.environ.get(key, "").strip()
            if not v:
                raise RuntimeError(f"Missing required env var: {key}")
            return v

        return cls(
            client_id=need("SALESFORCE_CLIENT_ID"),
            client_secret=need("SALESFORCE_CLIENT_SECRET"),
            login_host=need("SALESFORCE_LOGIN_HOST"),
            redirect_uri=need("SALESFORCE_REDIRECT_URI"),
            scope=need("SALESFORCE_SCOPE"),
            mcp_url=need("SALESFORCE_MCP_URL"),
            post_login_redirect=need("SALESFORCE_POST_LOGIN_REDIRECT"),
        )


def opp_custom_fields() -> dict[str, Any]:
    """Org-specific required custom fields for every new/seeded Opportunity.

    Driven by env var SALESFORCE_OPP_CUSTOM_FIELDS (a JSON object). Empty/unset →
    {} (a clean Developer Edition org needs none). The sentinel string "@today"
    is substituted with today's ISO date — used for date fields like
    Start_Date__c that can't be a fixed literal.

    a prod org might set, e.g.:
        {"Start_Date__c":"@today","Duration_Weeks__c":8,
         "Opp_Industry__c":"Distribution",
         "Practice_Area__c":"Carve-out and Integration Group"}
    """
    raw = (os.environ.get("SALESFORCE_OPP_CUSTOM_FIELDS") or "").strip()
    if not raw:
        return {}
    try:
        fields = json.loads(raw)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"SALESFORCE_OPP_CUSTOM_FIELDS is not valid JSON: {e}"
        ) from e
    from datetime import date

    today = date.today().isoformat()
    return {k: (today if v == "@today" else v) for k, v in fields.items()}


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def make_state() -> str:
    return _b64url(secrets.token_bytes(24))


def _basic_auth_header(cfg: SalesforceConfig) -> str:
    raw = f"{cfg.client_id}:{cfg.client_secret}".encode("utf-8")
    return "Basic " + base64.b64encode(raw).decode("ascii")


def _form_post_kwargs(data: list[tuple[str, str]]) -> dict[str, Any]:
    """Same httpx 0.27.2 workaround as readai.py — encode form body ourselves."""
    body = urlencode(data, doseq=True)
    return {
        "content": body,
        "headers": {"Content-Type": "application/x-www-form-urlencoded"},
    }


def build_authorize_url(cfg: SalesforceConfig, state: str, code_challenge: str) -> str:
    params: list[tuple[str, str]] = [
        ("client_id", cfg.client_id),
        ("response_type", "code"),
        ("redirect_uri", cfg.redirect_uri),
        ("scope", cfg.scope),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
        # `prompt=login` would force re-auth; omit so SF reuses session.
    ]
    return f"{cfg.authorize_url}?{urlencode(params, doseq=True)}"


async def exchange_code(
    cfg: SalesforceConfig, code: str, code_verifier: str
) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("grant_type", "authorization_code"),
        ("code", code),
        ("redirect_uri", cfg.redirect_uri),
        ("code_verifier", code_verifier),
    ]
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(cfg.token_url, **kwargs)
    if r.status_code != 200:
        raise RuntimeError(f"SF token exchange failed: {r.status_code} {r.text[:500]}")
    return r.json()


async def refresh_tokens(cfg: SalesforceConfig, refresh_token: str) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("grant_type", "refresh_token"),
        ("refresh_token", refresh_token),
    ]
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(cfg.token_url, **kwargs)
    if r.status_code != 200:
        raise RuntimeError(f"SF token refresh failed: {r.status_code} {r.text[:500]}")
    return r.json()


async def revoke(cfg: SalesforceConfig, token: str) -> None:
    """SF revocation accepts either access or refresh tokens via the `token` param."""
    data: list[tuple[str, str]] = [("token", token)]
    kwargs = _form_post_kwargs(data)
    kwargs["headers"] = {
        **kwargs["headers"],
        "Authorization": _basic_auth_header(cfg),
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        await client.post(cfg.revoke_url, **kwargs)


async def fetch_userinfo(id_url: str, access_token: str) -> dict[str, Any]:
    """SF returns a per-user `id` URL in the token response — use that directly."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        r = await client.get(
            id_url,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"SF userinfo failed: {r.status_code} {r.text[:400]}")
    return r.json()


def _record_from_token_response(
    token_response: dict[str, Any], userinfo: dict[str, Any] | None
) -> dict[str, Any]:
    now = int(time.time())
    # SF doesn't return expires_in. Use issued_at if present (epoch ms as string).
    issued_ms = token_response.get("issued_at")
    issued_s = now
    if isinstance(issued_ms, str) and issued_ms.isdigit():
        issued_s = int(issued_ms) // 1000
    elif isinstance(issued_ms, (int, float)):
        issued_s = int(issued_ms) // 1000

    record: dict[str, Any] = {
        "access_token": token_response["access_token"],
        "access_token_expires_at": issued_s + DEFAULT_ACCESS_TOKEN_LIFETIME_S,
        "scope": token_response.get("scope"),
        "token_type": token_response.get("token_type", "Bearer"),
        "instance_url": token_response.get("instance_url"),
        "id_url": token_response.get("id"),
        "issued_at": issued_s,
        "obtained_at": now,
    }
    if "refresh_token" in token_response:
        record["refresh_token"] = token_response["refresh_token"]
    if userinfo:
        record["user"] = {
            "email": userinfo.get("email"),
            "name": userinfo.get("name") or userinfo.get("preferred_username"),
            "username": userinfo.get("preferred_username"),
            "user_id": userinfo.get("user_id"),
            "organization_id": userinfo.get("organization_id"),
            "display_name": userinfo.get("display_name") or userinfo.get("name"),
        }
    return record


def persist_initial(token_response: dict[str, Any], userinfo: dict[str, Any]) -> dict[str, Any]:
    record = _record_from_token_response(token_response, userinfo)
    store.set_(INTEGRATION, record)
    return record


def persist_refreshed(
    previous: dict[str, Any], token_response: dict[str, Any]
) -> dict[str, Any]:
    record = dict(previous)
    record.update(_record_from_token_response(token_response, userinfo=None))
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


async def get_valid_access_token(cfg: SalesforceConfig) -> str:
    record = get_record()
    if not record:
        raise RuntimeError("Salesforce is not connected.")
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


def _parse_mcp_response(text: str) -> dict[str, Any]:
    """SF MCP can respond as either raw JSON or SSE (`data: {...}`)."""
    if not text:
        return {}
    m = re.search(r"^data: (.+)$", text, re.MULTILINE)
    return json.loads(m.group(1)) if m else json.loads(text)


def _mcp_headers(access_token: str, session_id: str | None = None) -> dict[str, str]:
    h = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": "2024-11-05",
    }
    if session_id:
        h["Mcp-Session-Id"] = session_id
    return h


async def mcp_call(
    cfg: SalesforceConfig,
    access_token: str,
    method: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """JSON-RPC call to Salesforce Hosted MCP (sobject-all by default).

    SF's Hosted MCP enforces the full streamable-HTTP session lifecycle:
      1. POST initialize       → server returns Mcp-Session-Id header
      2. POST notifications/initialized → required handshake completion
      3. POST <method>         → the actual call, with Mcp-Session-Id

    Without step 2, SF silently returns 200 + empty body on subsequent calls.
    We run the whole dance per logical call inside one AsyncClient so the
    TLS connection is reused.
    """
    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1) initialize
        init_body = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "relay", "version": "0.1.0"},
            },
        }
        r_init = await client.post(cfg.mcp_url, json=init_body, headers=_mcp_headers(access_token))
        if r_init.status_code != 200:
            raise RuntimeError(f"SF MCP initialize failed: {r_init.status_code} {r_init.text[:500]}")
        sid = r_init.headers.get("Mcp-Session-Id") or r_init.headers.get("mcp-session-id")
        if not sid:
            raise RuntimeError("SF MCP initialize did not return Mcp-Session-Id header")
        init_payload = _parse_mcp_response(r_init.text)
        if "error" in init_payload:
            raise RuntimeError(f"SF MCP initialize error: {init_payload['error']}")

        # 2) notifications/initialized (no id — it's a notification, not a request)
        r_notify = await client.post(
            cfg.mcp_url,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            headers=_mcp_headers(access_token, sid),
        )
        # 202 Accepted is the standard response; some servers may return 200.
        if r_notify.status_code not in (200, 202, 204):
            raise RuntimeError(
                f"SF MCP initialized notification failed: {r_notify.status_code} {r_notify.text[:300]}"
            )

        # 3) the actual call
        call_body: dict[str, Any] = {"jsonrpc": "2.0", "id": str(uuid.uuid4()), "method": method}
        if params is not None:
            call_body["params"] = params
        r_call = await client.post(cfg.mcp_url, json=call_body, headers=_mcp_headers(access_token, sid))

    if r_call.status_code != 200:
        raise RuntimeError(f"SF MCP {method} failed: {r_call.status_code} {r_call.text[:500]}")
    payload = _parse_mcp_response(r_call.text)
    if "error" in payload:
        raise RuntimeError(f"SF MCP {method} error: {payload['error']}")
    return payload.get("result", {})


def _mcp_text_payload(result: dict[str, Any]) -> Any:
    """Unwrap MCP tool result content[0].text JSON."""
    content = result.get("content") or []
    for item in content:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                return json.loads(item.get("text") or "")
            except json.JSONDecodeError:
                return item.get("text")
    return None


async def mcp_get_identity(
    cfg: SalesforceConfig, access_token: str
) -> dict[str, Any] | None:
    """Calls the `getUserInfo` MCP tool (the actual name in sobject-all — the
    public docs list it as `getIdentity` but the live server uses getUserInfo)."""
    res = await mcp_call(
        cfg, access_token, "tools/call", {"name": "getUserInfo", "arguments": {}}
    )
    return _mcp_text_payload(res)


async def mcp_soql(
    cfg: SalesforceConfig, access_token: str, query: str
) -> dict[str, Any] | None:
    """Calls `soqlQuery` (live tool takes arg `q`, not `query`, despite docs)."""
    res = await mcp_call(
        cfg,
        access_token,
        "tools/call",
        {"name": "soqlQuery", "arguments": {"q": query}},
    )
    return _mcp_text_payload(res)


async def mcp_sosl(
    cfg: SalesforceConfig, access_token: str, query: str
) -> dict[str, Any] | None:
    """Calls the SOSL `find` MCP tool — Salesforce's relevance-ranked text
    search (same engine the Lightning UI uses for global search).

    SOSL beats SOQL `LIKE` for name search:
      - Tokenizes the term (`FIND {Rick Camino}` matches both Rick AND Camino)
      - Returns results in relevance order, not LastModifiedDate order
      - Case-insensitive
      - Handles stemming / fuzzy spelling

    Caller is responsible for the SOSL syntax (see SF docs); example:
        FIND {Rick Camino} IN NAME FIELDS RETURNING Contact(Id, Name, ...)
    """
    res = await mcp_call(
        cfg,
        access_token,
        "tools/call",
        {"name": "find", "arguments": {"q": query}},
    )
    return _mcp_text_payload(res)


def _sosl_escape(term: str) -> str:
    """Escape SOSL reserved characters. The SF docs list these as needing
    a backslash escape inside the FIND {...} braces:
        ? & | ! { } [ ] ( ) ^ ~ * : \\ " ' + -

    For names this is usually a no-op, but guard against weird transcripts.
    """
    out: list[str] = []
    reserved = set("?&|!{}[]()^~*:\\\"'+-")
    for ch in term:
        if ch in reserved:
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out).strip()


async def mcp_recent_records(
    cfg: SalesforceConfig, access_token: str, sobject_type: str, limit: int = 5
) -> dict[str, Any] | None:
    """Calls `listRecentSobjectRecords` — the actual name (docs called it
    `getRecentlyViewed`)."""
    res = await mcp_call(
        cfg,
        access_token,
        "tools/call",
        {
            "name": "listRecentSobjectRecords",
            "arguments": {"sObjectType": sobject_type, "limit": limit},
        },
    )
    return _mcp_text_payload(res)


# ---------------------------------------------------------------------------
# Higher-level SOQL helpers for the entity-resolution flow
#
# Built on `mcp_soql` above. The agent's pass-1 extractor produces names from
# the transcript; these helpers turn names into ranked SF record candidates so
# the user can pick on the Confirm Participants screen.
# ---------------------------------------------------------------------------

def _soql_escape(s: str) -> str:
    """Escape a string for safe interpolation into a SOQL literal.

    SOQL needs backslash + single-quote escaping; we also drop control chars
    that the search shouldn't contain anyway. Search terms come from the
    pass-1 agent (model output), not raw end-user input, but escaping is
    cheap and forgiving of weird transcript artifacts.
    """
    return s.replace("\\", "\\\\").replace("'", "\\'").strip()


async def search_accounts(
    cfg: SalesforceConfig,
    access_token: str,
    name: str,
    limit: int = 5,
) -> list[dict[str, Any]]:
    """Relevance-ranked Account search. Uses SOSL via the `find` MCP tool
    (same engine the Lightning UI's global search uses).

    Returns: [{"id", "name", "industry"}]
    """
    term = (name or "").strip()
    if not term:
        return []
    escaped = _sosl_escape(term)
    if not escaped:
        return []

    q = (
        "FIND {" + escaped + "} IN NAME FIELDS RETURNING "
        f"Account(Id, Name, Industry LIMIT {limit})"
    )
    payload = await mcp_sosl(cfg, access_token, q) or {}
    records = payload.get("searchRecords", []) if isinstance(payload, dict) else []

    out: list[dict[str, Any]] = []
    for r in records:
        rid = r.get("Id")
        if not rid:
            continue
        attr_type = (r.get("attributes") or {}).get("type")
        if attr_type and attr_type != "Account":
            continue
        out.append({
            "id": rid,
            "name": r.get("Name") or "(unnamed)",
            "industry": r.get("Industry"),
        })
        if len(out) >= limit:
            break
    return out


async def list_contacts_under_account(
    cfg: SalesforceConfig,
    access_token: str,
    account_id: str,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """All Contacts under a single Account. Used to rank participant matches client-side.

    Returns: [{"id", "name", "title", "account_id", "account_name"}]
    """
    if not account_id:
        return []
    safe_id = _soql_escape(account_id)
    q = (
        "SELECT Id, FirstName, LastName, Name, Title, AccountId, Account.Name "
        f"FROM Contact WHERE AccountId = '{safe_id}' "
        f"ORDER BY LastModifiedDate DESC LIMIT {limit}"
    )
    payload = await mcp_soql(cfg, access_token, q)
    records = (payload or {}).get("records", []) if isinstance(payload, dict) else []
    out: list[dict[str, Any]] = []
    for r in records:
        out.append({
            "id": r.get("Id"),
            "name": r.get("Name") or f"{r.get('FirstName') or ''} {r.get('LastName') or ''}".strip() or "(unnamed)",
            "title": r.get("Title"),
            "account_id": r.get("AccountId"),
            "account_name": ((r.get("Account") or {}) if isinstance(r.get("Account"), dict) else {}).get("Name"),
        })
    return out


async def search_contacts_global(
    cfg: SalesforceConfig,
    access_token: str,
    name: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Global Contact search across ALL Accounts, relevance-ranked.

    Uses SOSL via the `find` MCP tool — same engine the Lightning UI runs
    for global search. Tokenizes the input ("Rick Camino" matches contacts
    with Rick AND/OR Camino in their name) and returns results in
    relevance order. Beats the previous SOQL `LIKE %term%` approach which
    returned LastModifiedDate-ordered noise when the term was a single
    common token (e.g. searching "Rick" missed Rick Camino entirely
    because his record wasn't recently modified).

    Returns: [{"id", "name", "title", "account_id", "account_name"}]
    """
    term = (name or "").strip()
    if not term:
        return []
    escaped = _sosl_escape(term)
    if not escaped:
        return []

    q = (
        "FIND {" + escaped + "} IN NAME FIELDS RETURNING "
        f"Contact(Id, Name, Title, AccountId, Account.Name LIMIT {limit})"
    )
    payload = await mcp_sosl(cfg, access_token, q) or {}
    records = payload.get("searchRecords", []) if isinstance(payload, dict) else []

    out: list[dict[str, Any]] = []
    for r in records:
        rid = r.get("Id")
        if not rid:
            continue
        # Skip non-Contact records defensively (we asked for Contact only,
        # but SOSL can mix object types if the schema changes).
        attr_type = (r.get("attributes") or {}).get("type")
        if attr_type and attr_type != "Contact":
            continue
        account = r.get("Account") if isinstance(r.get("Account"), dict) else {}
        out.append({
            "id": rid,
            "name": r.get("Name") or "(unnamed)",
            "title": r.get("Title"),
            "account_id": r.get("AccountId"),
            "account_name": (account or {}).get("Name"),
        })
        if len(out) >= limit:
            break
    return out


async def get_account_by_id(
    cfg: SalesforceConfig,
    access_token: str,
    account_id: str,
) -> dict[str, Any] | None:
    """Single Account lookup by Id. Returns {"id", "name", "industry"} or None."""
    if not account_id:
        return None
    safe_id = _soql_escape(account_id)
    q = f"SELECT Id, Name, Industry FROM Account WHERE Id = '{safe_id}' LIMIT 1"
    payload = await mcp_soql(cfg, access_token, q)
    records = (payload or {}).get("records", []) if isinstance(payload, dict) else []
    if not records:
        return None
    r = records[0]
    return {
        "id": r.get("Id"),
        "name": r.get("Name") or "(unnamed)",
        "industry": r.get("Industry"),
    }


async def list_open_opportunities_under_account(
    cfg: SalesforceConfig,
    access_token: str,
    account_id: str,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Opportunities under an Account that aren't Closed Won / Closed Lost.

    Returns: [{"id", "name", "stage", "amount", "close_date"}]
    """
    if not account_id:
        return []
    safe_id = _soql_escape(account_id)
    q = (
        "SELECT Id, Name, StageName, Amount, CloseDate "
        f"FROM Opportunity WHERE AccountId = '{safe_id}' "
        "AND StageName NOT IN ('Closed Won', 'Closed Lost') "
        f"ORDER BY LastModifiedDate DESC LIMIT {limit}"
    )
    payload = await mcp_soql(cfg, access_token, q)
    records = (payload or {}).get("records", []) if isinstance(payload, dict) else []
    out: list[dict[str, Any]] = []
    for r in records:
        out.append({
            "id": r.get("Id"),
            "name": r.get("Name") or "(unnamed)",
            "stage": r.get("StageName"),
            "amount": r.get("Amount"),
            "close_date": r.get("CloseDate"),
        })
    return out

