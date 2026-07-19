"""Integration routes — Read.ai (live OAuth + MCP) and Salesforce (live OAuth + MCP)."""

from __future__ import annotations

import json
import os
import time
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer
from pydantic import BaseModel

from app.integrations import outlook, readai, salesforce

router = APIRouter(prefix="/api/integrations")

_READAI_STATE_COOKIE = "bx_readai_oauth"
_SF_STATE_COOKIE = "bx_sf_oauth"
_OUTLOOK_STATE_COOKIE = "bx_outlook_oauth"
_STATE_MAX_AGE_S = 600  # 10 minutes to finish the OAuth dance


def _serializer(salt: str) -> URLSafeTimedSerializer:
    secret = os.environ.get("RELAY_COOKIE_SECRET") or "dev-only-not-for-prod"
    return URLSafeTimedSerializer(secret, salt=salt)


class StatusItem(BaseModel):
    connected: bool
    status: str  # "connected" | "disconnected" | "coming-soon"
    user_email: str | None = None
    user_display: str | None = None
    org_id: str | None = None
    instance_url: str | None = None
    last_refreshed_at: int | None = None
    scope: str | None = None


class StatusResponse(BaseModel):
    readai: StatusItem
    salesforce: StatusItem
    outlook: StatusItem


@router.get("/status", response_model=StatusResponse)
def status() -> StatusResponse:
    readai_rec = readai.get_record()
    if readai_rec:
        user = readai_rec.get("user") or {}
        readai_item = StatusItem(
            connected=True,
            status="connected",
            user_email=user.get("email"),
            user_display=user.get("name") or user.get("email"),
            last_refreshed_at=readai_rec.get("obtained_at"),
            scope=readai_rec.get("scope"),
        )
    else:
        readai_item = StatusItem(connected=False, status="disconnected")

    sf_rec = salesforce.get_record()
    if sf_rec:
        sf_user = sf_rec.get("user") or {}
        sf_item = StatusItem(
            connected=True,
            status="connected",
            user_email=sf_user.get("email"),
            user_display=sf_user.get("display_name") or sf_user.get("name") or sf_user.get("username"),
            org_id=sf_user.get("organization_id"),
            instance_url=sf_rec.get("instance_url"),
            last_refreshed_at=sf_rec.get("obtained_at"),
            scope=sf_rec.get("scope"),
        )
    else:
        sf_item = StatusItem(connected=False, status="disconnected")

    outlook_rec = outlook.get_record()
    if outlook_rec:
        ouser = outlook_rec.get("user") or {}
        outlook_item = StatusItem(
            connected=True,
            status="connected",
            user_email=ouser.get("email"),
            user_display=ouser.get("name") or ouser.get("email"),
            last_refreshed_at=outlook_rec.get("obtained_at"),
            scope=outlook_rec.get("scope"),
        )
    elif outlook.is_configured():
        outlook_item = StatusItem(connected=False, status="disconnected")
    else:
        # Differentiate "needs Azure AD app reg first" from a normal disconnected.
        outlook_item = StatusItem(connected=False, status="unconfigured")

    return StatusResponse(readai=readai_item, salesforce=sf_item, outlook=outlook_item)


@router.get("/readai/connect")
def readai_connect() -> RedirectResponse:
    cfg = readai.ReadaiConfig.from_env()
    state = readai.make_state()
    verifier, challenge = readai.make_pkce_pair()
    url = readai.build_authorize_url(cfg, state=state, code_challenge=challenge)

    payload = _serializer("readai-oauth").dumps({"state": state, "verifier": verifier})
    redirect = RedirectResponse(url, status_code=302)
    redirect.set_cookie(
        _READAI_STATE_COOKIE,
        payload,
        max_age=_STATE_MAX_AGE_S,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/api/integrations/readai",
    )
    return redirect


@router.get("/readai/callback")
async def readai_callback(request: Request) -> RedirectResponse:
    cfg = readai.ReadaiConfig.from_env()
    qp = request.query_params

    error = qp.get("error")
    if error:
        msg = qp.get("error_description") or error
        return _readai_post_login_redirect(cfg, ok=False, reason=msg)

    code = qp.get("code")
    state = qp.get("state")
    if not code or not state:
        return _readai_post_login_redirect(cfg, ok=False, reason="missing code or state")

    cookie = request.cookies.get(_READAI_STATE_COOKIE)
    if not cookie:
        return _readai_post_login_redirect(cfg, ok=False, reason="state cookie missing or expired")
    try:
        signed = _serializer("readai-oauth").loads(cookie, max_age=_STATE_MAX_AGE_S)
    except BadSignature:
        return _readai_post_login_redirect(cfg, ok=False, reason="state signature invalid")

    if signed.get("state") != state:
        return _readai_post_login_redirect(cfg, ok=False, reason="state mismatch (possible CSRF)")
    verifier = signed.get("verifier")
    if not verifier:
        return _readai_post_login_redirect(cfg, ok=False, reason="missing PKCE verifier")

    try:
        token_resp = await readai.exchange_code(cfg, code=code, code_verifier=verifier)
    except Exception as e:
        return _readai_post_login_redirect(cfg, ok=False, reason=f"token exchange failed: {e}")

    access = token_resp.get("access_token")
    if not access:
        return _readai_post_login_redirect(cfg, ok=False, reason="no access token in response")

    try:
        info = await readai.fetch_userinfo(cfg, access)
    except Exception:
        info = {}

    readai.persist_initial(token_resp, info)

    redirect = _readai_post_login_redirect(cfg, ok=True)
    redirect.delete_cookie(_READAI_STATE_COOKIE, path="/api/integrations/readai")
    return redirect


def _readai_post_login_redirect(cfg: readai.ReadaiConfig, *, ok: bool, reason: str | None = None) -> RedirectResponse:
    return _post_login_redirect(cfg.post_login_redirect, "readai", ok=ok, reason=reason)


def _post_login_redirect(base: str, qkey: str, *, ok: bool, reason: str | None = None) -> RedirectResponse:
    sep = "&" if "?" in base else "?"
    if ok:
        url = f"{base}{sep}{qkey}=connected"
    else:
        url = f"{base}{sep}{qkey}=error&reason={quote(reason or 'unknown')}"
    return RedirectResponse(url, status_code=302)


@router.post("/readai/disconnect")
async def readai_disconnect() -> dict[str, bool]:
    cfg = readai.ReadaiConfig.from_env()
    record = readai.get_record()
    if record:
        # Best-effort revoke — don't block disconnect on a network error.
        for token_key, hint in (("refresh_token", "refresh_token"), ("access_token", "access_token")):
            tok = record.get(token_key)
            if tok:
                try:
                    await readai.revoke(cfg, tok, hint)
                except Exception:
                    pass
    readai.clear_record()
    return {"ok": True}


class MeetingSummary(BaseModel):
    id: str
    title: str
    start_time: str | None = None
    duration_minutes: int | None = None
    owner: str | None = None
    report_url: str | None = None


class MeetingsResponse(BaseModel):
    meetings: list[MeetingSummary]
    fetched_at: int


@router.get("/readai/meetings", response_model=MeetingsResponse)
async def readai_meetings() -> MeetingsResponse:
    """Proof-of-life: hit Read.ai's real API and return recent meetings.

    Read.ai's live API for meetings is MCP (JSON-RPC at <api_base>/mcp), not
    REST — the `/v1/meetings` URL exists in the OAuth audience config but isn't
    actually served. We call the `list_meetings` MCP tool here.
    """
    cfg = readai.ReadaiConfig.from_env()
    try:
        access = await readai.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    try:
        raw = await readai.mcp_list_meetings(cfg, access, limit=10)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    meetings = _coerce_readai_meetings(raw)
    return MeetingsResponse(meetings=meetings, fetched_at=int(time.time()))


def _coerce_readai_meetings(items: list) -> list[MeetingSummary]:
    """Shape Read.ai's MCP `list_meetings` response into our MeetingSummary list."""
    from datetime import datetime, timezone

    out: list[MeetingSummary] = []
    for m in items[:25]:
        if not isinstance(m, dict):
            continue
        mid = m.get("id") or ""
        title = m.get("title") or "(untitled meeting)"
        start_ms = m.get("start_time_ms")
        end_ms = m.get("end_time_ms")
        start_iso: str | None = None
        if isinstance(start_ms, (int, float)) and start_ms > 0:
            start_iso = datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc).isoformat()
        duration_min: int | None = None
        if isinstance(start_ms, (int, float)) and isinstance(end_ms, (int, float)) and end_ms > start_ms:
            duration_min = int((end_ms - start_ms) // 60000)
        owner_obj = m.get("owner") or {}
        owner_name = owner_obj.get("name") if isinstance(owner_obj, dict) else None
        out.append(
            MeetingSummary(
                id=str(mid),
                title=str(title),
                start_time=start_iso,
                duration_minutes=duration_min,
                owner=owner_name,
                report_url=m.get("report_url"),
            )
        )
    return out


class MeetingTranscriptResponse(BaseModel):
    id: str
    title: str
    transcript: str
    summary: str | None = None


@router.get("/readai/meeting/{meeting_id}/transcript", response_model=MeetingTranscriptResponse)
async def readai_meeting_transcript(meeting_id: str) -> MeetingTranscriptResponse:
    """Pull a single meeting's full transcript from Read.ai for the landing-page picker."""
    cfg = readai.ReadaiConfig.from_env()
    try:
        access = await readai.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    try:
        meeting = await readai.mcp_get_meeting_by_id(cfg, access, meeting_id)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    if not meeting:
        raise HTTPException(status_code=404, detail=f"Meeting {meeting_id!r} not found.")

    transcript_obj = meeting.get("transcript") or {}
    text = transcript_obj.get("text") if isinstance(transcript_obj, dict) else None
    if not text:
        raise HTTPException(
            status_code=422,
            detail="Meeting has no transcript yet — Read.ai may still be processing it.",
        )

    return MeetingTranscriptResponse(
        id=str(meeting.get("id") or meeting_id),
        title=str(meeting.get("title") or "(untitled meeting)"),
        transcript=text,
        summary=meeting.get("summary") if isinstance(meeting.get("summary"), str) else None,
    )


# Diagnostic endpoint — useful while wiring up. Safe to leave on; reveals only
# whether the env vars are present, not their values.
@router.get("/readai/diag")
def readai_diag() -> dict[str, object]:
    keys = [
        "READAI_CLIENT_ID",
        "READAI_CLIENT_SECRET",
        "READAI_AUTHORIZE_URL",
        "READAI_TOKEN_URL",
        "READAI_USERINFO_URL",
        "READAI_REVOKE_URL",
        "READAI_REDIRECT_URI",
        "READAI_SCOPE",
        "READAI_AUDIENCES",
        "READAI_API_BASE",
        "READAI_POST_LOGIN_REDIRECT",
    ]
    return {
        "env_present": {k: bool(os.environ.get(k)) for k in keys},
        "record_present": bool(readai.get_record()),
    }


# ---------- Salesforce ----------

@router.get("/salesforce/connect")
def salesforce_connect() -> RedirectResponse:
    cfg = salesforce.SalesforceConfig.from_env()
    state = salesforce.make_state()
    verifier, challenge = salesforce.make_pkce_pair()
    url = salesforce.build_authorize_url(cfg, state=state, code_challenge=challenge)

    payload = _serializer("salesforce-oauth").dumps({"state": state, "verifier": verifier})
    redirect = RedirectResponse(url, status_code=302)
    redirect.set_cookie(
        _SF_STATE_COOKIE,
        payload,
        max_age=_STATE_MAX_AGE_S,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/api/integrations/salesforce",
    )
    return redirect


@router.get("/salesforce/callback")
async def salesforce_callback(request: Request) -> RedirectResponse:
    cfg = salesforce.SalesforceConfig.from_env()
    qp = request.query_params

    error = qp.get("error")
    if error:
        msg = qp.get("error_description") or error
        return _sf_post_login_redirect(cfg, ok=False, reason=msg)

    code = qp.get("code")
    state = qp.get("state")
    if not code or not state:
        return _sf_post_login_redirect(cfg, ok=False, reason="missing code or state")

    cookie = request.cookies.get(_SF_STATE_COOKIE)
    if not cookie:
        return _sf_post_login_redirect(cfg, ok=False, reason="state cookie missing or expired")
    try:
        signed = _serializer("salesforce-oauth").loads(cookie, max_age=_STATE_MAX_AGE_S)
    except BadSignature:
        return _sf_post_login_redirect(cfg, ok=False, reason="state signature invalid")

    if signed.get("state") != state:
        return _sf_post_login_redirect(cfg, ok=False, reason="state mismatch (possible CSRF)")
    verifier = signed.get("verifier")
    if not verifier:
        return _sf_post_login_redirect(cfg, ok=False, reason="missing PKCE verifier")

    try:
        token_resp = await salesforce.exchange_code(cfg, code=code, code_verifier=verifier)
    except Exception as e:
        return _sf_post_login_redirect(cfg, ok=False, reason=f"token exchange failed: {e}")

    access = token_resp.get("access_token")
    id_url = token_resp.get("id")
    if not access:
        return _sf_post_login_redirect(cfg, ok=False, reason="no access token in response")

    info: dict = {}
    if id_url:
        try:
            info = await salesforce.fetch_userinfo(id_url, access)
        except Exception:
            info = {}

    salesforce.persist_initial(token_resp, info)

    redirect = _sf_post_login_redirect(cfg, ok=True)
    redirect.delete_cookie(_SF_STATE_COOKIE, path="/api/integrations/salesforce")
    return redirect


def _sf_post_login_redirect(cfg: salesforce.SalesforceConfig, *, ok: bool, reason: str | None = None) -> RedirectResponse:
    return _post_login_redirect(cfg.post_login_redirect, "salesforce", ok=ok, reason=reason)


@router.post("/salesforce/disconnect")
async def salesforce_disconnect() -> dict[str, bool]:
    cfg = salesforce.SalesforceConfig.from_env()
    record = salesforce.get_record()
    if record:
        for token_key in ("refresh_token", "access_token"):
            tok = record.get(token_key)
            if tok:
                try:
                    await salesforce.revoke(cfg, tok)
                except Exception:
                    pass
    salesforce.clear_record()
    return {"ok": True}


class SalesforceIdentity(BaseModel):
    user_id: str | None = None
    username: str | None = None
    display_name: str | None = None
    organization_id: str | None = None
    organization_name: str | None = None
    profile_name: str | None = None
    role_name: str | None = None
    timezone: str | None = None
    instance_url: str | None = None


@router.get("/salesforce/whoami", response_model=SalesforceIdentity)
async def salesforce_whoami() -> SalesforceIdentity:
    """Proof-of-life: hit SF's MCP getUserInfo tool with the persisted token.

    The tool returns `{ identity: {...}, userTimeAndLocale: {...} }`; we flatten
    a few fields out for the UI.
    """
    cfg = salesforce.SalesforceConfig.from_env()
    try:
        access = await salesforce.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))
    try:
        result = await salesforce.mcp_get_identity(cfg, access) or {}
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    identity = result.get("identity") or {}
    locale = result.get("userTimeAndLocale") or {}
    record = salesforce.get_record()
    return SalesforceIdentity(
        user_id=_get(identity, "userId", "user_id", "id"),
        username=_get(identity, "username", "userName"),
        display_name=_get(identity, "displayName", "name"),
        organization_id=_get(identity, "organizationId", "orgId", "organization_id"),
        organization_name=_get(identity, "organizationName", "orgName"),
        profile_name=_get(identity, "profileName", "profile"),
        role_name=_get(identity, "roleName", "role"),
        timezone=_get(locale, "timeZoneIana", "timezone", "timeZone"),
        instance_url=record.get("instance_url"),
    )


class SalesforceRecord(BaseModel):
    id: str
    name: str
    sobject_type: str
    record_url: str | None = None


class SalesforceRecentResponse(BaseModel):
    records: list[SalesforceRecord]
    fetched_at: int


@router.get("/salesforce/recent", response_model=SalesforceRecentResponse)
async def salesforce_recent() -> SalesforceRecentResponse:
    """Live proof: run a real SOQL via MCP against the user's org.

    We do a SOQL query for the 5 most recently modified Accounts — exercises
    real data access, not just identity. Clickable Lightning record URLs are
    constructed from the persisted instance_url.
    """
    cfg = salesforce.SalesforceConfig.from_env()
    try:
        access = await salesforce.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    record = salesforce.get_record()
    instance_url = (record.get("instance_url") or "").rstrip("/")

    query = "SELECT Id, Name FROM Account ORDER BY LastModifiedDate DESC LIMIT 5"
    try:
        result = await salesforce.mcp_soql(cfg, access, query)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    records_out: list[SalesforceRecord] = []
    if isinstance(result, dict):
        rows = result.get("records") or result.get("data") or []
        if isinstance(rows, list):
            for r in rows:
                if not isinstance(r, dict):
                    continue
                rid = r.get("Id") or r.get("id") or ""
                name = r.get("Name") or r.get("name") or "(unnamed)"
                rec_url = (
                    f"{instance_url}/lightning/r/Account/{rid}/view"
                    if instance_url and rid
                    else None
                )
                records_out.append(
                    SalesforceRecord(
                        id=str(rid),
                        name=str(name),
                        sobject_type="Account",
                        record_url=rec_url,
                    )
                )
    return SalesforceRecentResponse(records=records_out, fetched_at=int(time.time()))


def _get(d: dict, *keys: str) -> str | None:
    if not isinstance(d, dict):
        return None
    for k in keys:
        v = d.get(k)
        if v is not None:
            return str(v)
    return None


@router.get("/salesforce/diag")
def salesforce_diag() -> dict[str, object]:
    keys = [
        "SALESFORCE_CLIENT_ID",
        "SALESFORCE_CLIENT_SECRET",
        "SALESFORCE_LOGIN_HOST",
        "SALESFORCE_REDIRECT_URI",
        "SALESFORCE_SCOPE",
        "SALESFORCE_MCP_URL",
        "SALESFORCE_POST_LOGIN_REDIRECT",
    ]
    return {
        "env_present": {k: bool(os.environ.get(k)) for k in keys},
        "record_present": bool(salesforce.get_record()),
    }


# ---------- Outlook / Microsoft 365 ----------

@router.get("/outlook/connect")
def outlook_connect() -> RedirectResponse:
    try:
        cfg = outlook.OutlookConfig.from_env()
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    state = outlook.make_state()
    verifier, challenge = outlook.make_pkce_pair()
    url = outlook.build_authorize_url(cfg, state=state, code_challenge=challenge)

    payload = _serializer("outlook-oauth").dumps({"state": state, "verifier": verifier})
    redirect = RedirectResponse(url, status_code=302)
    redirect.set_cookie(
        _OUTLOOK_STATE_COOKIE,
        payload,
        max_age=_STATE_MAX_AGE_S,
        httponly=True,
        samesite="lax",
        secure=False,
        path="/api/integrations/outlook",
    )
    return redirect


@router.get("/outlook/callback")
async def outlook_callback(request: Request) -> RedirectResponse:
    try:
        cfg = outlook.OutlookConfig.from_env()
    except RuntimeError as e:
        # Can't build a config → can't even redirect home cleanly. Best
        # effort: send to localhost:5173 with a clear reason.
        return RedirectResponse(
            f"http://localhost:5173/?screen=connections&outlook=error&reason="
            f"{quote(str(e))}",
            status_code=302,
        )

    qp = request.query_params
    error = qp.get("error")
    if error:
        msg = qp.get("error_description") or error
        return _outlook_post_login_redirect(cfg, ok=False, reason=msg)

    code = qp.get("code")
    state = qp.get("state")
    if not code or not state:
        return _outlook_post_login_redirect(cfg, ok=False, reason="missing code or state")

    cookie = request.cookies.get(_OUTLOOK_STATE_COOKIE)
    if not cookie:
        return _outlook_post_login_redirect(cfg, ok=False, reason="state cookie missing or expired")
    try:
        signed = _serializer("outlook-oauth").loads(cookie, max_age=_STATE_MAX_AGE_S)
    except BadSignature:
        return _outlook_post_login_redirect(cfg, ok=False, reason="state signature invalid")

    if signed.get("state") != state:
        return _outlook_post_login_redirect(cfg, ok=False, reason="state mismatch (possible CSRF)")
    verifier = signed.get("verifier")
    if not verifier:
        return _outlook_post_login_redirect(cfg, ok=False, reason="missing PKCE verifier")

    try:
        token_resp = await outlook.exchange_code(cfg, code=code, code_verifier=verifier)
    except Exception as e:
        return _outlook_post_login_redirect(cfg, ok=False, reason=f"token exchange failed: {e}")

    access = token_resp.get("access_token")
    if not access:
        return _outlook_post_login_redirect(cfg, ok=False, reason="no access token in response")

    try:
        info = await outlook.fetch_userinfo(access)
    except Exception:
        info = {}

    outlook.persist_initial(token_resp, info)

    redirect = _outlook_post_login_redirect(cfg, ok=True)
    redirect.delete_cookie(_OUTLOOK_STATE_COOKIE, path="/api/integrations/outlook")
    return redirect


def _outlook_post_login_redirect(
    cfg: outlook.OutlookConfig, *, ok: bool, reason: str | None = None
) -> RedirectResponse:
    return _post_login_redirect(cfg.post_login_redirect, "outlook", ok=ok, reason=reason)


@router.post("/outlook/disconnect")
async def outlook_disconnect() -> dict[str, bool]:
    outlook.clear_record()
    return {"ok": True}


class OutlookEvent(BaseModel):
    id: str
    subject: str
    start: str | None = None
    end: str | None = None
    organizer: str | None = None
    is_online: bool = False
    web_link: str | None = None
    body_preview: str | None = None


class OutlookEventsResponse(BaseModel):
    events: list[OutlookEvent]
    fetched_at: int


@router.get("/outlook/events", response_model=OutlookEventsResponse)
async def outlook_events() -> OutlookEventsResponse:
    if not outlook.is_configured():
        raise HTTPException(
            status_code=501,
            detail=(
                "Outlook integration is not configured. See "
                "backend/app/integrations/outlook.py for Azure AD app "
                "registration steps and required .env vars."
            ),
        )
    try:
        cfg = outlook.OutlookConfig.from_env()
        access = await outlook.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    try:
        raw = await outlook.list_calendar_events(
            access, top=50, days_back=7, days_forward=14
        )
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    out: list[OutlookEvent] = []
    for ev in raw:
        if not isinstance(ev, dict):
            continue
        organizer = (ev.get("organizer") or {}).get("emailAddress") or {}
        out.append(
            OutlookEvent(
                id=str(ev.get("id") or ""),
                subject=str(ev.get("subject") or "(no subject)"),
                start=((ev.get("start") or {}).get("dateTime")),
                end=((ev.get("end") or {}).get("dateTime")),
                organizer=organizer.get("name") or organizer.get("address"),
                is_online=bool(ev.get("isOnlineMeeting")),
                web_link=ev.get("webLink"),
                body_preview=ev.get("bodyPreview"),
            )
        )
    return OutlookEventsResponse(events=out, fetched_at=int(time.time()))


class OutlookEventTranscriptResponse(BaseModel):
    id: str
    subject: str
    transcript: str


@router.get("/outlook/event/{event_id}/transcript", response_model=OutlookEventTranscriptResponse)
async def outlook_event_transcript(event_id: str) -> OutlookEventTranscriptResponse:
    """Render a single event into a transcript-shaped text for the agent.

    Note: we don't pull real Teams meeting transcripts here — that requires
    OnlineMeetingTranscript.Read.All + admin consent on the tenant. Until
    that's wired up, the agent reads the event's subject + body + attendees
    as the "transcript". Surprisingly good for many demos.
    """
    if not outlook.is_configured():
        raise HTTPException(
            status_code=501,
            detail="Outlook integration is not configured.",
        )
    try:
        cfg = outlook.OutlookConfig.from_env()
        access = await outlook.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    try:
        event = await outlook.get_event_body(access, event_id)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e))

    if not event:
        raise HTTPException(status_code=404, detail=f"Event {event_id!r} not found.")

    return OutlookEventTranscriptResponse(
        id=str(event.get("id") or event_id),
        subject=str(event.get("subject") or "(no subject)"),
        transcript=outlook.event_as_transcript(event),
    )


class OutlookDraftRequest(BaseModel):
    to: str  # comma- or semicolon-separated list of addresses, or a single one
    subject: str
    body: str


class OutlookDraftResponse(BaseModel):
    id: str
    web_link: str | None = None
    open_url: str  # Convenience: opens the user's Outlook web drafts folder


@router.post("/outlook/draft", response_model=OutlookDraftResponse)
async def outlook_draft(req: OutlookDraftRequest) -> OutlookDraftResponse:
    """Push a single email draft to the user's Outlook Drafts folder.

    The frontend fires this once per email draft when the user clicks
    "Push to Outlook". Returns the new message's `webLink` (a deep link
    that opens the draft directly in Outlook web) plus an `open_url`
    pointing at the Drafts folder root, as a fallback for clients that
    block the deep link.
    """
    if not outlook.is_configured():
        raise HTTPException(status_code=501, detail="Outlook is not configured.")
    try:
        cfg = outlook.OutlookConfig.from_env()
        access = await outlook.get_valid_access_token(cfg)
    except RuntimeError as e:
        raise HTTPException(status_code=401, detail=str(e))

    # Accept either a single address or a comma/semicolon list — the wizard
    # currently emits a single role-or-address string per draft, but we
    # don't want to break if the user edits it to multiple before pushing.
    raw = (req.to or "").strip()
    addrs: list[str] = []
    if raw:
        for part in raw.replace(";", ",").split(","):
            p = part.strip()
            # Only treat it as a real address if it looks like one — the
            # extract agent sometimes emits role strings like "CFO" in `to`.
            # Outlook accepts non-emails in toRecipients but tags them as
            # invalid; better to skip them so the draft opens cleanly.
            if "@" in p:
                addrs.append(p)

    try:
        msg = await outlook.create_draft_email(
            access,
            to=addrs,
            subject=req.subject,
            body=req.body,
        )
    except RuntimeError as e:
        # Most common: 403 if Mail.ReadWrite wasn't in the consented scopes.
        # Surface a clear instruction.
        msg_text = str(e)
        if "403" in msg_text or "InsufficientScope" in msg_text:
            raise HTTPException(
                status_code=403,
                detail=(
                    "Outlook draft needs the Mail.ReadWrite permission. "
                    "Disconnect Outlook on the Connections page and connect "
                    "again to refresh the token with the new scope."
                ),
            )
        raise HTTPException(status_code=502, detail=msg_text)

    return OutlookDraftResponse(
        id=str(msg.get("id") or ""),
        web_link=msg.get("webLink"),
        open_url="https://outlook.office.com/mail/drafts",
    )


@router.get("/outlook/diag")
def outlook_diag() -> dict[str, object]:
    keys = [
        "OUTLOOK_TENANT_ID",
        "OUTLOOK_CLIENT_ID",
        "OUTLOOK_CLIENT_SECRET",
        "OUTLOOK_REDIRECT_URI",
        "OUTLOOK_SCOPE",
        "OUTLOOK_POST_LOGIN_REDIRECT",
    ]
    return {
        "env_present": {k: bool(os.environ.get(k)) for k in keys},
        "configured": outlook.is_configured(),
        "record_present": bool(outlook.get_record()),
    }
