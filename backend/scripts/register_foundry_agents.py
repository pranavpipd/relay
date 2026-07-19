"""Register the two Relay agents in Azure AI Foundry.

Creates / bumps a version of:
    · `Relay-Identify-Agent`  — pass-1 entity extraction (forced submit_entities)
    · `Relay-Extract-Agent`   — pass-2 structured extraction (forced submit_extraction)

These agents exist so calls made via `agent_reference` appear in
Foundry → Agents → Traces. Direct Responses API calls (which is what
extract.py uses for streaming UX) do NOT appear in traces — only
calls via `agent_reference` do.

Run once when schemas/prompts change:
    cd backend && source .venv/bin/activate
    python -m scripts.register_foundry_agents

Idempotent — `agents.create_version` always creates a new version,
existing versions stay queryable.
"""

from __future__ import annotations

import os
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import FunctionTool, PromptAgentDefinition
from azure.identity import DefaultAzureCredential

from app.runtime_env import load_runtime_env
from app.agent.extract import PROCESS_SCHEMA
from app.agent.identify import IDENTIFY_INSTRUCTIONS, IDENTIFY_SCHEMA

load_runtime_env()

PROJECT_ENDPOINT = os.environ.get("FOUNDRY_PROJECT_ENDPOINT", "").strip()
if not PROJECT_ENDPOINT:
    raise SystemExit(
        "FOUNDRY_PROJECT_ENDPOINT is not set. Add it to backend/.env, e.g. "
        "https://<resource>.services.ai.azure.com/api/projects/<project>"
    )
MODEL = os.environ.get("FOUNDRY_MODEL", "").strip() or "claude-sonnet-4-5"

IDENTIFY_AGENT_NAME = "Relay-Identify-Agent"
EXTRACT_AGENT_NAME = "Relay-Extract-Agent"

REPO = Path(__file__).resolve().parents[2]
_EXTRACT_PROMPT = REPO / "prompts" / "extract.md"


def _load_extract_persona() -> str:
    raw = _EXTRACT_PROMPT.read_text()
    marker = "## SYSTEM PROMPT"
    return raw.split(marker, 1)[1].strip() if marker in raw else raw


def _extract_instructions() -> str:
    persona = _load_extract_persona()
    cot = (
        "Before calling the tool, write a brief plain-text analysis covering "
        "who's on the call, the central procurement signal, and the most "
        "important next step. Then call `submit_extraction` exactly once with "
        "your structured output. Note: SF context for each request is included "
        "in the user message — read the 'Salesforce context' section there for "
        "authoritative Account/Contact/Opportunity Ids."
    )
    return f"{persona}\n\n{cot}"


def main() -> None:
    cred = DefaultAzureCredential()
    client = AIProjectClient(endpoint=PROJECT_ENDPOINT, credential=cred)

    identify_tool = FunctionTool(
        name="submit_entities",
        description=(
            "Submit the identified portfolio company and named people from "
            "the transcript. You MUST call this tool exactly once."
        ),
        parameters=IDENTIFY_SCHEMA,
        strict=False,
    )

    extract_tool = FunctionTool(
        name="submit_extraction",
        description=(
            "Submit the final structured extraction for this meeting. "
            "Call this exactly once after writing your plain-text analysis."
        ),
        parameters=PROCESS_SCHEMA,
        strict=False,
    )

    print(f"Registering {IDENTIFY_AGENT_NAME} on {MODEL}...")
    identify_agent = client.agents.create_version(
        agent_name=IDENTIFY_AGENT_NAME,
        definition=PromptAgentDefinition(
            model=MODEL,
            instructions=IDENTIFY_INSTRUCTIONS,
            tools=[identify_tool],
        ),
    )
    print(f"  · {identify_agent.name} v{identify_agent.version}")

    print(f"Registering {EXTRACT_AGENT_NAME} on {MODEL}...")
    extract_agent = client.agents.create_version(
        agent_name=EXTRACT_AGENT_NAME,
        definition=PromptAgentDefinition(
            model=MODEL,
            instructions=_extract_instructions(),
            tools=[extract_tool],
        ),
    )
    print(f"  · {extract_agent.name} v{extract_agent.version}")

    print("\nDone. View both at:")
    print("  https://ai.azure.com → your project → Build → Agents")


if __name__ == "__main__":
    main()
