# Relay Agents — Modular Reference

Relay runs **two LLM agents** end-to-end. Each is a separate pre-registered
Foundry agent (visible in `https://ai.azure.com → your project →
Build → Agents`) AND has a runtime call shape in this repo. This file is
the canonical reference for both — what each agent does, what schema it
emits, where it's invoked from, and how to maintain it.

Read this when:

- You change a tool schema (`IDENTIFY_SCHEMA` or `PROCESS_SCHEMA`).
- You change an agent's instructions / persona.
- You're debugging why an agent's output doesn't look right.
- You want to add a third agent.

After any schema or instruction change, **re-run
`backend/scripts/register_foundry_agents.py`** to push a new version of
the affected agent to Foundry. Old versions remain queryable but new
calls hit the latest.

---

## Shared Foundry plumbing

Module: [`backend/app/integrations/foundry.py`](../backend/app/integrations/foundry.py)

Both agents call Azure AI Foundry's OpenAI-compatible Responses API at:

```
https://<your-resource>.services.ai.azure.com/api/projects/<your-project>/openai/v1
```

Authentication:

- **Primary**: `DefaultAzureCredential` (Entra ID via `az login --tenant
  <your-tenant-id>`). Token scope is
  `https://ai.azure.com/.default` (NOT the older `cognitiveservices.azure.com`
  — that scope returns 401 on Foundry).
- **Fallback**: set `FOUNDRY_API_KEY` env var; bypass Entra ID entirely.

Both auth paths are handled by `FoundryConfig.from_env()` /
`FoundryConfig.build_async_client()`.

Model: `claude-sonnet-4-5` (the version Foundry has deployed in this
project). Note: Foundry's Claude **does not surface extended thinking**.
Both agents work around this — identify doesn't need it; extract uses
"text-as-CoT" (instruct the model to write plain-text analysis before
calling the tool).

---

## Agent 1 · `Relay-Identify-Agent`

**Job**: read a meeting transcript and return the portfolio company being
discussed plus every named person mentioned. Nothing else — no analysis,
no action items, no SF writes.

### Where it lives

| Layer | Path |
|---|---|
| Tool schema | [`backend/app/agent/identify.py`](../backend/app/agent/identify.py) → `IDENTIFY_SCHEMA` |
| Instructions | `identify.py` → `IDENTIFY_INSTRUCTIONS` |
| Foundry registration | [`backend/scripts/register_foundry_agents.py`](../backend/scripts/register_foundry_agents.py) |
| Runtime callsite | `identify.py` → `identify_entities(transcript)` |
| HTTP route | [`backend/app/routes/identify.py`](../backend/app/routes/identify.py) → `POST /api/identify-entities` |
| Frontend caller | [`frontend/src/api/client.ts`](../frontend/src/api/client.ts) → `identifyEntities()` |

### Tool: `submit_entities`

Schema (abridged):

```jsonc
{
  "portco_name": "string",
  "participants": [
    {
      "transcript_name": "string",  // as it appears in the transcript
      "role_hint": "string | null",  // title/role, optional
      "evidence": "string | null"    // short verbatim quote
    }
  ]
}
```

Forced via `tool_choice` in the agent definition — the model **always**
emits this tool call exactly once. No prose responses.

### Call shape — Path 2 (agent_reference)

Identify uses Foundry's `agent_reference` shape, which means **every call
appears in the Foundry portal under `Relay-Identify-Agent → Traces`**.
The tool + instructions are baked into the registered agent version;
the runtime call just sends the transcript as the user message.

```python
conv = await client.conversations.create(items=[{
    "type": "message", "role": "user", "content": transcript,
}])
resp = await client.responses.create(
    conversation=conv.id,
    extra_body={"agent_reference": {
        "name": "Relay-Identify-Agent",
        "type": "agent_reference",
    }},
    stream=False,
)
```

### Performance

- ~5–8s per call once warm.
- No streaming — non-streaming `responses.create()`.
- Runs first in the pipeline (T=0 alongside the analysis agent).

### Maintenance

- To change WHO the agent identifies (e.g. add date-of-meeting
  extraction), edit `IDENTIFY_SCHEMA` then re-run
  `register_foundry_agents.py`.
- To change HOW the agent identifies (e.g. tighten the prompt against
  hallucinating people who aren't actually named), edit
  `IDENTIFY_INSTRUCTIONS` then re-register.
- The runtime call shape is stable — schema/instruction changes don't
  require code changes outside `identify.py` and the registration script.

---

## Agent 2 · `Relay-Extract-Agent`

**Job**: read a meeting transcript and produce the full
`ProcessResponse` — meeting summary, action items, Salesforce writes,
email drafts.

### Where it lives

| Layer | Path |
|---|---|
| Tool schema | [`backend/app/agent/extract.py`](../backend/app/agent/extract.py) → `PROCESS_SCHEMA` |
| Persona / instructions | [`prompts/extract.md`](../prompts/extract.md) (loaded by `_load_persona_prompt()`) |
| Foundry registration | [`backend/scripts/register_foundry_agents.py`](../backend/scripts/register_foundry_agents.py) |
| Live (Path 1) callsite | `extract.py` → `stream_extract(transcript, sf_context, effort)` |
| Shadow trace (Path 2) | `extract.py` → `_shadow_trace_extract()` |
| HTTP route | [`backend/app/routes/process.py`](../backend/app/routes/process.py) → `POST /api/process` |
| Frontend caller | `client.ts` → `streamProcess()` |

### Tool: `submit_extraction`

The schema is the full `ProcessResponse`:

- `meeting_summary` — headline + bullets (each with significance)
- `action_items[]` — id, description, significance, owner, etc.
- `salesforce_writes[]` — discriminated union of `task` /
  `opportunity_update` / `opportunity_create` / `contact_create`
- `email_drafts[]` — to / subject / body / tone / direction

The discriminator field is `type` (with `const` values) — JSON-Schema
`oneOf` works on Foundry's deployed Claude without strict-mode issues.

### Two call shapes (intentional dual-path)

Extract is the **only** agent that uses BOTH Foundry paths. Each path
solves a different problem:

#### Path 1 — Direct Responses API (streaming)

Used for the **live demo**. Hits `responses.create(stream=True)` directly,
without `agent_reference`. We pass `tools=[submit_extraction]` and
`tool_choice="auto"` per-call.

Why direct: Foundry's `agent_reference` path doesn't reliably support
streaming + per-call instructions. We need both:

- Streaming, so the reasoning panel can render incrementally.
- Per-call instructions, because the SF context block varies per request
  (placeholder for speculative mode, grounded SF records for the future
  grounded mode).

**No native extended thinking** → the prompt asks the model to write
8–10 sentences of plain-text analysis BEFORE calling
`submit_extraction`. Those tokens arrive as
`response.output_text.delta` events and the agent republishes them as
`reasoning` SSE events. From the user's POV, the reasoning panel
streams continuously for the full ~45s extraction.

Trade-off: Path 1 calls **do NOT appear in
`Relay-Extract-Agent → Traces`**. The portal traces page only shows
Path 2 (agent_reference) calls. Hence the shadow trace below.

#### Path 2 — Shadow trace via agent_reference (fire-and-forget)

After the live Path-1 extraction lands successfully, `extract.py`
fires a detached Path-2 call to `Relay-Extract-Agent` with the same
transcript + sf_context. We don't wait for the result. Its sole purpose
is to make the run **visible in the Foundry portal traces**.

```python
asyncio.create_task(_shadow_trace_extract(transcript, sf_context))
```

The task is held in a module-level `_background_tasks` set so asyncio
doesn't GC it mid-flight. Errors are logged and swallowed — the user's
extraction is never affected.

Cost: one duplicate Foundry call per demo run (~$0.10). Acceptable.

### Speculative vs grounded SF context

`/api/process` accepts an optional `entity_map` in the request body:

- **`entity_map is None` (speculative mode — what the live demo uses)**.
  Fires at T=0 the moment the user picks a transcript, in parallel with
  identify. The agent doesn't yet know the SF Ids. We render
  `render_sf_context_placeholder()` which instructs the agent to emit
  SF writes using transcript NAMES instead of Ids. Resolution happens
  at commit time (see [`commit.py`](../backend/app/routes/commit.py)
  `_resolve_account_id` / `_resolve_opportunity_id`).

- **`entity_map` present (grounded mode)**. Live SF lookup of open
  Opportunities under the picked account, full SF context block rendered
  via `render_sf_context()`. Agent emits real SF Ids. Currently not
  exercised by the frontend flow but kept available for API consumers
  who want grounded output.

### Effort selector → CoT verbosity

The "depth" knob now controls plain-text CoT length + `max_output_tokens`
(no extended thinking on Foundry to dial):

| Effort | CoT length | Max tokens |
|---|---|---|
| `quick` | 3–5 sentences | 8 000 |
| `balanced` (demo default) | 8–10 sentences | 12 000 |
| `deep` | 15–20 sentences | 16 000 |

Frontend always passes `"balanced"` per user spec — the effort selector
UI was removed.

### Retry path

If the model emits text but skips the tool call (rare with the prompt
instruction), `stream_extract` retries once with `tool_choice` forced
to `submit_extraction`, no streaming, no CoT. Guaranteed output, ~2–3s
recovery. Never restarts what the user has seen — they just see a brief
"Reformatting extraction…" status event.

### Performance

- ~45s end-to-end on the balanced setting against a typical
  procurement check-in transcript.
- Reasoning starts streaming at ~3s.
- Reasoning ends at ~10s; the remaining 35s is the model generating
  the `submit_extraction` JSON args (no visible deltas — see below).

### Known wart: silent gap after reasoning

Foundry streams the function_call_arguments as **one big delta at the
end**, not incrementally. So between "last reasoning chunk" and
"function_call_arguments.done" there's a ~30s silent gap.

The parallel-from-T=0 architecture masks this: the user is busy on the
Confirm screen during the silent gap. By the time they click Continue,
the function call is done.

### Maintenance

- To change WHAT the agent emits (e.g. add a `next_meeting_date` field
  to `meeting_summary`), edit `PROCESS_SCHEMA` then re-run
  `register_foundry_agents.py`.
- To change HOW the agent reasons (e.g. tighten the persona for a
  different vertical), edit `prompts/extract.md` then re-register.
- To change effort knobs, edit `_effort_params()` in `extract.py`.
- The retry path in `stream_extract` mirrors the registered tool by
  name (`submit_extraction`) — keep them in sync.

---

## Operational notes

### Registering / updating agents

```bash
cd backend && source .venv/bin/activate
python -m scripts.register_foundry_agents
```

`agents.create_version` is **idempotent in the sense that it always
creates a new version, but old versions stay queryable**. Latest version
is what the runtime calls. Re-run after any schema or instruction
change.

### Viewing traces in Foundry

1. Open https://ai.azure.com.
2. Project: your Foundry project.
3. Left nav: **Build → Agents**.
4. Click an agent → **Traces** tab.
5. Each call shows full input/output/tokens/latency.

Coverage:
- `Relay-Identify-Agent` traces: **every** `/api/identify-entities`
  call (Path 2 native).
- `Relay-Extract-Agent` traces: **every** `/api/process` call **that
  succeeds** (shadow trace fires after the live SSE done event).

### Auth troubleshooting

| Symptom | Fix |
|---|---|
| 401 with `audience https://ai.azure.com` | Wrong scope. We use `https://ai.azure.com/.default`, NOT `cognitiveservices.azure.com`. |
| 401 `Access token … expired` | `az login --tenant <your-tenant-id>` again. |
| `DefaultAzureCredential failed` | No az CLI logged in; either run az login OR set `FOUNDRY_API_KEY`. |
| `Conditional Access` block on `az login` | `az login --tenant <tenant> --scope "https://management.azure.com/.default"` (per FOUNDRY_INTEGRATION.md gotcha #5). |

### Adding a third agent

The pattern is:

1. Add the agent's tool schema + instructions as constants in
   `backend/app/agent/<new>.py`.
2. Add registration to `scripts/register_foundry_agents.py`.
3. Decide Path 1 (direct + per-call tools) vs Path 2 (agent_reference)
   based on whether you need streaming + per-call params.
4. Add the runtime function in `backend/app/agent/<new>.py`.
5. Add the HTTP route in `backend/app/routes/`.
6. Add the frontend client function in `frontend/src/api/client.ts`.
7. Document it as a new section in this file.

---

## Quick reference — file map

```
backend/app/agent/
  identify.py          # Relay-Identify-Agent runtime + schema
  extract.py           # Relay-Extract-Agent runtime + schema + shadow trace
backend/app/integrations/
  foundry.py           # FoundryConfig, AsyncOpenAI factory, auth
backend/app/routes/
  identify.py          # POST /api/identify-entities + search routes
  process.py           # POST /api/process (SSE stream)
backend/scripts/
  register_foundry_agents.py   # idempotent agent version bumps
prompts/
  extract.md           # Relay-Extract-Agent persona (loaded at runtime)
docs/
  AGENTS.md            # this file
```
