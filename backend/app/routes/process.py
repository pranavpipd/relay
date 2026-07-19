"""POST /api/process — stream the agent's reasoning + final ProcessResponse.

Returns Server-Sent Events. Frontend reads via fetch + ReadableStream.

Events on the wire (`event: <name>\\ndata: <json>\\n\\n`):
    reasoning  — incremental output_text delta. Render in the live panel.
    status     — short status label (used when the retry path engages).
    done       — single event carrying the full ProcessResponse JSON.
    error      — fatal; abort and surface the message.

Two modes, picked by whether the caller has a confirmed entity_map yet:

1. **Speculative / no-entity_map mode** (`entity_map is None`) — the path
   the live demo uses. Fired at T=0 the moment the user picks a transcript,
   in parallel with /api/identify-entities. The agent doesn't know SF Ids
   yet, so it emits salesforce_writes that reference records by NAME
   (e.g. opportunity_id="Freight RFP"). Commit later resolves names → Ids.

2. **Grounded mode** (`entity_map` present) — kept for completeness and
   for callers that want the agent to produce SF-Id-grounded output. We
   query SF live for open Opportunities under the picked Account and
   feed an authoritative context block to the agent.
"""

from __future__ import annotations

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.agent.extract import (
    render_sf_context,
    render_sf_context_placeholder,
    stream_extract,
)
from app.integrations.salesforce import (
    SalesforceConfig,
    get_valid_access_token,
    list_open_opportunities_under_account,
)
from app.schemas import ProcessRequest

router = APIRouter()


def _sse(event: str, payload: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


async def _error_stream(message: str):
    yield _sse("error", {"message": message})


@router.post("/api/process")
async def process(req: ProcessRequest) -> StreamingResponse:
    headers = {
        # Disable proxy buffering so the audience sees tokens as they arrive.
        "Cache-Control": "no-cache, no-transform",
        "X-Accel-Buffering": "no",
        "Connection": "keep-alive",
    }

    # No entity_map → speculative run fired at T=0 alongside identify.
    # Use a placeholder SF context that tells the agent to reference SF
    # records by NAME (not Id); commit.py resolves names → Ids later.
    if req.entity_map is None:
        return StreamingResponse(
            stream_extract(
                req.transcript,
                sf_context=render_sf_context_placeholder(),
                effort=req.effort,
            ),
            media_type="text/event-stream",
            headers=headers,
        )

    # Grounded mode. The live demo doesn't currently hit this path (the
    # frontend fires analysis with entity_map=null at T=0), but it remains
    # available for API consumers that want SF-Id-grounded SF writes.
    try:
        cfg = SalesforceConfig.from_env()
        access = await get_valid_access_token(cfg)
        opps = await list_open_opportunities_under_account(
            cfg, access, req.entity_map.account.sf_id
        )
    except Exception as e:  # noqa: BLE001 — surface to the client
        return StreamingResponse(
            _error_stream(f"Salesforce lookup failed: {type(e).__name__}: {e}"),
            media_type="text/event-stream",
            headers=headers,
        )

    sf_context = render_sf_context(
        account={
            "sf_id": req.entity_map.account.sf_id,
            "sf_name": req.entity_map.account.sf_name,
        },
        contacts=[c.model_dump() for c in req.entity_map.contacts],
        open_opportunities=opps,
        contacts_to_create=[c.model_dump() for c in req.entity_map.contacts_to_create],
        primary_opportunity=(
            req.entity_map.primary_opportunity.model_dump()
            if req.entity_map.primary_opportunity
            else None
        ),
    )

    return StreamingResponse(
        stream_extract(
            req.transcript,
            sf_context=sf_context,
            effort=req.effort,
        ),
        media_type="text/event-stream",
        headers=headers,
    )
