# Relay

**Relay** is an MCP-native demo app that turns meeting transcripts into CRM action. An agent ingests a procurement check-in call (from Outlook calendar, Read.ai, file upload, pasted notes, or a photo of handwritten notes), extracts action items prioritized by a procurement-specific significance rubric, proposes Salesforce writes + follow-up email drafts, and walks a human through a 3-step review wizard (summary → tasks → emails) before committing real records.

This repo is a **template**: clone it, plug in your own credentials, and make it your own. All demo data is fictional (a made-up PE firm, "Meridian", and a portfolio company cast borrowed from *The Office*).

```
 Read.ai / Outlook / upload ──► Identify + Extract agents ──► human review wizard ──► Salesforce Hosted MCP
        (transcript in)         (Azure AI Foundry, Claude,        (3 steps)              (real writes out)
                                 SSE streaming reasoning)
```

- **Two LLM agents run in parallel at T=0**: Identify (~10s, finds the account + participants) and Extract (~45s, produces the full structured proposal while the user confirms entities). A third handles photo OCR.
- **Real OAuth 2.1 + PKCE** into the user's own Read.ai / Salesforce / Microsoft 365 accounts — no service accounts, no mocked data; Salesforce FLS and sharing rules carry through automatically.
- **Everything the agent "thinks" streams live** to a reasoning panel over SSE.

## Stack

React + Vite + TypeScript + Tailwind frontend · Python FastAPI backend · Claude via Azure AI Foundry (OpenAI-compatible Responses API) · Salesforce Hosted MCP for reads/writes · no database (tokens in a local JSON file).

## Quick start

```bash
# Backend (terminal 1)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env        # fill in your values — see docs/INTEGRATIONS.md
./run.sh                       # uvicorn on :8000, --reload

# Frontend (terminal 2)
cd frontend
npm install
npm run dev                    # Vite on :5173

# Open http://localhost:5173
```

Minimum to get running: `FOUNDRY_PROJECT_ENDPOINT` (your Azure AI Foundry project) and the `SALESFORCE_*` block (a free Developer Edition org works — see `docs/CLEAN_ORG_SETUP.md`). Read.ai and Outlook are optional input sources. Leave `RELAY_GATE_PASSWORD` unset to skip the login gate during development.

Seed the fictional demo data into your org, then you have a working end-to-end demo:

```bash
cd backend && source .venv/bin/activate
python -m scripts.seed_demo_org        # creates the TEST-Dunder Mifflin cast (idempotent)
python -m scripts.sync_saved_analyses  # re-points pre-baked analyses at your org's record IDs
```

## Make it your own

Two find-and-replace tokens cover the branding:

| Token | What it is | Where |
|---|---|---|
| `Relay` | The product name (UI masthead, page title, favicon) | `frontend/`, `prompts/` |
| `Meridian` | The fictional PE firm in the demo narrative | `prompts/extract.md`, `data/`, agent prompt strings |

Swap the fonts/colors in `frontend/index.html` + `frontend/tailwind.config.js`, regenerate `frontend/public/favicon.svg`, and rewrite the story in `data/` transcripts if you want a different demo narrative. The agents' behavior lives in `prompts/extract.md` and `docs/SIGNIFICANCE_RUBRIC.md` — that's where you'd retarget it from procurement to your own domain.

## Setup guides

1. **`docs/INTEGRATIONS.md`** — OAuth + MCP setup for Salesforce and Read.ai, with debugging recipes for every gotcha we hit
2. **`docs/CLEAN_ORG_SETUP.md`** — run the full demo against a free Salesforce Developer Edition org
3. **`docs/AGENTS.md`** — the two-agent architecture (Identify + Extract), Foundry registration, tracing
4. **`docs/SIGNIFICANCE_RUBRIC.md`** — the agent's opinionated theory of what matters in a procurement call
5. **`docs/SALESFORCE_SCHEMA.md`** — the seeded demo data structure

## Repo structure

```
/
├── README.md                       ← you are here
├── CLAUDE.md                       ← orientation for AI coding assistants
├── .env.example                    ← env-var template (real values gitignored)
├── docs/                           ← setup + architecture guides (see above)
├── prompts/extract.md              ← the Extract agent's system prompt
├── data/
│   ├── demo_transcript.md          ← the canonical demo call
│   ├── saved_analyses/             ← pre-baked results that load instantly (demo insurance)
│   └── sf_seed_state.json          ← record IDs written by the seed script
├── backend/
│   ├── run.sh                      ← uvicorn with tee'd logs
│   ├── app/
│   │   ├── main.py                 ← FastAPI app + gate middleware
│   │   ├── runtime_env.py          ← picks .env vs RELAY_ENV_FILE
│   │   ├── agent/                  ← identify.py + extract.py (Foundry, SSE streaming)
│   │   ├── integrations/           ← foundry, salesforce, readai, outlook, token store
│   │   └── routes/                 ← process, identify, commit, gate, integrations, saved, ocr
│   └── scripts/
│       ├── seed_demo_org.py        ← seed the fictional cast (idempotent)
│       ├── sync_saved_analyses.py  ← re-point saved analyses at your org's IDs
│       ├── demo_prep.py            ← pre-demo reset
│       ├── cleanup_demo_state.py   ← delete demo-created records
│       └── register_foundry_agents.py  ← (re)register the two Foundry agents
└── frontend/
    └── src/
        ├── App.tsx                 ← top-level state machine
        ├── api/                    ← SSE consumer + REST client
        └── components/             ← Dashboard, pickers, wizard steps, Connections, AgentMap
```

## Security notes for forks

- Real secrets live only in `backend/.env` (gitignored). Never commit them; `.env.example` is the template.
- OAuth tokens persist in `backend/.connections.json` (gitignored).
- The password gate is demo-grade (single shared password, signed cookie). Don't ship it as real auth.
