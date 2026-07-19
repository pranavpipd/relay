"""Pass-1 entity-extraction agent (Foundry — via agent_reference for tracing).

Calls the pre-registered `Relay-Identify-Agent` (see
`scripts/register_foundry_agents.py`) so every invocation appears in
Foundry → Agents → Relay-Identify-Agent → Traces.

How this differs from the direct-Responses-API path used by extract.py:
    - We call `responses.create(conversation=conv.id, extra_body={
          "agent_reference": {"name": "Relay-Identify-Agent", ...}})`
      instead of passing `tools` / `tool_choice` per-call.
    - Tool (`submit_entities`) and instructions are baked into the
      registered agent. The user message just contains the transcript.
    - Sub-second once warm. Forced tool_choice (baked into the agent)
      guarantees the model emits a tool call.
"""

from __future__ import annotations

import json
import os
from typing import Any

from app.integrations.foundry import FoundryConfig

MAX_OUTPUT_TOKENS = int(os.environ.get("RELAY_IDENTIFY_MAX_TOKENS", "2000"))
IDENTIFY_AGENT_NAME = "Relay-Identify-Agent"

IDENTIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["portco_name", "participants"],
    "properties": {
        "portco_name": {
            "type": "string",
            "description": (
                "The portfolio company under discussion in this call. Use the "
                "name as the speakers most commonly refer to it (drop suffixes "
                "like 'Inc.' / 'LLC' unless the speakers themselves use them). "
                "If the company is never named, return an empty string."
            ),
        },
        "participants": {
            "type": "array",
            "description": (
                "Every named person referenced in the transcript: speakers "
                "in the call AND people mentioned by name (e.g. an exec "
                "whose involvement is being requested). Include each person "
                "exactly once."
            ),
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["transcript_name"],
                "properties": {
                    "transcript_name": {
                        "type": "string",
                        "description": (
                            "Full name as it appears in the transcript "
                            "(prefer 'First Last' if both are mentioned; "
                            "use just the first or last name if that's all "
                            "the transcript gives you)."
                        ),
                    },
                    "role_hint": {
                        "type": ["string", "null"],
                        "description": (
                            "Their role/title as stated or strongly implied "
                            "(e.g. 'VP Procurement', 'CFO', 'Meridian MD'). Null "
                            "if the transcript doesn't say."
                        ),
                    },
                    "evidence": {
                        "type": ["string", "null"],
                        "description": (
                            "A short verbatim phrase from the transcript "
                            "(≤ 12 words) that mentions this person. Helps "
                            "the human confirm the match."
                        ),
                    },
                },
            },
        },
    },
}


# Source of truth for the agent's system instructions. Baked into the
# `Relay-Identify-Agent` definition by `scripts/register_foundry_agents.py`.
# Not used at call time (agent_reference rejects per-call instructions).
IDENTIFY_INSTRUCTIONS = (
    "You extract two things from a meeting transcript: the portfolio company "
    "being discussed, and every named person mentioned. You return the "
    "extraction by calling the `submit_entities` tool exactly once. Do not "
    "respond in prose. Do not analyze the meeting's content — only identify "
    "the entities. Treat every distinct human name as a separate participant; "
    "do not invent people who aren't named in the transcript. The portfolio "
    "company is the company whose procurement initiatives are being discussed "
    "(not PI Partners itself, which is the buyer-side firm running the call)."
)


async def identify_entities(transcript: str) -> dict[str, Any]:
    """Run the pass-1 agent and return the parsed entity extraction.

    Returns: {"portco_name": str,
              "participants": [{transcript_name, role_hint, evidence}]}

    We call `responses.create` DIRECTLY with `tools=[submit_entities]` +
    `tool_choice="required"` — bypassing the registered `agent_reference`
    path. Reason: Foundry's agent_reference flow has an internal multi-step
    tool loop ("agents" delegation) that has been intermittently failing
    with "No tool output found for function call …_agents". The direct-
    tools path is what `extract.py` already uses successfully and has no
    such middle layer to break.

    Trade-off: calls no longer appear under
    `Relay-Identify-Agent → Traces` in the portal (only the
    agent_reference path shows there). Acceptable cost for the demo —
    everything else is identical.
    """
    cfg = FoundryConfig.from_env()
    client = cfg.build_async_client()

    try:
        resp = await client.responses.create(
            model=cfg.model,
            input=[
                {
                    "role": "user",
                    "content": (
                        "Below is the transcript. Identify the portfolio "
                        "company and every named person, then call "
                        "`submit_entities`.\n\n---\n\n"
                        f"{transcript}"
                    ),
                }
            ],
            instructions=IDENTIFY_INSTRUCTIONS,
            tools=[
                {
                    "type": "function",
                    "name": "submit_entities",
                    "description": (
                        "Submit the extracted portfolio company name + "
                        "every named participant from the transcript."
                    ),
                    "parameters": IDENTIFY_SCHEMA,
                }
            ],
            tool_choice={"type": "function", "name": "submit_entities"},
            max_output_tokens=MAX_OUTPUT_TOKENS,
            stream=False,
        )
    except Exception as e:
        raise RuntimeError(
            f"Foundry identify call failed: {type(e).__name__}: {e}"
        ) from e

    for item in resp.output or []:
        if getattr(item, "type", "") == "function_call" and getattr(item, "name", "") == "submit_entities":
            try:
                return json.loads(item.arguments)
            except json.JSONDecodeError as e:
                raise RuntimeError(f"Pass-1 returned invalid JSON in tool args: {e}") from e

    raise RuntimeError(
        "Pass-1 agent did not call submit_entities (unexpected — "
        "tool_choice is forced to submit_entities)."
    )
