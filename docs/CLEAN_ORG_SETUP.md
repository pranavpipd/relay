# Running Relay on a clean Salesforce org (no prod / no client data)

Goal: run the full demo — including **real** Salesforce writes — against a
brand-new **free Developer Edition org** instead of a production org.
The org is yours, isolated, free, and carries none of the client's data,
managed packages, or validation rules. Seeded with the same fictional Dunder
Mifflin / Office cast the demo already uses.

This works because the app reads its target org entirely from env + a token
file, and (as of this change) the only prod-org-specific schema dependency —
required custom Opportunity fields — is now driven by `SALESFORCE_OPP_CUSTOM_FIELDS`
(empty on a clean org). Prod config in `.env` is never touched: the clean org
lives in `.env.sandbox` + its own `.connections-de.json`.

---

## Part A — Salesforce side (you, one-time, ~15 min)

1. **Create a free Developer Edition org** → <https://developer.salesforce.com/signup>.
   Pick any unique username (it's a login, not an email you check). DE orgs are
   free and don't expire. Note the **My Domain login host** it gives you, e.g.
   `yourname-dev-ed.develop.my.salesforce.com` (Setup → My Domain).

2. **Enable the Hosted MCP servers** (the app talks to SF only through these):
   - Setup → quick-find **"MCP"** → *Salesforce Hosted MCP Servers* (a.k.a. MCP
     Server Settings). Turn the feature on if prompted.
   - Toggle **`sobject-all`** to *Active* (read + create + update).
   - Toggle **`sobject-deletes`** to *Active* (needed by `demo_prep` cleanup).
   - These are disabled by default; an admin (you) enables them. Hosted MCP is GA
     and free on Developer Edition as of April 2026.

3. **Register an External Client App** (OAuth):
   - Setup → **App Manager** → *New External Client App* (older orgs: *New
     Connected App*).
   - Enable OAuth. **Callback URL:** `http://localhost:8000/api/integrations/salesforce/callback`
   - **OAuth scopes:** add the MCP scope (`mcp_api`) **and** *Perform requests at
     any time* (`refresh_token`, `offline_access`). The app requests exactly
     `mcp_api refresh_token`.
   - Keep **"Require secret for Web Server Flow"** ON (the app authenticates with
     the consumer secret). PKCE on is fine — the app uses PKCE.
   - Save, then open **Manage Consumer Details** to copy the **Consumer Key**
     (→ `SALESFORCE_CLIENT_ID`) and **Consumer Secret** (→ `SALESFORCE_CLIENT_SECRET`).
   - New apps can take a few minutes to propagate before OAuth works.

4. Hand me (or drop into `.env.sandbox`): the **Consumer Key**, **Consumer
   Secret**, and **My Domain host**. That's all I need.

> A clean DE org has **no** SFSSDupeCatcher package and **no** validation rules,
> so none of the prod-org trigger/rule deactivation steps apply here. That's
> the whole win.

---

## Part B — Wire + seed (me, once you have the creds)

```bash
cd backend && source .venv/bin/activate

# 1. Create the clean-org env file and fill the SALESFORCE_* block.
cp .env.sandbox.example .env.sandbox
#   set SALESFORCE_CLIENT_ID / _CLIENT_SECRET / _LOGIN_HOST
#   leave SALESFORCE_OPP_CUSTOM_FIELDS={}  (clean org needs no custom fields)
#   copy Foundry / Read.ai / Outlook / gate values from .env as desired

# 2. Launch the clean-org stack on the STANDARD ports (replaces the prod stack —
#    you don't run both; the point is to not touch prod). The callback URL you
#    registered (:8000) matches.
RELAY_ENV_FILE=.env.sandbox \
RELAY_CONNECTIONS_FILE="$(pwd)/.connections-de.json" \
  ./run.sh                                            # backend :8000

#    frontend (separate shell) — default target is :8000:
cd ../frontend && npm run dev                          # :5173

# 3. In the browser: http://localhost:5173 → log in → Connections →
#    connect Salesforce → OAuth to the DE org. Token persists to
#    .connections-de.json.

# 4. Seed the Dunder Mifflin cast into the DE org (env + connections both point
#    at the clean org). Writes new record Ids to data/sf_seed_state.json.
cd ../backend
RELAY_ENV_FILE=.env.sandbox \
RELAY_CONNECTIONS_FILE="$(pwd)/.connections-de.json" \
  python -m scripts.seed_demo_org

# 5. Re-point the saved-analysis fixtures at the new org's Ids (reads the seed
#    state just written; no env file needed).
python -m scripts.sync_saved_analyses

# 6. (Optional) demo-prep: deletes David Wallace so the audience creates him live.
RELAY_ENV_FILE=.env.sandbox \
RELAY_CONNECTIONS_FILE="$(pwd)/.connections-de.json" \
  python -m scripts.demo_prep
```

After step 5 the whole demo runs against the clean org: the live flow resolves
records dynamically from `sf_seed_state.json`, and the "Recently processed"
cards commit against the freshly-seeded DE records.

---

## How the switch works (reference)

| Knob | Prod org | Clean org |
|---|---|---|
| Env file | `.env` (default) | `.env.sandbox` via `RELAY_ENV_FILE` |
| Token store | `.connections.json` | `.connections-de.json` via `RELAY_CONNECTIONS_FILE` |
| Custom Opp fields | `SALESFORCE_OPP_CUSTOM_FIELDS={...}` | `{}` (none) |
| Org host | `yourcompany.my.salesforce.com` | your DE My Domain host |
| MCP URL | `api.salesforce.com/...` (same — token scopes it to the org) | same |

`RELAY_ENV_FILE` and `RELAY_CONNECTIONS_FILE` are read by the server **and**
the `scripts/*` entrypoints, so set both whenever you run a seed/cleanup command
against the clean org. To go back to prod, just drop the two env vars.
