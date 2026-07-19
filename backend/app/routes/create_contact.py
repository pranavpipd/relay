"""POST /api/create-contact — immediate, idempotent Contact create in SF.

Used by the Confirm Participants screen's "Create now" button so the audience
watches a Contact land in Salesforce *before* the main commit step. Same
idempotency rule as `/api/commit`'s contact_create path: look up by
(FirstName, LastName, AccountId) first; reuse the Id if it already exists.

Returns the Lightning URL so the frontend can show it inline.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.integrations import salesforce

router = APIRouter()


class CreateContactRequest(BaseModel):
    account_id: str
    first_name: str
    last_name: str
    role_hint: str | None = None
    reason: str | None = None


class CreateContactResponse(BaseModel):
    id: str
    name: str  # rendered "FirstName LastName" — matches SF's Name auto-field
    title: str | None
    account_id: str
    url: str  # Lightning URL
    action: str  # "created" or "reused"


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


async def _find_contact_by_name(
    cfg: salesforce.SalesforceConfig,
    access: str,
    first: str,
    last: str,
    account_id: str,
) -> str | None:
    res = await salesforce.mcp_soql(
        cfg,
        access,
        f"SELECT Id FROM Contact WHERE FirstName = '{_esc(first)}' "
        f"AND LastName = '{_esc(last)}' AND AccountId = '{_esc(account_id)}' "
        "ORDER BY CreatedDate ASC LIMIT 1",
    )
    rows = (res or {}).get("records") or []
    return rows[0].get("Id") if rows else None


async def _create_contact(
    cfg: salesforce.SalesforceConfig,
    access: str,
    body: dict[str, Any],
) -> str:
    result = await salesforce.mcp_call(
        cfg,
        access,
        "tools/call",
        {"name": "createSobjectRecord", "arguments": {"sobject-name": "Contact", "body": body}},
    )
    payload = salesforce._mcp_text_payload(result) or {}
    if isinstance(payload, list) and payload:
        raise RuntimeError(f"create Contact failed: {payload}")
    if isinstance(payload, dict):
        rec_id = payload.get("id") or payload.get("Id")
        if rec_id:
            return str(rec_id)
    raise RuntimeError(f"create Contact returned no Id; payload: {payload}")


@router.post("/api/create-contact", response_model=CreateContactResponse)
async def create_contact(req: CreateContactRequest) -> CreateContactResponse:
    record = salesforce.get_record()
    if not record:
        raise HTTPException(
            status_code=503,
            detail="Salesforce is not connected. Open /connections and connect first.",
        )
    instance_url = record.get("instance_url")
    if not instance_url:
        raise HTTPException(status_code=503, detail="SF token has no instance_url; reconnect.")

    cfg = salesforce.SalesforceConfig.from_env()
    access = await salesforce.get_valid_access_token(cfg)

    existing = await _find_contact_by_name(
        cfg, access, req.first_name, req.last_name, req.account_id
    )
    if existing:
        contact_id = existing
        action = "reused"
    else:
        body: dict[str, Any] = {
            "FirstName": req.first_name,
            "LastName": req.last_name,
            "AccountId": req.account_id,
        }
        if req.role_hint:
            body["Title"] = req.role_hint
        if req.reason:
            body["Description"] = req.reason
        contact_id = await _create_contact(cfg, access, body)
        action = "created"

    url = f"{instance_url}/lightning/r/Contact/{contact_id}/view"
    return CreateContactResponse(
        id=contact_id,
        name=f"{req.first_name} {req.last_name}".strip(),
        title=req.role_hint,
        account_id=req.account_id,
        url=url,
        action=action,
    )
