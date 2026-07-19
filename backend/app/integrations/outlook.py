"""Microsoft 365 / Outlook OAuth + Graph client.

Status: scaffolding. Won't actually run until an Azure AD app is registered
and these env vars are set in backend/.env:

    OUTLOOK_TENANT_ID=<your-tenant-id>   # your Entra tenant ID
    OUTLOOK_CLIENT_ID=<app id from Azure portal>
    # OPTIONAL — for confidential-client flow:
    OUTLOOK_CLIENT_SECRET=<client secret>
    OUTLOOK_REDIRECT_URI=http://localhost:8000/api/integrations/outlook/callback
    OUTLOOK_SCOPE=offline_access User.Read Calendars.Read OnlineMeetingTranscript.Read.All
    OUTLOOK_POST_LOGIN_REDIRECT=http://localhost:5173/?screen=connections

App-registration steps (one-time):

  1. portal.azure.com → Microsoft Entra ID → App registrations → New registration
  2. Name: Relay (single-tenant)
  3. Redirect URI (Web): http://localhost:8000/api/integrations/outlook/callback
  4. After creation, API permissions → Add a permission → Microsoft Graph
     → Delegated: User.Read, Calendars.Read, offline_access, OnlineMeetings.Read,
       OnlineMeetingTranscript.Read.All
     → Click "Grant admin consent for <your org>"
  5. Certificates & secrets → New client secret (12 months) → copy value
  6. Overview → copy Application (client) ID
  7. Paste into backend/.env as the vars above, restart uvicorn.

Once those are set, /api/integrations/outlook/connect will work end-to-end.
Until then, the routes return a clear "not configured" error.

Mirrors the readai.py / salesforce.py shape so connections page + flow code
look the same.
"""

from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode

import httpx

from . import store

INTEGRATION = "outlook"
REFRESH_LEEWAY_SECONDS = 60


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def make_pkce_pair() -> tuple[str, str]:
    verifier = _b64url(secrets.token_bytes(32))
    challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def make_state() -> str:
    return _b64url(secrets.token_bytes(24))


@dataclass(frozen=True)
class OutlookConfig:
    tenant_id: str
    client_id: str
    client_secret: str | None  # None → public client (PKCE only)
    redirect_uri: str
    scope: str
    post_login_redirect: str

    @property
    def authorize_url(self) -> str:
        return (
            f"https://login.microsoftonline.com/{self.tenant_id}"
            "/oauth2/v2.0/authorize"
        )

    @property
    def token_url(self) -> str:
        return (
            f"https://login.microsoftonline.com/{self.tenant_id}"
            "/oauth2/v2.0/token"
        )

    @classmethod
    def from_env(cls) -> "OutlookConfig":
        def need(key: str) -> str:
            v = (os.environ.get(key) or "").strip()
            if not v:
                raise RuntimeError(
                    f"Outlook integration not configured: missing {key}. "
                    f"See backend/app/integrations/outlook.py for setup steps."
                )
            return v

        return cls(
            tenant_id=need("OUTLOOK_TENANT_ID"),
            client_id=need("OUTLOOK_CLIENT_ID"),
            client_secret=(os.environ.get("OUTLOOK_CLIENT_SECRET") or "").strip() or None,
            redirect_uri=need("OUTLOOK_REDIRECT_URI"),
            scope=os.environ.get("OUTLOOK_SCOPE", "").strip()
            or "offline_access User.Read Calendars.Read",
            post_login_redirect=need("OUTLOOK_POST_LOGIN_REDIRECT"),
        )


def is_configured() -> bool:
    """Cheap probe — used by status to decide between 'disconnected' and 'unconfigured'."""
    return bool(
        (os.environ.get("OUTLOOK_TENANT_ID") or "").strip()
        and (os.environ.get("OUTLOOK_CLIENT_ID") or "").strip()
        and (os.environ.get("OUTLOOK_REDIRECT_URI") or "").strip()
    )


def build_authorize_url(cfg: OutlookConfig, state: str, code_challenge: str) -> str:
    params: list[tuple[str, str]] = [
        ("client_id", cfg.client_id),
        ("response_type", "code"),
        ("redirect_uri", cfg.redirect_uri),
        ("scope", cfg.scope),
        ("state", state),
        ("code_challenge", code_challenge),
        ("code_challenge_method", "S256"),
        ("response_mode", "query"),
        # prompt=select_account so multi-account users get to pick.
        ("prompt", "select_account"),
    ]
    return f"{cfg.authorize_url}?{urlencode(params, doseq=True)}"


async def exchange_code(
    cfg: OutlookConfig, code: str, code_verifier: str
) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("client_id", cfg.client_id),
        ("grant_type", "authorization_code"),
        ("code", code),
        ("redirect_uri", cfg.redirect_uri),
        ("code_verifier", code_verifier),
        ("scope", cfg.scope),
    ]
    if cfg.client_secret:
        data.append(("client_secret", cfg.client_secret))
    body = urlencode(data, doseq=True)
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(
            cfg.token_url,
            content=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"Outlook token exchange failed: {r.status_code} {r.text}")
    return r.json()


async def refresh_tokens(cfg: OutlookConfig, refresh_token: str) -> dict[str, Any]:
    data: list[tuple[str, str]] = [
        ("client_id", cfg.client_id),
        ("grant_type", "refresh_token"),
        ("refresh_token", refresh_token),
        ("scope", cfg.scope),
    ]
    if cfg.client_secret:
        data.append(("client_secret", cfg.client_secret))
    body = urlencode(data, doseq=True)
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(
            cfg.token_url,
            content=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"Outlook token refresh failed: {r.status_code} {r.text}")
    return r.json()


# ---------- Token persistence ----------

def get_record() -> dict[str, Any]:
    return store.get(INTEGRATION)


def clear_record() -> None:
    store.delete(INTEGRATION)


def persist_initial(token_resp: dict[str, Any], user: dict[str, Any] | None = None) -> None:
    now = int(time.time())
    expires_in = int(token_resp.get("expires_in") or 0)
    rec: dict[str, Any] = {
        "access_token": token_resp.get("access_token"),
        "refresh_token": token_resp.get("refresh_token"),
        "expires_at": now + expires_in if expires_in else None,
        "obtained_at": now,
        "scope": token_resp.get("scope") or "",
        "token_type": token_resp.get("token_type") or "Bearer",
    }
    if user:
        rec["user"] = user
    store.set_(INTEGRATION, rec)


async def get_valid_access_token(cfg: OutlookConfig) -> str:
    rec = get_record()
    if not rec:
        raise RuntimeError("Outlook is not connected.")
    access = rec.get("access_token")
    expires_at = rec.get("expires_at") or 0
    now = int(time.time())
    if access and expires_at and expires_at - REFRESH_LEEWAY_SECONDS > now:
        return access
    refresh = rec.get("refresh_token")
    if not refresh:
        raise RuntimeError("Outlook access token expired and no refresh token available.")
    fresh = await refresh_tokens(cfg, refresh)
    new_access = fresh.get("access_token")
    if not new_access:
        raise RuntimeError("Outlook refresh did not return an access token.")
    new_record = dict(rec)
    new_record["access_token"] = new_access
    new_record["expires_at"] = now + int(fresh.get("expires_in") or 3600)
    new_record["obtained_at"] = now
    if "refresh_token" in fresh:
        new_record["refresh_token"] = fresh["refresh_token"]
    if "scope" in fresh:
        new_record["scope"] = fresh["scope"]
    store.set_(INTEGRATION, new_record)
    return new_access


# ---------- Graph API helpers ----------

GRAPH_BASE = "https://graph.microsoft.com/v1.0"


async def graph_get(access_token: str, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Plain Graph GET. `path` should start with /, e.g. '/me/events'."""
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.get(
            f"{GRAPH_BASE}{path}",
            params=params,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
    if r.status_code != 200:
        raise RuntimeError(f"Graph {path} failed: {r.status_code} {r.text[:400]}")
    return r.json()


async def fetch_userinfo(access_token: str) -> dict[str, Any]:
    """GET /me — display name + email."""
    me = await graph_get(access_token, "/me")
    return {
        "email": me.get("mail") or me.get("userPrincipalName"),
        "name": me.get("displayName"),
        "id": me.get("id"),
    }


async def list_calendar_events(
    access_token: str,
    top: int = 50,
    days_back: int = 1,
    days_forward: int = 14,
) -> list[dict[str, Any]]:
    """List the user's calendar events as an agenda.

    Window: (now - days_back) → (now + days_forward), ordered by start time
    ascending. Used by both the Dashboard agenda view and the standalone
    picker — agenda ordering is correct for both.

    Why a window: a "what's coming up + just-finished" view is much more
    useful than "most-recently-modified". Spend Management analysts want to
    see today's afternoon call (about to start) and yesterday's check-in
    (ready to process) side by side. Lastmod ordering buries today's
    schedule behind random invites that got edited.

    We use $filter on start/dateTime, which is the only ordering Graph
    natively supports on /me/events without /calendarview (which has its
    own quirks). 50-event ceiling is generous; if a user has more than that
    in two weeks, the demo isn't the limiting factor.
    """
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    start_window = (now - timedelta(days=days_back)).replace(microsecond=0).isoformat()
    end_window = (now + timedelta(days=days_forward)).replace(microsecond=0).isoformat()

    res = await graph_get(
        access_token,
        "/me/events",
        {
            "$top": str(top),
            "$filter": (
                f"start/dateTime ge '{start_window}' "
                f"and start/dateTime le '{end_window}'"
            ),
            "$orderby": "start/dateTime asc",
            "$select": (
                "id,subject,bodyPreview,body,start,end,organizer,"
                "attendees,onlineMeeting,isOnlineMeeting,webLink"
            ),
        },
    )
    return res.get("value") or []


async def create_draft_email(
    access_token: str,
    *,
    to: list[str],
    subject: str,
    body: str,
    body_content_type: str = "Text",
) -> dict[str, Any]:
    """Create a draft message in the user's Outlook Drafts folder.

    Uses Graph `POST /me/messages` which persists the draft and returns the
    full Message resource (including its `id` and `webLink`). The draft is
    NOT sent — the user opens Outlook, finds it under Drafts, can edit and
    send themselves. Same behavior as composing in Outlook and walking
    away without hitting Send.

    Required scope: Mail.ReadWrite (delegated). If the access token wasn't
    granted this scope the call returns 403.

    `to` is a list of email addresses (strings). Empty list is allowed —
    Graph creates a draft with no recipients, which Outlook shows as
    "Untitled". We accept that to be lenient on caller data quality.
    """
    payload: dict[str, Any] = {
        "subject": subject or "(no subject)",
        "body": {
            "contentType": body_content_type,
            "content": body or "",
        },
        "toRecipients": [
            {"emailAddress": {"address": addr}} for addr in to if addr
        ],
    }
    async with httpx.AsyncClient(timeout=20.0) as client:
        r = await client.post(
            f"{GRAPH_BASE}/me/messages",
            json=payload,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )
    if r.status_code not in (200, 201):
        raise RuntimeError(
            f"Graph create-draft failed: {r.status_code} {r.text[:400]}"
        )
    return r.json()


async def get_event_body(access_token: str, event_id: str) -> dict[str, Any]:
    """Fetch full body of a single event for transcript-feed use."""
    return await graph_get(
        access_token,
        f"/me/events/{event_id}",
        {
            "$select": (
                "id,subject,body,bodyPreview,start,end,organizer,"
                "attendees,onlineMeeting,isOnlineMeeting,location"
            )
        },
    )


def event_as_transcript(event: dict[str, Any]) -> str:
    """Render a Graph event into a plain-text 'transcript' the agent can read.

    Used because pulling a real Teams meeting transcript requires
    OnlineMeetingTranscript.Read.All + admin consent, which is harder to
    set up than just reading event metadata. For the demo path, we feed
    the agent the event's metadata + body as if it were a meeting note.
    """
    lines: list[str] = []
    subject = (event.get("subject") or "(no subject)").strip()
    lines.append(f"Meeting: {subject}")

    start_obj = event.get("start") or {}
    end_obj = event.get("end") or {}
    when = start_obj.get("dateTime")
    if when:
        lines.append(f"When: {when} → {end_obj.get('dateTime', '?')}")

    organizer = (event.get("organizer") or {}).get("emailAddress") or {}
    if organizer:
        org_name = organizer.get("name") or organizer.get("address") or ""
        if org_name:
            lines.append(f"Organizer: {org_name}")

    attendees_raw = event.get("attendees") or []
    names = []
    for a in attendees_raw:
        ea = (a.get("emailAddress") or {})
        if ea.get("name"):
            names.append(ea["name"])
        elif ea.get("address"):
            names.append(ea["address"])
    if names:
        lines.append(f"Attendees: {', '.join(names)}")

    body_obj = event.get("body") or {}
    content = body_obj.get("content")
    content_type = body_obj.get("contentType")
    if content:
        # Body can be HTML or text. Strip HTML tags very minimally so the
        # agent doesn't see <p> noise.
        if content_type and content_type.lower() == "html":
            import re

            content = re.sub(r"<[^>]+>", " ", content)
            content = re.sub(r"&nbsp;", " ", content)
            content = re.sub(r"\s+", " ", content).strip()
        lines.append("")
        lines.append("Notes / agenda:")
        lines.append(content)
    return "\n".join(lines)
