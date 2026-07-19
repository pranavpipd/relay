# CLAUDE.md — Relay

Orientation for AI coding assistants (Claude Code, Copilot, Cursor, …) working in this repo. Read this, then `README.md`, then the doc that matches your task in `docs/`.

## What this is

Relay is a demo-grade app that turns a meeting transcript into reviewed Salesforce writes + follow-up email drafts. A user picks a transcript source (Outlook calendar, Read.ai, file upload, pasted notes, or a photo), two LLM agents process it in parallel, the user confirms entities and reviews the proposals in a 3-step wizard, then commits real records to their Salesforce org over MCP.

It is **demo-grade, not production-grade**: no database, one shared-password gate, in-memory state, tokens in a local JSON file. Stagecraft beats generality — optimize for a flawless 5-minute live demo.

## Architecture in one paragraph

The frontend fires `/api/identify-entities` AND `/api/process` **in parallel at T=0**. Identify (`backend/app/agent/identify.py`, ~10s) finds the Salesforce account + participants; the user lands on a Confirm screen. Meanwhile Extract (`backend/app/agent/extract.py`, ~45s) is already streaming its reasoning into a buffer, emitting Salesforce writes by NAME (speculative mode — the user hasn't confirmed entities yet). On Commit, `backend/app/routes/commit.py` resolves those names against the user-confirmed entity map + seed state, and fails loudly if anything can't be resolved. Both agents run on Claude via **Azure AI Foundry** (OpenAI-compatible Responses API, streaming; see `backend/app/integrations/foundry.py`). Reasoning streams to the UI as SSE `reasoning` events.

## Key facts an assistant needs

- **Config**: everything comes from `backend/.env` (template: `.env.example` at repo root). `FOUNDRY_PROJECT_ENDPOINT` is required. `RELAY_ENV_FILE` swaps in an alternate env file (e.g. `.env.sandbox` for a clean Salesforce Developer Edition org — runbook in `docs/CLEAN_ORG_SETUP.md`). Never hardcode endpoints, tenant IDs, or credentials in source.
- **Salesforce I/O is MCP, not REST**: JSON-RPC against the Salesforce Hosted MCP (`sobject-all` server). Tool names are camelCase (`soqlQuery` takes arg `q`; `createSobjectRecord` takes `sobject-name` + `body`). The MCP session needs the full `initialize` → `notifications/initialized` handshake — skipping it fails silently. Helpers live in `backend/app/integrations/salesforce.py`.
- **OAuth**: Read.ai, Salesforce, and Microsoft 365 are real OAuth 2.1 + PKCE flows. Connect buttons must full-page-navigate to the backend (`:8000`), not fetch through the Vite proxy, or the signed state cookie lands on the wrong origin. Tokens persist in `backend/.connections.json` (gitignored).
- **Foundry agents**: Identify/Extract are registered as `Relay-Identify-Agent` / `Relay-Extract-Agent` via `python -m scripts.register_foundry_agents`. Re-run after any schema or prompt change.
- **The extraction prompt** is `prompts/extract.md`; the significance rubric it encodes is explained in `docs/SIGNIFICANCE_RUBRIC.md`. Iterate on prompts, not agent architecture.
- **Demo narrative**: fictional PE firm **Meridian** runs procurement check-ins with portfolio company **Dunder Mifflin** (fictional Office cast: Stanley Hudson, David Wallace, Michael Scott…). Seeded by `python -m scripts.seed_demo_org`; record IDs land in `data/sf_seed_state.json`. Saved analyses in `data/saved_analyses/` load instantly on the Dashboard (demo insurance) — re-point their IDs at your org with `python -m scripts.sync_saved_analyses`.
- **Gate**: single shared password (`RELAY_GATE_PASSWORD`, unset = disabled) → signed HttpOnly cookie (`RELAY_COOKIE_SECRET`). OAuth callbacks and health checks are exempt. See `backend/app/routes/gate.py`.

## Run it

```bash
# Backend                              # Frontend (second terminal)
cd backend                             cd frontend
source .venv/bin/activate              npm run dev        # :5173
./run.sh          # uvicorn :8000
```

Pre-demo: `python -m scripts.demo_prep` (resets the org so the audience watches David Wallace get created live). Post-demo: `python -m scripts.seed_demo_org` then `python -m scripts.cleanup_demo_state`.

## Branding

Product name **Relay** (frontend strings, page title, `R` favicon); fictional firm **Meridian** (prompts + demo data). To rebrand a fork, find-and-replace those two tokens — see README "Make it your own".

## Gotchas already solved — don't re-debug

1. httpx + form-encoded POSTs: use `urllib.parse.urlencode(..., doseq=True)` passed as `content=` (see `_form_post_kwargs()` in the integration modules).
2. Read.ai's REST `/v1/meetings` isn't served — use their MCP (`tools/call name=list_meetings`) at `https://api.read.ai/mcp`.
3. Salesforce "MCP Servers" are off by default in a new org: Setup → API Catalog → MCP Servers → toggle `sobject-all` (and `sobject-deletes` for cleanup scripts) Active, or you get 401 invalid_token.
4. First Foundry/Bedrock call after a schema change can be slow (schema compilation, cached ~24h). Warm it with a throwaway request before a demo.
5. Search uses SOSL via the MCP `find` tool, not SOQL `LIKE` — tokenized, relevance-ranked, case-insensitive.
6. Mature production Salesforce orgs may have duplicate-catcher triggers, required custom Opportunity fields (supply them via `SALESFORCE_OPP_CUSTOM_FIELDS`), and stage-gated validation rules. A clean Developer Edition org has none of these.

## What NOT to build

No database, no multi-user auth, no cloud deploy scripts, no multi-LLM abstraction, no mobile responsiveness. If a change makes the live demo riskier, don't.
