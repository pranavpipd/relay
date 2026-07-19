"""The Relay extraction agent (Foundry edition).

Streams reasoning + structured output from Claude via Azure AI Foundry's
Responses API. Drops into `/api/process`.

Surface (unchanged from the Bedrock era — the frontend SSE handler stays put):
    async for event in stream_extract(transcript, sf_context=...): yield event
    # yields pre-formatted SSE bytes:
    #   event: reasoning  → {"text": "..."}
    #   event: status     → {"step": "..."}
    #   event: done       → the full ProcessResponse JSON
    #   event: error      → {"message": "..."}

Why Foundry doesn't surface Anthropic-native thinking blocks:
    The Responses API on Foundry rejects both `reasoning.effort` and
    Anthropic's `thinking` parameter for the deployed Claude model. There
    is no flag that surfaces extended thinking deltas.

Workaround — "text-as-CoT":
    We instruct the model to FIRST write its step-by-step analysis as
    plain text, THEN call the `submit_extraction` tool. With
    `tool_choice="auto"` the model honours this and we get streaming
    `response.output_text.delta` events containing the analysis — which
    the agent layer republishes as `reasoning` SSE events. Probe-confirmed:
    a small transcript yields 1000+ chars of plain-text CoT before the tool
    call. Visually equivalent to the Bedrock reasoning panel.

Effort selector mapping (quick/balanced/deep):
    Without extended thinking we can't dial a token budget; instead we
    control CoT verbosity via prompt + `max_output_tokens`. Quick is
    terse, deep asks the model to enumerate procurement signals in depth.

Retry path:
    If the model emits text but skips the tool call (rare with the
    prompt instruction), retry once with `tool_choice` forced to
    `submit_extraction` (no text-as-CoT, just the tool) — guaranteed
    output, ~2-3s, no streaming.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import Any, AsyncIterator

from app.integrations.foundry import FoundryConfig, describe_config

# Foundry caps differ from Bedrock; keep our budget conservative.
MAX_OUTPUT_TOKENS = int(os.environ.get("RELAY_MAX_TOKENS", "16000"))

# Pre-registered Foundry agent used purely for portal-visible tracing.
# Live extraction runs through the direct Responses API (Path 1) for
# streaming UX; the shadow call below fires after `done` to populate
# Foundry → Agents → Relay-Extract-Agent → Traces.
EXTRACT_AGENT_NAME = "Relay-Extract-Agent"

# Hold refs to fire-and-forget tasks so the asyncio scheduler doesn't
# garbage-collect them mid-execution (see asyncio.create_task() docs).
_background_tasks: set[asyncio.Task] = set()

_PROMPT_PATH = Path(__file__).resolve().parents[3] / "prompts" / "extract.md"


# ---------------------------------------------------------------------------
# Output schema — same JSON Schema as before, fed to the tool's `parameters`
# field on the OpenAI Responses API. `oneOf`, `const`, and
# `additionalProperties` all work on Foundry's deployed Claude.
# ---------------------------------------------------------------------------

_SIGNIFICANCE = {"type": "string", "enum": ["high", "medium", "low"]}

_OPP_UPDATE_FIELDS = {
    "type": "object",
    "description": (
        "Standard Opportunity fields to overwrite. Only include fields you want "
        "to change. your org may not have the custom fields from the original "
        "design (Initiative_Status__c, Blocker__c, etc.) — use Description to "
        "capture blockers and rationale."
    ),
    "properties": {
        "StageName": {
            "type": "string",
            "description": "One of: Prospecting, Qualification, Needs Analysis, Value Proposition, Id. Decision Makers, Perception Analysis, Proposal/Price Quote, Negotiation/Review, Closed Won, Closed Lost.",
        },
        "CloseDate": {"type": "string", "description": "ISO date (YYYY-MM-DD)."},
        "Amount": {"type": "number", "description": "Dollar amount."},
        "Description": {"type": "string"},
    },
    "additionalProperties": False,
}

PROCESS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["meeting_summary", "action_items", "salesforce_writes", "email_drafts"],
    "properties": {
        "meeting_summary": {
            "type": "object",
            "additionalProperties": False,
            "required": ["headline", "bullets"],
            "properties": {
                "headline": {"type": "string"},
                "bullets": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["text", "significance"],
                        "properties": {
                            "text": {"type": "string"},
                            "significance": _SIGNIFICANCE,
                        },
                    },
                },
            },
        },
        "action_items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "description", "significance", "significance_reason", "owner"],
                "properties": {
                    "id": {"type": "string", "description": "Stable id, e.g. ai-1, ai-2..."},
                    "description": {"type": "string"},
                    "significance": _SIGNIFICANCE,
                    "significance_reason": {"type": "string"},
                    "owner": {"type": "string"},
                    "due_date_hint": {"type": ["string", "null"]},
                },
            },
        },
        "salesforce_writes": {
            "type": "array",
            "items": {
                "oneOf": [
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "id", "subject", "description", "priority", "owner_role"],
                        "properties": {
                            "type": {"const": "task"},
                            "id": {"type": "string"},
                            "subject": {"type": "string"},
                            "description": {"type": "string"},
                            "priority": {"type": "string", "enum": ["High", "Normal", "Low"]},
                            "due_date": {"type": ["string", "null"], "description": "ISO date or null."},
                            "owner_role": {"type": "string"},
                            "opportunity_match": {
                                "type": ["string", "null"],
                                "description": "Exact Name of the matching Opportunity (from the SF context — must literally match), or the Name of a new Opportunity created in this same response. Null if no match.",
                            },
                            "contact_match": {
                                "type": ["string", "null"],
                                "description": "Exact Name of the matching Contact (FirstName + ' ' + LastName, e.g. 'TEST-Stanley Hudson').",
                            },
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "id", "opportunity_id", "opportunity_name", "fields_to_update", "reason"],
                        "properties": {
                            "type": {"const": "opportunity_update"},
                            "id": {"type": "string"},
                            "opportunity_id": {
                                "type": "string",
                                "description": "The Salesforce Id (006...) of the Opportunity to update. MUST come from the SF context block — do not invent.",
                            },
                            "opportunity_name": {"type": "string"},
                            "fields_to_update": _OPP_UPDATE_FIELDS,
                            "reason": {"type": "string"},
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "id", "account_id", "account_name", "name", "stage", "category", "initiative_type", "reason"],
                        "properties": {
                            "type": {"const": "opportunity_create"},
                            "id": {"type": "string"},
                            "account_id": {
                                "type": "string",
                                "description": "Account Id (001...) from the SF context. Typically the hero account TEST-Dunder Mifflin.",
                            },
                            "account_name": {"type": "string"},
                            "name": {"type": "string", "description": "Prefix with 'TEST-' to match the demo cleanup pattern."},
                            "stage": {"type": "string", "description": "Use 'Prospecting' for newly-scoped initiatives."},
                            "category": {"type": "string"},
                            "initiative_type": {"type": "string"},
                            "projected_savings": {"type": ["number", "null"]},
                            "reason": {"type": "string"},
                        },
                    },
                    {
                        "type": "object",
                        "additionalProperties": False,
                        "required": ["type", "id", "account_id", "account_name", "first_name", "last_name", "role_hint", "reason"],
                        "properties": {
                            "type": {"const": "contact_create"},
                            "id": {"type": "string"},
                            "account_id": {"type": "string"},
                            "account_name": {"type": "string"},
                            "first_name": {"type": "string", "description": "Prefix with 'TEST-' for demo cleanup (e.g. 'TEST-Andy')."},
                            "last_name": {"type": "string"},
                            "role_hint": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                    },
                ]
            },
        },
        "email_drafts": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "to", "subject", "body", "tone", "direction"],
                "properties": {
                    "id": {"type": "string"},
                    "to": {"type": "string"},
                    "subject": {"type": "string"},
                    "body": {"type": "string"},
                    "tone": {"type": "string", "enum": ["warm-professional", "concise-internal"]},
                    "direction": {"type": "string", "enum": ["external", "internal"]},
                },
            },
        },
    },
}


# ---------------------------------------------------------------------------
# Persona + SF context assembly. Unchanged shape — Foundry Responses API
# accepts `instructions` as a flat string, so we just concatenate.
# ---------------------------------------------------------------------------

def _load_persona_prompt() -> str:
    raw = _PROMPT_PATH.read_text()
    marker = "## SYSTEM PROMPT"
    if marker in raw:
        raw = raw.split(marker, 1)[1].strip()
    return raw


def render_sf_context(
    account: dict[str, str],
    contacts: list[dict[str, Any]],
    open_opportunities: list[dict[str, Any]],
    contacts_to_create: list[dict[str, Any]] | None = None,
    primary_opportunity: dict[str, str] | None = None,
) -> str:
    """Render a model-friendly SF context block from a user-confirmed entity_map."""
    lines: list[str] = ["# Salesforce context (live records — user-confirmed)\n"]

    lines.append("## Account (single picked portco — only this account is in scope)")
    lines.append(f"- {account['sf_name']}  id={account['sf_id']}")

    lines.append("\n## Contacts (user-confirmed mappings from transcript → SF)")
    if contacts:
        for c in contacts:
            title = c.get("sf_title") or "—"
            lines.append(
                f"- '{c['transcript_name']}' in transcript → {c['sf_name']}  "
                f"id={c['sf_id']}  title={title}"
            )
    else:
        lines.append("- (none confirmed — the user did not map any transcript names to existing contacts)")

    create_list = contacts_to_create or []
    lines.append("\n## Participants to add as NEW Contacts (user explicitly confirmed)")
    if create_list:
        for c in create_list:
            role = c.get("role_hint") or "—"
            lines.append(f"- '{c['transcript_name']}' (role hint: {role})")
        lines.append(
            "DO NOT attempt to match these people to existing Contacts — the user has "
            "explicitly confirmed they should be created as NEW Contacts under the picked "
            "Account. Emit a `contact_create` for each, with a sensible first_name/last_name "
            "split from the transcript_name (prefix the first name with 'TEST-' to match the "
            "demo cleanup pattern)."
        )
    else:
        lines.append("- (none — user did not mark anyone as 'create new contact')")

    lines.append("\n## Open Opportunities under this account")
    if open_opportunities:
        for o in open_opportunities:
            amt = o.get("amount")
            amt_s = f"${amt:,.0f}" if amt else "no Amount"
            lines.append(f"- {o['name']}  id={o['id']}  stage={o.get('stage', '?')}  amount={amt_s}")
    else:
        lines.append("- (none — every initiative discussed will be an opportunity_create)")

    if primary_opportunity and primary_opportunity.get("sf_id"):
        lines.append("\n## Primary opportunity (user confirmed this call is specifically about):")
        lines.append(
            f"- {primary_opportunity['sf_name']}  id={primary_opportunity['sf_id']}"
        )
        lines.append(
            "Treat this as the meeting's primary Opportunity. Default `opportunity_match` "
            "on Tasks AND `opportunity_id` on opportunity_update writes to THIS Opportunity "
            "unless an action item is clearly about a different Opportunity in the list above."
        )

    lines.append(
        "\nWhen an action item maps to one of the listed Opportunities, emit an "
        "`opportunity_update`. When the call introduces a NEW initiative not in "
        "the list, emit an `opportunity_create` under the picked Account. For people "
        "in the user-confirmed Contacts list above, link tasks to them via "
        "`contact_match` and DO NOT emit a contact_create. For people in the "
        "'Participants to add as NEW Contacts' list above, emit a contact_create "
        "(one per person). For any OTHER named people in the transcript not in "
        "either list, use your judgment — typically Meridian-side people (the Meridian "
        "associate, Meridian MDs) shouldn't get contact_create, and portco-side "
        "people not already in the Confirmed list should. DO NOT invent Contact Ids. "
        "Tasks should reference the matching Opportunity Name verbatim in "
        "`opportunity_match` so they get linked as WhatId at commit time."
    )
    return "\n".join(lines)


def render_sf_context_placeholder() -> str:
    """SF context used when /api/process is called WITHOUT an entity_map.

    Fired at T=0 (the moment the user picks a transcript) in parallel with
    /api/identify-entities — we don't know what Salesforce records exist
    yet. Tell the agent to do the analysis but reference people and
    opportunities by their NAMES as they appear in the transcript. The
    commit step later resolves names → SF Ids using the user-confirmed
    entity_map.
    """
    return (
        "# Salesforce context — not yet available\n\n"
        "This run started before the user confirmed which SF Account / "
        "Contacts / Opportunities to link this meeting to. You do NOT have "
        "authoritative SF record Ids.\n\n"
        "Generate the full extraction, but for salesforce_writes use NAMES "
        "as they appear in the transcript — the commit step maps names to "
        "Ids using a separate entity_map.\n\n"
        "Rules:\n"
        "- task.opportunity_match / task.contact_match: NAME from transcript\n"
        "- opportunity_update.opportunity_id: use the opportunity NAME as a "
        "  placeholder (e.g. 'Freight RFP') — commit will resolve.\n"
        "- opportunity_update.opportunity_name: NAME from transcript\n"
        "- opportunity_create.account_id: leave as 'PENDING'; commit fills it.\n"
        "- opportunity_create.account_name: NAME from transcript\n"
        "- contact_create.account_id: leave as 'PENDING'; commit fills it.\n"
        "- contact_create.account_name: NAME from transcript\n"
        "- contact_create.first_name / last_name: split from the transcript "
        "  name. Prefix the first_name with 'TEST-' for demo cleanup.\n"
    )


def _build_instructions(sf_context: str) -> str:
    return f"{_load_persona_prompt()}\n\n{sf_context}"


# ---------------------------------------------------------------------------
# SSE helpers
# ---------------------------------------------------------------------------

def _sse(event: str, data: dict[str, Any]) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n".encode("utf-8")


# ---------------------------------------------------------------------------
# Effort knobs — without extended thinking we control CoT depth + token cap.
# ---------------------------------------------------------------------------

def _effort_params(effort: str) -> tuple[str, int]:
    """Return (cot_instruction, max_output_tokens) for the given effort label."""
    if effort == "deep":
        cot = (
            "Before calling the tool, write 15-20 sentences of careful analysis: "
            "identify every named participant and their role, surface the specific "
            "procurement initiatives discussed, name every blocker / risk / "
            "unstated assumption you can detect, and explicitly trace your "
            "rationale for each Salesforce write you plan to make. Be exhaustive."
        )
        return cot, MAX_OUTPUT_TOKENS
    if effort == "balanced":
        cot = (
            "Before calling the tool, write 8-10 sentences of analysis: identify "
            "the participants, summarise the procurement signal, name the primary "
            "blocker or next step, and briefly justify each Salesforce write."
        )
        return cot, min(MAX_OUTPUT_TOKENS, 12000)
    # quick (default)
    cot = (
        "Before calling the tool, write 3-5 sentences of analysis covering: who's "
        "on the call, what the central procurement signal is, and what the most "
        "important next step is. Keep it tight."
    )
    return cot, min(MAX_OUTPUT_TOKENS, 8000)


# ---------------------------------------------------------------------------
# Shadow trace — fire-and-forget Path 2 call to populate Foundry traces.
# ---------------------------------------------------------------------------

async def _shadow_trace_extract(transcript: str, sf_context: str) -> None:
    """Re-run the extraction through the registered Relay-Extract-Agent.

    Result is discarded — purpose is portal visibility only. Errors are
    logged and swallowed so the user-facing extraction is never affected.
    """
    try:
        cfg = FoundryConfig.from_env()
        client = cfg.build_async_client()
        user_msg = (
            f"{sf_context}\n\n---\n\n"
            "Below is the transcript. Analyze it briefly, then call submit_extraction.\n\n"
            "---\n\n"
            f"{transcript}"
        )
        conv = await client.conversations.create(
            items=[{"type": "message", "role": "user", "content": user_msg}],
        )
        await client.responses.create(
            conversation=conv.id,
            extra_body={
                "agent_reference": {
                    "name": EXTRACT_AGENT_NAME,
                    "type": "agent_reference",
                }
            },
            max_output_tokens=MAX_OUTPUT_TOKENS,
            stream=False,
        )
        print(
            f"[relay shadow trace] {EXTRACT_AGENT_NAME} conv={conv.id} ok",
            flush=True,
        )
    except Exception as e:
        print(
            f"[relay shadow trace] {EXTRACT_AGENT_NAME} failed: "
            f"{type(e).__name__}: {e}",
            flush=True,
        )


def _fire_shadow_trace(transcript: str, sf_context: str) -> None:
    """Schedule the shadow trace as a detached background task."""
    try:
        task = asyncio.create_task(_shadow_trace_extract(transcript, sf_context))
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)
    except RuntimeError:
        # No running loop — caller wasn't in async context. Demo path always is.
        pass


# ---------------------------------------------------------------------------
# Main streaming function
# ---------------------------------------------------------------------------

async def stream_extract(
    transcript: str,
    sf_context: str,
    effort: str = "quick",
) -> AsyncIterator[bytes]:
    """Run the agent and yield SSE bytes ready for the HTTP response.

    `sf_context` is rendered by the route — either a real grounded block
    (from a confirmed entity_map) or the placeholder for the speculative
    no-entity_map mode.
    """
    if not transcript or not transcript.strip():
        yield _sse("error", {"message": "Empty transcript."})
        return

    try:
        cfg = FoundryConfig.from_env()
    except RuntimeError as e:
        yield _sse("error", {"message": str(e)})
        return

    print(f"[relay agent] {describe_config(cfg)}", flush=True)

    cot_instruction, max_tokens = _effort_params(effort)
    instructions = _build_instructions(sf_context)

    tool_spec = {
        "type": "function",
        "name": "submit_extraction",
        "description": (
            "Submit the final structured extraction for this meeting. "
            "Call this exactly once AFTER writing your plain-text analysis."
        ),
        "parameters": PROCESS_SCHEMA,
    }

    user_msg = (
        f"{cot_instruction}\n\n"
        "Then call `submit_extraction` with the structured output — that "
        "tool call is required, the analysis text on its own is not sufficient.\n\n"
        "Below is the transcript of a Spend Management check-in call.\n\n"
        "---\n\n"
        f"{transcript}"
    )

    try:
        client = cfg.build_async_client()
    except RuntimeError as e:
        yield _sse("error", {"message": str(e)})
        return

    payload: dict[str, Any] | None = None
    final_args_buf: list[str] = []  # accumulate function_call_arguments.delta in case .done is sparse

    try:
        stream = await client.responses.create(
            model=cfg.model,
            instructions=instructions,
            input=[{"role": "user", "content": user_msg}],
            tools=[tool_spec],
            tool_choice="auto",
            max_output_tokens=max_tokens,
            stream=True,
        )

        async for event in stream:
            etype = getattr(event, "type", None)

            # Text-as-CoT → reasoning SSE event for the existing frontend.
            if etype == "response.output_text.delta":
                delta = getattr(event, "delta", "") or ""
                if delta:
                    yield _sse("reasoning", {"text": delta})

            # Accumulate the streamed JSON args as a backup.
            elif etype == "response.function_call_arguments.delta":
                delta = getattr(event, "delta", "") or ""
                if delta:
                    final_args_buf.append(delta)

            # Authoritative source for the final tool input.
            elif etype == "response.function_call_arguments.done":
                args = getattr(event, "arguments", None)
                if args:
                    try:
                        payload = json.loads(args)
                    except json.JSONDecodeError:
                        payload = None

            elif etype == "response.completed":
                # Backup: walk the final response.output for any function_call we missed.
                if payload is None:
                    resp = getattr(event, "response", None)
                    for item in (getattr(resp, "output", None) or []):
                        if getattr(item, "type", "") == "function_call" and getattr(item, "name", "") == "submit_extraction":
                            try:
                                payload = json.loads(item.arguments)
                            except Exception:
                                pass
                            break

        # Last-ditch: reconstruct from accumulated deltas.
        if payload is None and final_args_buf:
            try:
                payload = json.loads("".join(final_args_buf))
            except json.JSONDecodeError:
                payload = None

        # Retry path — forced tool_choice, no text-as-CoT, no streaming.
        if payload is None:
            yield _sse("status", {"step": "Reformatting extraction…"})
            retry_client = cfg.build_async_client()  # fresh client for fresh token if needed
            retry_resp = await retry_client.responses.create(
                model=cfg.model,
                instructions=instructions,
                input=[
                    {
                        "role": "user",
                        "content": (
                            "Respond ONLY by calling the `submit_extraction` tool — no prose, "
                            "no preamble. The transcript is below.\n\n---\n\n"
                            f"{transcript}"
                        ),
                    }
                ],
                tools=[tool_spec],
                tool_choice={"type": "function", "name": "submit_extraction"},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                stream=False,
            )
            for item in retry_resp.output or []:
                if getattr(item, "type", "") == "function_call" and getattr(item, "name", "") == "submit_extraction":
                    try:
                        payload = json.loads(item.arguments)
                    except Exception:
                        pass
                    break

        if payload is None:
            yield _sse(
                "error",
                {"message": "Model did not produce submit_extraction (initial + retry both missed)."},
            )
            return

        # Fire-and-forget Foundry trace so the run appears in
        # Relay-Extract-Agent → Traces. Detached so the user doesn't
        # wait for it; failures are swallowed.
        _fire_shadow_trace(transcript, sf_context)

        yield _sse("done", payload)

    except Exception as e:  # noqa: BLE001 — surface to the client
        yield _sse("error", {"message": f"{type(e).__name__}: {e}"})
