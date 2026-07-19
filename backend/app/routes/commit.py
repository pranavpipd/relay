"""POST /api/commit — write approved wizard outputs to Salesforce via MCP.

Idempotent: re-running the wizard for the same meeting produces the same final
SF state. Each create-style write does a SOQL look-up first; matches are reused
(URL returned unchanged) instead of duplicated. This is what makes Monday's
practice runs safe.

Flow:
  1. Get a valid SF access token.
  2. Pass 1: opportunity_update / opportunity_create / contact_create.
     Newly-minted (or already-existing) Ids are recorded into a Name→Id map
     so Pass-2 Tasks can attach via WhatId / WhoId.
  3. Pass 2: action-item Tasks, resolving What/Who from the seed + Pass-1 map,
     deduped by (Subject, WhatId).
  4. Pass 3: approved email drafts rendered as Tasks, deduped by Subject.

Partial failures are captured in `message` rather than aborting the whole commit.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any, AsyncIterator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.integrations import salesforce
from app.schemas import CommitRequest

router = APIRouter()


def _sse(event: str, data: dict[str, Any]) -> bytes:
    """SSE frame builder (same shape as the one in /api/process)."""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


# Org-specific required custom fields on every new Opportunity come from
# SALESFORCE_OPP_CUSTOM_FIELDS via salesforce.opp_custom_fields() (empty on a
# clean org; some orgs require Start_Date__c / Duration_Weeks__c / etc.).


def _load_seed_lookups() -> dict[str, dict[str, str]]:
    """Map Name → Id, by sObject type, from the committed seed state."""
    seed_path = Path(__file__).resolve().parents[3] / "data" / "sf_seed_state.json"
    seed = json.loads(seed_path.read_text())
    accounts = {a["name"]: a["id"] for a in seed["accounts"].values()}
    contacts = {c["name"]: c["id"] for c in seed["contacts"].values()}
    opportunities = {o["name"]: o["id"] for o in seed["opportunities"].values()}
    return {"Account": accounts, "Contact": contacts, "Opportunity": opportunities}


def _lightning_url(instance_url: str, sobject: str, record_id: str) -> str:
    return f"{instance_url}/lightning/r/{sobject}/{record_id}/view"


def _esc(s: str) -> str:
    """SOQL string-literal escape — single quote + backslash."""
    return s.replace("\\", "\\\\").replace("'", "\\'")


async def _soql_first_id(
    cfg: salesforce.SalesforceConfig, access: str, soql: str
) -> str | None:
    res = await salesforce.mcp_soql(cfg, access, soql)
    rows = (res or {}).get("records") or []
    return rows[0].get("Id") if rows else None


async def _find_opportunity_by_name(
    cfg: salesforce.SalesforceConfig, access: str, name: str
) -> str | None:
    return await _soql_first_id(
        cfg, access,
        f"SELECT Id FROM Opportunity WHERE Name = '{_esc(name)}' ORDER BY CreatedDate ASC LIMIT 1",
    )


async def _find_contact_by_name(
    cfg: salesforce.SalesforceConfig,
    access: str,
    first: str,
    last: str,
    account_id: str,
) -> str | None:
    return await _soql_first_id(
        cfg, access,
        f"SELECT Id FROM Contact WHERE FirstName = '{_esc(first)}' AND LastName = '{_esc(last)}' "
        f"AND AccountId = '{_esc(account_id)}' ORDER BY CreatedDate ASC LIMIT 1",
    )


async def _find_task(
    cfg: salesforce.SalesforceConfig,
    access: str,
    subject: str,
    what_id: str | None,
) -> str | None:
    where = f"Subject = '{_esc(subject)}'"
    if what_id:
        where += f" AND WhatId = '{_esc(what_id)}'"
    else:
        where += " AND WhatId = null"
    where += " AND Status != 'Completed'"
    return await _soql_first_id(
        cfg, access, f"SELECT Id FROM Task WHERE {where} ORDER BY CreatedDate ASC LIMIT 1"
    )


async def _create_record(
    cfg: salesforce.SalesforceConfig,
    access: str,
    sobject: str,
    body: dict[str, Any],
) -> str:
    result = await salesforce.mcp_call(
        cfg,
        access,
        "tools/call",
        {"name": "createSobjectRecord", "arguments": {"sobject-name": sobject, "body": body}},
    )
    payload = salesforce._mcp_text_payload(result) or {}
    if isinstance(payload, list) and payload:
        raise RuntimeError(f"create {sobject} failed: {payload}")
    if isinstance(payload, dict):
        rec_id = payload.get("id") or payload.get("Id")
        if rec_id:
            return str(rec_id)
    raise RuntimeError(f"create {sobject} returned no Id; payload: {payload}")


async def _update_record(
    cfg: salesforce.SalesforceConfig,
    access: str,
    sobject: str,
    record_id: str,
    body: dict[str, Any],
) -> None:
    result = await salesforce.mcp_call(
        cfg,
        access,
        "tools/call",
        {
            "name": "updateSobjectRecord",
            "arguments": {"sobject-name": sobject, "id": record_id, "body": body},
        },
    )
    payload = salesforce._mcp_text_payload(result)
    if isinstance(payload, list) and payload:
        raise RuntimeError(f"update {sobject} {record_id} failed: {payload}")


async def _commit_stream(req: CommitRequest) -> AsyncIterator[bytes]:
    """Run the same 3-pass commit logic as before, but yield SSE events per
    record as we go so the frontend can render Lightning URLs in real time.

    Event types on the wire:
        record   {action, sobject, label, url?, error?}
            action in {"created", "reused", "updated", "failed"}.
            For successful records, url is the Lightning URL.
            For failures, error is the exception text and url is omitted.
        done     {ok, total_created, total_reused, total_updated, total_failed, message}
        error    {message}    — only for catastrophic setup errors
    """
    record = salesforce.get_record()
    if not record:
        yield _sse(
            "error",
            {
                "message": (
                    "Salesforce is not connected. Open /connections in the UI and connect first."
                )
            },
        )
        return
    instance_url = record.get("instance_url")
    if not instance_url:
        yield _sse(
            "error",
            {"message": "Salesforce token has no instance_url; reconnect."},
        )
        return

    cfg = salesforce.SalesforceConfig.from_env()
    access = await salesforce.get_valid_access_token(cfg)

    lookups = _load_seed_lookups()

    # Augment lookups with the user-confirmed entity_map. The analysis was
    # fired BEFORE the user confirmed entities (parallel mode), so SF writes
    # reference records by NAME — we need the name→Id mapping here to resolve
    # them. Keys both transcript_name (model often uses these) and sf_name.
    fallback_account_id: str | None = None
    if req.entity_map is not None:
        em = req.entity_map
        fallback_account_id = em.account.sf_id
        lookups["Account"][em.account.sf_name] = em.account.sf_id
        for c in em.contacts:
            lookups["Contact"][c.sf_name] = c.sf_id
            lookups["Contact"][c.transcript_name] = c.sf_id
        if em.primary_opportunity:
            lookups["Opportunity"][em.primary_opportunity.sf_name] = (
                em.primary_opportunity.sf_id
            )

    # Pre-load every open Opportunity under the chosen Account into the
    # lookup map. Without this, the agent's short opportunity references
    # ("Freight RFP") fail to resolve when the user didn't pick a primary
    # opp on Confirm. We register the full name as it appears in SF AND
    # the trailing portion after the demo prefix separator so transcript-
    # style references match. Best-effort; soft-fail.
    if fallback_account_id:
        try:
            opp_res = await salesforce.mcp_soql(
                cfg,
                access,
                f"SELECT Id, Name FROM Opportunity WHERE AccountId = '{_esc(fallback_account_id)}' "
                f"AND IsClosed = false ORDER BY CreatedDate DESC LIMIT 100",
            )
            for r in (opp_res or {}).get("records") or []:
                if not isinstance(r, dict):
                    continue
                opp_name = r.get("Name")
                opp_id = r.get("Id")
                if not (opp_name and opp_id):
                    continue
                lookups["Opportunity"].setdefault(opp_name, opp_id)
                # Strip common demo-prefix separators ("TEST-X — Freight RFP"
                # → "Freight RFP"). The agent typically emits the trailing
                # portion as written in the transcript.
                for sep in (" — ", " – ", " - ", " — ", ": "):
                    if sep in opp_name:
                        tail = opp_name.split(sep)[-1].strip()
                        if tail:
                            lookups["Opportunity"].setdefault(tail, opp_id)
                        break
        except Exception:
            # Non-fatal: original lookups still work for primary_opp + seed names.
            pass

    counts = {"created": 0, "reused": 0, "updated": 0, "failed": 0}
    urls: list[str] = []
    first_error: str | None = None
    today = date.today()
    default_close = (today + timedelta(days=90)).isoformat()

    def _resolve_account_id(name_or_id: str) -> str | None:
        """Resolve a placeholder account_id (likely a NAME or 'PENDING') to a
        real SF Account Id. Falls back to the user-confirmed account."""
        if name_or_id and name_or_id.startswith("001") and len(name_or_id) >= 15:
            return name_or_id  # already a valid-looking SF Id
        if name_or_id and name_or_id in lookups["Account"]:
            return lookups["Account"][name_or_id]
        return fallback_account_id

    def _resolve_opportunity_id(name_or_id: str, fallback_name: str | None) -> str | None:
        """Resolve a placeholder opportunity_id (likely a NAME) to a real SF Id."""
        if name_or_id and name_or_id.startswith("006") and len(name_or_id) >= 15:
            return name_or_id
        if name_or_id and name_or_id in lookups["Opportunity"]:
            return lookups["Opportunity"][name_or_id]
        if fallback_name and fallback_name in lookups["Opportunity"]:
            return lookups["Opportunity"][fallback_name]
        # Case-insensitive substring fallback. Catches "freight rfp" vs
        # "TEST-Dunder Mifflin — Freight RFP", or any reasonable rewording.
        for candidate in (name_or_id, fallback_name):
            if not candidate or not candidate.strip():
                continue
            cand = candidate.strip().lower()
            best: tuple[int, str] | None = None
            for key, val in lookups["Opportunity"].items():
                k = key.lower()
                if cand == k or cand in k or k in cand:
                    # Prefer the longer match (less ambiguous).
                    score = len(k) if cand in k else len(cand)
                    if best is None or score > best[0]:
                        best = (score, val)
            if best is not None:
                return best[1]
        return None

    def _emit(action: str, sobject: str, label: str, url: str | None = None, error: str | None = None):
        counts[action if action in counts else "failed"] += 1
        if url:
            urls.append(url)
        return _sse(
            "record",
            {
                "action": action,
                "sobject": sobject,
                "label": label,
                "url": url,
                "error": error,
            },
        )

    # --- Pass 1: opportunity_update / opportunity_create / contact_create ----
    for w in req.approved_salesforce_writes:
        try:
            if w.type == "opportunity_update":
                opp_id = _resolve_opportunity_id(w.opportunity_id, w.opportunity_name)
                if not opp_id:
                    raise RuntimeError(
                        f"Could not resolve opportunity_update target — neither "
                        f"opportunity_id={w.opportunity_id!r} nor opportunity_name="
                        f"{w.opportunity_name!r} matched a real SF Opportunity."
                    )
                await _update_record(
                    cfg, access, "Opportunity", opp_id, dict(w.fields_to_update)
                )
                url = _lightning_url(instance_url, "Opportunity", opp_id)
                yield _emit("updated", "Opportunity", w.opportunity_name, url=url)

            elif w.type == "opportunity_create":
                existing = await _find_opportunity_by_name(cfg, access, w.name)
                if existing:
                    opp_id = existing
                    action = "reused"
                else:
                    account_id = _resolve_account_id(w.account_id)
                    if not account_id:
                        raise RuntimeError(
                            f"Could not resolve opportunity_create account — "
                            f"account_id={w.account_id!r} is not a valid SF Id and "
                            f"no entity_map fallback is available."
                        )
                    body: dict[str, Any] = {
                        "Name": w.name,
                        "AccountId": account_id,
                        "StageName": w.stage,
                        "CloseDate": default_close,
                        "Description": w.reason,
                        **salesforce.opp_custom_fields(),
                    }
                    if w.projected_savings is not None:
                        body["Amount"] = w.projected_savings
                    opp_id = await _create_record(cfg, access, "Opportunity", body)
                    action = "created"
                lookups["Opportunity"][w.name] = opp_id
                url = _lightning_url(instance_url, "Opportunity", opp_id)
                yield _emit(action, "Opportunity", w.name, url=url)

            elif w.type == "contact_create":
                account_id = _resolve_account_id(w.account_id)
                if not account_id:
                    raise RuntimeError(
                        f"Could not resolve contact_create account — "
                        f"account_id={w.account_id!r} is not a valid SF Id and "
                        f"no entity_map fallback is available."
                    )
                existing = await _find_contact_by_name(
                    cfg, access, w.first_name, w.last_name, account_id
                )
                full_name = f"{w.first_name} {w.last_name}"
                if existing:
                    contact_id = existing
                    action = "reused"
                else:
                    body = {
                        "FirstName": w.first_name,
                        "LastName": w.last_name,
                        "AccountId": account_id,
                        "Title": w.role_hint,
                        "Description": w.reason,
                    }
                    contact_id = await _create_record(cfg, access, "Contact", body)
                    action = "created"
                lookups["Contact"][full_name] = contact_id
                url = _lightning_url(instance_url, "Contact", contact_id)
                yield _emit(action, "Contact", full_name, url=url)

        except Exception as e:  # noqa: BLE001 — surface to the client
            err_text = f"{type(e).__name__}: {e}"
            if first_error is None:
                first_error = err_text
            label = getattr(w, "name", None) or getattr(w, "opportunity_name", None) or w.type
            yield _emit("failed", w.type, str(label), error=err_text)

    # --- Pass 2: Task writes (need What/Who from Pass 1) --------------------
    for w in req.approved_salesforce_writes:
        if w.type != "task":
            continue
        try:
            what_id = (
                lookups["Opportunity"].get(w.opportunity_match)
                if w.opportunity_match
                else None
            )
            who_id = (
                lookups["Contact"].get(w.contact_match) if w.contact_match else None
            )
            existing = await _find_task(cfg, access, w.subject, what_id)
            if existing:
                task_id = existing
                action = "reused"
            else:
                body = {
                    "Subject": w.subject,
                    "Description": w.description,
                    "Priority": w.priority,
                    "Status": "Not Started",
                }
                if w.due_date:
                    body["ActivityDate"] = w.due_date
                if what_id:
                    body["WhatId"] = what_id
                if who_id:
                    body["WhoId"] = who_id
                task_id = await _create_record(cfg, access, "Task", body)
                action = "created"
            url = _lightning_url(instance_url, "Task", task_id)
            yield _emit(action, "Task", w.subject, url=url)
        except Exception as e:  # noqa: BLE001
            err_text = f"{type(e).__name__}: {e}"
            if first_error is None:
                first_error = err_text
            yield _emit("failed", "Task", w.subject, error=err_text)

    # --- Pass 3: Approved emails → Tasks ------------------------------------
    for em in req.approved_emails:
        subject = f"Email draft ({em.direction}): {em.subject}"
        try:
            existing = await _find_task(cfg, access, subject, what_id=None)
            if existing:
                task_id = existing
                action = "reused"
            else:
                body = {
                    "Subject": subject,
                    "Description": f"To: {em.to}\nTone: {em.tone}\n\n{em.body}",
                    "Priority": "High" if em.direction == "internal" else "Normal",
                    "Status": "Not Started",
                    "ActivityDate": today.isoformat(),
                }
                task_id = await _create_record(cfg, access, "Task", body)
                action = "created"
            url = _lightning_url(instance_url, "Task", task_id)
            yield _emit(action, "Task", subject, url=url)
        except Exception as e:  # noqa: BLE001
            err_text = f"{type(e).__name__}: {e}"
            if first_error is None:
                first_error = err_text
            yield _emit("failed", "Task", subject, error=err_text)

    # --- Final summary ------------------------------------------------------
    user = record.get("user") or {}
    org_label = (
        user.get("username")
        or user.get("display_name")
        or instance_url.replace("https://", "")
    )
    total_written = counts["created"] + counts["reused"] + counts["updated"]
    if counts["failed"]:
        message = (
            f"Committed {total_written} records to {org_label} "
            f"({counts['reused']} reused, {counts['failed']} failed). "
            f"First error: {first_error}"
        )
    elif counts["reused"]:
        message = (
            f"Committed {total_written} records to {org_label} "
            f"({counts['reused']} already existed and were reused — safe to re-run)."
        )
    else:
        message = f"Committed {total_written} records to {org_label}."

    yield _sse(
        "done",
        {
            "ok": counts["failed"] == 0,
            "total_created": counts["created"],
            "total_reused": counts["reused"],
            "total_updated": counts["updated"],
            "total_failed": counts["failed"],
            "message": message,
            "salesforce_record_urls": urls,  # convenience — same list, in order
        },
    )


@router.post("/api/commit")
async def commit(req: CommitRequest) -> StreamingResponse:
    return StreamingResponse(
        _commit_stream(req),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
