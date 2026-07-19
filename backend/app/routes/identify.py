"""POST /api/identify-entities — pass-1 agent + SF search.

Reads a transcript, identifies the portco + participants via a fast Claude
call (no thinking), then searches Salesforce for candidate Account matches.
For each candidate Account, also pre-fetches the Contacts under it so the
frontend can rank participant matches client-side after the user picks an
Account on the Confirm Participants screen.

Response shape (see `app.schemas.IdentifyEntitiesResponse`):

    {
      "portco_guess": str,
      "account_candidates": [
        { "id", "name", "industry", "contacts": [{id, name, title, ...}] }
      ],
      "participants": [
        { "transcript_name", "role_hint", "evidence" }
      ]
    }

There is no `?canned=1` fallback here — same policy as `/api/process`.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException

from app.agent.identify import identify_entities
from app.integrations.salesforce import (
    SalesforceConfig,
    get_account_by_id,
    get_valid_access_token,
    list_contacts_under_account,
    list_open_opportunities_under_account,
    search_accounts,
    search_contacts_global,
)
from pydantic import BaseModel

from app.schemas import (
    AccountCandidate,
    ContactCandidate,
    ExtractedParticipant,
    IdentifyEntitiesRequest,
    IdentifyEntitiesResponse,
    OpportunityCandidate,
    ParticipantMatch,
)


async def _build_account_candidate(
    cfg: SalesforceConfig, access: str, cand: dict
) -> AccountCandidate:
    """Hydrate a raw Account row into an AccountCandidate with prefetched
    Contacts AND open Opportunities under it. Used by both the auto-identify
    path and the freeform search path.

    The two SF MCP fetches (contacts, opps) are FULLY INDEPENDENT — there's
    no data dependency between them. Fire them concurrently with
    asyncio.gather so we wait once for the longer of the two instead of
    sequentially. Cuts per-candidate latency roughly in half on the live
    Salesforce MCP.

    (NB: a single SOQL parent-to-child subquery was attempted to collapse
    these into one MCP roundtrip — the Salesforce MCP rejects relationship
    subqueries; reverting to two parallel flat queries is the safe path.)"""
    contacts_raw, opps_raw = await asyncio.gather(
        list_contacts_under_account(cfg, access, cand["id"], limit=100),
        list_open_opportunities_under_account(cfg, access, cand["id"], limit=50),
    )
    contacts = [
        ContactCandidate(
            id=c["id"],
            name=c["name"],
            title=c.get("title"),
            account_id=c.get("account_id"),
            account_name=c.get("account_name"),
        )
        for c in contacts_raw
        if c.get("id")
    ]
    open_opportunities = [
        OpportunityCandidate(
            id=o["id"],
            name=o["name"],
            stage=o.get("stage"),
            amount=o.get("amount"),
            close_date=o.get("close_date"),
        )
        for o in opps_raw
        if o.get("id")
    ]
    return AccountCandidate(
        id=cand["id"],
        name=cand["name"],
        industry=cand.get("industry"),
        contacts=contacts,
        open_opportunities=open_opportunities,
    )


class SearchAccountsRequest(BaseModel):
    """Free-text search request from the Confirm Participants UI when the
    agent didn't auto-identify a portco (or surfaced 0 matches) and the user
    wants to pick an account manually."""

    name: str


class SearchAccountsResponse(BaseModel):
    candidates: list[AccountCandidate]


class SearchContactsRequest(BaseModel):
    """Global Contact search across all SF Accounts. Triggered from the
    Confirm Participants screen when the per-Account ranking surfaces the
    wrong person (e.g. two 'Rick Camino's at different accounts in the org)."""

    name: str


class SearchContactsResponse(BaseModel):
    """Each candidate carries its Account context so the UI can render
    'Rick Camino · Champlain Capital' alongside 'Rick Camino · Colonial Pipeline Co'."""

    candidates: list[ContactCandidate]


router = APIRouter()


@router.post("/api/identify-entities", response_model=IdentifyEntitiesResponse)
async def identify_entities_route(req: IdentifyEntitiesRequest) -> IdentifyEntitiesResponse:
    if not req.transcript or not req.transcript.strip():
        raise HTTPException(status_code=400, detail="Empty transcript.")

    # Pass-1: who is in this transcript?
    try:
        extracted = await identify_entities(req.transcript)
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=f"Identifier failed: {e}") from e

    portco_guess: str = extracted.get("portco_name") or ""
    raw_participants = extracted.get("participants") or []

    participants: list[ExtractedParticipant] = [
        ExtractedParticipant(
            transcript_name=p.get("transcript_name") or "",
            role_hint=p.get("role_hint"),
            evidence=p.get("evidence"),
        )
        for p in raw_participants
        if p.get("transcript_name")
    ]

    # SF search — find candidate Accounts. If the model didn't name a portco,
    # we return zero candidates and let the user pick from scratch (the UI can
    # offer a freeform search field later; for now an empty list is fine).
    cfg = SalesforceConfig.from_env()
    access = await get_valid_access_token(cfg)

    account_candidates_raw: list[dict] = []
    if portco_guess.strip():
        account_candidates_raw = await search_accounts(cfg, access, portco_guess, limit=5)

    # For each candidate Account, pre-fetch its Contacts + open Opportunities
    # so the frontend can rank participants AND let the user optionally pick a
    # primary Opportunity without any extra round-trips. Candidates are
    # independent — fire their hydration tasks concurrently.
    account_candidates: list[AccountCandidate] = list(
        await asyncio.gather(
            *(
                _build_account_candidate(cfg, access, cand)
                for cand in account_candidates_raw
            )
        )
    )

    # Participants are returned without per-participant candidate lists — the
    # frontend ranks each participant's name against the picked account's
    # contacts client-side. This avoids a second round-trip after account
    # selection.
    participant_matches = [
        ParticipantMatch(participant=p, candidates=[]) for p in participants
    ]

    return IdentifyEntitiesResponse(
        portco_guess=portco_guess,
        account_candidates=account_candidates,
        participants=participant_matches,
    )


@router.post("/api/search-accounts", response_model=SearchAccountsResponse)
async def search_accounts_route(req: SearchAccountsRequest) -> SearchAccountsResponse:
    """Free-text Salesforce Account search.

    Used by the Confirm Participants screen when the pass-1 agent didn't
    identify a portco (or returned a name with no SF matches) and the user
    wants to manually pick the right Account.

    Same return shape as `account_candidates` on `/api/identify-entities`:
    each candidate carries its prefetched Contacts so the participant-match
    ranking can still happen client-side after the user picks.
    """
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Empty search term.")

    cfg = SalesforceConfig.from_env()
    access = await get_valid_access_token(cfg)
    accounts_raw = await search_accounts(cfg, access, name, limit=5)

    candidates: list[AccountCandidate] = list(
        await asyncio.gather(
            *(_build_account_candidate(cfg, access, cand) for cand in accounts_raw)
        )
    )

    return SearchAccountsResponse(candidates=candidates)


@router.post("/api/search-contacts", response_model=SearchContactsResponse)
async def search_contacts_route(req: SearchContactsRequest) -> SearchContactsResponse:
    """Global Contact search across all SF Accounts.

    Used by the Confirm Participants UI when the per-Account contact ranking
    doesn't surface the right person — typically because the participant is
    actually at a different Account than the one auto-picked. Returns up to
    10 candidates, each with its Account context, ordered by recency.
    """
    name = (req.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Empty search term.")
    cfg = SalesforceConfig.from_env()
    access = await get_valid_access_token(cfg)
    rows = await search_contacts_global(cfg, access, name, limit=10)
    return SearchContactsResponse(
        candidates=[
            ContactCandidate(
                id=r["id"],
                name=r["name"],
                title=r.get("title"),
                account_id=r.get("account_id"),
                account_name=r.get("account_name"),
            )
            for r in rows
            if r.get("id")
        ]
    )


class AccountFullRequest(BaseModel):
    """Lookup a single SF Account by Id and return its full AccountCandidate
    (prefetched Contacts + open Opportunities). Used by the Confirm Participants
    UI when the user picks a Contact at a different Account than the currently
    selected one — we need to populate that Account's full context so opp
    selection, participant ranking, etc. all work."""

    account_id: str


class AccountFullResponse(BaseModel):
    account: AccountCandidate | None


@router.post("/api/account-full", response_model=AccountFullResponse)
async def account_full_route(req: AccountFullRequest) -> AccountFullResponse:
    if not req.account_id.strip():
        raise HTTPException(status_code=400, detail="Empty account_id.")
    cfg = SalesforceConfig.from_env()
    access = await get_valid_access_token(cfg)
    base = await get_account_by_id(cfg, access, req.account_id.strip())
    if not base:
        return AccountFullResponse(account=None)
    candidate = await _build_account_candidate(cfg, access, base)
    return AccountFullResponse(account=candidate)
