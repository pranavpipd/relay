# Relay Integrations — Claude, Read.ai, Salesforce

**Audience for this doc:** any future Claude Code session or teammate touching the OAuth/MCP code, or the LLM provider config.

Three integrations: **Claude** is the agent that turns transcripts into structured output. **Read.ai** is the upstream source of transcripts. **Salesforce** is the downstream sink for writes. Read.ai and Salesforce both follow the same shape: **OAuth 2.1 + PKCE → persist tokens server-side → call the provider's MCP server via JSON-RPC over HTTPS with a Bearer access token.** What differs is the OAuth provider, the scopes, and the MCP-specific quirks. Claude follows a different pattern: env-driven SDK config, no OAuth dance.

> **⚠️ The live LLM path is Azure AI Foundry** (`backend/app/integrations/foundry.py`, env: `FOUNDRY_PROJECT_ENDPOINT` + optional `FOUNDRY_API_KEY`) — full details in **`docs/AGENTS.md`**. The Bedrock/Anthropic section below documents `backend/app/integrations/claude.py`, a dormant alternative provider kept in the repo; nothing imports it today. Read it only if you want to rewire the agents off Foundry.

---

## Claude via Bedrock / Anthropic API (dormant alternative — see note above)

### Provider abstraction

`backend/app/integrations/claude.py` defines a `ClaudeConfig.from_env()` classmethod that returns a frozen dataclass + a `build_async_client()` factory. The agent module (`backend/app/agent/extract.py`) calls these and is provider-agnostic.

```bash
# .env (Bedrock — default)
CLAUDE_PROVIDER=bedrock
CLAUDE_MODEL=us.anthropic.claude-sonnet-4-6
AWS_REGION=us-east-1
AWS_PROFILE=default

# .env (first-party Anthropic API — fallback)
CLAUDE_PROVIDER=anthropic
CLAUDE_MODEL=claude-sonnet-4-6
ANTHROPIC_API_KEY=sk-ant-...
```

AWS credentials follow the standard boto3 chain — `~/.aws/credentials` works without setting `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` in env.

### Model ID: requires an inference profile on Bedrock

Sonnet 4.6 and other 4.5+ Claude models on Bedrock have `inferenceTypesSupported: ['INFERENCE_PROFILE']` — the bare foundation-model ID `anthropic.claude-sonnet-4-6` errors with:

> `Invocation of model ID anthropic.claude-sonnet-4-6 with on-demand throughput isn't supported. Retry your request with the ID or ARN of an inference profile that contains this model.`

Use the cross-region inference profile prefix `us.` — i.e. `us.anthropic.claude-sonnet-4-6`. This profile auto-routes across us-east-1 / us-east-2 / us-west-2.

Confirmed working profiles (us-east-1 default profile, as of 2026-05-17):

| Profile ID | Foundation model |
|---|---|
| `us.anthropic.claude-sonnet-4-6` | Sonnet 4.6 |
| `us.anthropic.claude-opus-4-6-v1` | Opus 4.6 |
| `us.anthropic.claude-opus-4-7` | Opus 4.7 |
| `us.anthropic.claude-sonnet-4-5-20250929-v1:0` | Sonnet 4.5 |
| `us.anthropic.claude-opus-4-5-20251101-v1:0` | Opus 4.5 |
| `us.anthropic.claude-haiku-4-5-20251001-v1:0` | Haiku 4.5 |

Probe what's available with `boto3.client("bedrock").list_inference_profiles(typeEquals="SYSTEM_DEFINED")` + `list_foundation_models(byProvider="anthropic")`.

### Agent design

`backend/app/agent/extract.py` runs the agent. Two design choices anchored to the `claude-api` skill:

1. **Adaptive thinking** (`thinking: {type: "adaptive"}`). Thinking blocks stream as `thinking_delta` events — that's the content of the "reasoning panel" the audience sees live. No prompt engineering needed to fake "I'm analyzing the transcript…".

2. **Structured output via a single tool.** We define one tool, `submit_extraction`, whose `input_schema` is the full `ProcessResponse` schema (hand-written JSON schema with `additionalProperties: false` everywhere, including a `oneOf` discriminated union for the four `salesforce_write` types — Pydantic-derived schemas have shapes Anthropic rejects, e.g. `dict[str, X]`). The agent thinks first, then calls the tool with the final structured payload. We accumulate it through the SDK and read the parsed value from `stream.get_final_message().content`.

### Prompt caching

System prompt is two text blocks: persona+rubric (loaded from `prompts/extract.md`) + SF context (rendered from `data/sf_seed_state.json`). The second block carries `cache_control: ephemeral` which caches the whole prefix as one unit (~8.5K chars, well above Sonnet 4.6's 2048-token minimum). The transcript is the only volatile content and stays in `messages`. Subsequent calls within the cache TTL pay ~0.1× input cost for the prefix.

### SSE streaming

`/api/process` returns a FastAPI `StreamingResponse` with `media_type=text/event-stream`. Three event types on the wire:

| Event | Payload | When |
|---|---|---|
| `reasoning` | `{"text": "<delta>"}` | One per `thinking_delta` from the SDK — many per request |
| `done` | full `ProcessResponse` JSON | Once, after the model calls `submit_extraction` |
| `error` | `{"message": "..."}` | On API errors, missing transcript, or missing tool call |

Headers: `Cache-Control: no-cache, no-transform`, `X-Accel-Buffering: no` — disables proxy buffering so tokens reach the audience as they're generated.

Frontend consumes via `fetch` + `ReadableStream` + `TextDecoder` (EventSource is GET-only; we need POST for the transcript body). See `frontend/src/api/client.ts` `streamProcess()`.

### Gotchas

1. **Forced `tool_choice` + adaptive thinking is rejected on Bedrock** with `Thinking may not be enabled when tool_choice forces tool use`. We use `tool_choice: {type: "auto"}` and rely on prompt instruction to ensure the model calls the tool. Occasionally (1 in ~5 runs) the model finishes thinking without calling the tool, producing an `error` event. Mitigation candidates listed in `BUILD_PLAN.md` Monday pickup section.

2. **First call with a new tool schema takes ~3 minutes** — Anthropic compiles+caches the schema, then 24h-caches it. **Warm the cache before any demo** with one throwaway request. Subsequent calls run normally (~10–30s for the Dunder transcript).

3. **Pydantic-derived JSON schemas are rejected.** Anthropic requires `additionalProperties: false` on every object, and disallows `additionalProperties: {...}` (the form Pydantic emits for `dict[str, X]`). Hand-write the schema in Python dict literals, then constrain dict fields to a fixed allow-list of keys.

4. **Canned mode no longer exists.** `?canned=1` / `RELAY_MODE=canned` were removed when the two-agent live pipeline landed; the pre-baked saved analyses in `data/saved_analyses/` (loaded from the Dashboard) are the demo safety net now.

---

## File layout

```
backend/
├── .env                            # SECRETS — gitignored. Real client IDs/secrets here.
├── .env.example                    # template, committed
├── .connections.json               # SECRETS — gitignored. Persisted OAuth tokens per integration.
├── app/integrations/
│   ├── __init__.py
│   ├── store.py                    # atomic JSON file store for tokens (single-rotating refresh tokens require atomic writes)
│   ├── readai.py                   # Read.ai OAuth + MCP client (Hydra at authn.read.ai)
│   └── salesforce.py               # Salesforce OAuth + MCP client (any SF org + api.salesforce.com)
├── app/routes/
│   └── integrations.py             # FastAPI routes: /connect, /callback, /disconnect, /status, /whoami, /meetings, /recent, /diag
└── scripts/
    └── seed_demo_org.py          # one-off SF seed script using the integration's mcp_call helper
frontend/src/
├── api/integrations.ts             # status, connect (direct-window-nav), disconnect, list-meetings, whoami, recent
└── components/Connections.tsx      # the /connections screen with tiles for both
```

---

## OAuth 2.1 flow shape (shared)

Both Read.ai and Salesforce use Authorization Code + PKCE (S256), client_secret_basic on the token endpoint:

1. **Frontend** does a full-page navigation to `http://localhost:8000/api/integrations/<provider>/connect` (NOT a Vite-proxied fetch — the state cookie must live on :8000, not :5173, so it's sent back when the provider redirects to the callback).
2. **Backend `/connect`** generates `state` + PKCE `code_verifier`/`code_challenge`, stores them in a signed HttpOnly cookie scoped to `/api/integrations/<provider>`, and redirects (302) to the provider's `authorize` URL.
3. **Provider's authorize page** prompts the user to consent.
4. **Provider** redirects back to `http://localhost:8000/api/integrations/<provider>/callback?code=...&state=...`.
5. **Backend `/callback`** verifies state, swaps `code` + `code_verifier` for tokens via POST to the token endpoint (using `client_secret_basic` Authorization header), fetches userinfo, persists tokens to `.connections.json`, and 302-redirects browser to `http://localhost:5173/?screen=connections&<provider>=connected`.

### Critical implementation gotchas

- **httpx 0.27.2 `data=` list-of-tuples bug.** Passing form data as a list-of-tuples to `httpx.AsyncClient.post()` falls into a sync codepath and raises `"Attempted to send an sync request with an AsyncClient instance."` Workaround: encode the body ourselves with `urllib.parse.urlencode(..., doseq=True)` and pass via `content=` with the `Content-Type: application/x-www-form-urlencoded` header. See `_form_post_kwargs()` in both integration modules.

- **State cookie scoping.** The OAuth state cookie is set on origin `localhost:8000` with `Path=/api/integrations/<provider>`. If the frontend tried to start the flow via a fetch through Vite's proxy at `localhost:5173`, the cookie would land on `:5173` and not be sent back when the provider redirects to `:8000`. **The Connect button does `window.location.href = 'http://localhost:8000/...'`** — direct browser navigation, no proxy.

- **Single-rotating refresh tokens.** Read.ai (Hydra) rotates refresh tokens on every refresh call: the old one is invalidated, a new one is returned. If you crash mid-refresh you can lock yourself out. `store.py` writes a temp file then atomically renames into place so on-disk state is always either the old token or the new one, never half-written.

---

## Read.ai specifics

### Identity provider
- Hydra (Ory Hydra fork) at `https://authn.read.ai/`
- OIDC discovery: `https://authn.read.ai/.well-known/openid-configuration`
- Authorize: `https://authn.read.ai/oauth2/auth`
- Token: `https://authn.read.ai/oauth2/token`
- Userinfo: `https://authn.read.ai/userinfo`
- Revocation: `https://authn.read.ai/oauth2/revoke`

### OAuth client
- Created via Dynamic Client Registration (DCR) — Read.ai has no developer console UI, only the registration API.
- Redirect URIs registered: `http://localhost:8000/api/integrations/readai/callback`, `http://localhost:9876/callback`
- Scopes: `openid email offline_access profile meeting:read mcp:execute`
- Audiences passed as **repeated `audience=` query params** on both `/authorize` and `/token`: `https://api.read.ai/v1/meetings` AND `https://api.read.ai/mcp`. Hydra accepts repeated values.

### API surface
- **The REST URL `/v1/meetings` exists in the OAuth audience but is NOT actually served.** It returns 401 with "Invalid audience" even with a perfectly valid token. The real live API is MCP.
- MCP endpoint: `https://api.read.ai/mcp`, JSON-RPC over HTTPS. **Stateless** — no `initialize`/`notifications/initialized` handshake required. Just POST `tools/call` with a Bearer token.
- Useful tools (from `tools/list`):
  - `list_meetings` — returns the user's meetings (limit max 10)
  - `get_meeting_by_id` — full meeting incl. transcript (we'll use this when we add "Pick from Read.ai" as a 4th input source on the landing page)
- MCP response shape: `{result: {content: [{type: "text", text: "<JSON string>"}]}}`. The JSON string in `text` is the actual payload — unwrap with `_mcp_text_payload()` then `json.loads()`.

### Env vars (template in `.env.example`, real values in `backend/.env`)
```
READAI_CLIENT_ID=
READAI_CLIENT_SECRET=
READAI_AUTHORIZE_URL=https://authn.read.ai/oauth2/auth
READAI_TOKEN_URL=https://authn.read.ai/oauth2/token
READAI_USERINFO_URL=https://authn.read.ai/userinfo
READAI_REVOKE_URL=https://authn.read.ai/oauth2/revoke
READAI_REDIRECT_URI=http://localhost:8000/api/integrations/readai/callback
READAI_SCOPE=openid email offline_access profile meeting:read mcp:execute
READAI_AUDIENCES=https://api.read.ai/v1/meetings https://api.read.ai/mcp
READAI_API_BASE=https://api.read.ai
READAI_POST_LOGIN_REDIRECT=http://localhost:5173/?screen=connections
```

---

## Salesforce specifics

### Org-level prerequisites (one-time, by SF admin)

1. **Activate the Hosted MCP server.** Setup → Quick Find: "MCP Servers" → click **MCP Servers** under API Catalog → **Salesforce Servers** tab (NOT External Servers) → toggle `sobject-all` to **Active**. Wait ~2 min for propagation.
2. **Create an External Client App** (NOT a Connected App — those don't work with MCP).
   - Setup → Quick Find: "External Client App Manager" → **New External Client App**
   - Distribution State: `Local`
   - Enable OAuth + Callback URL `http://localhost:8000/api/integrations/salesforce/callback`
   - Selected OAuth Scopes: **Access Salesforce hosted MCP servers (`mcp_api`)** + **Perform requests at any time (`refresh_token`, `offline_access`)**
   - Flow Enablement: ✓ Authorization Code and Credentials Flow; everything else off
   - Security: ✓ Require Proof Key for Code Exchange (PKCE); ✓ Require secret for Web Server Flow; ✓ Require secret for Refresh Token Flow; ✓ Issue JWT-based access tokens for named users
   - Save. **Wait 2–10 min for propagation** before grabbing the Consumer Key + Secret.
   - On the "Confirm and Lock Security Controls" prompt at save time, click **Cancel** (locking is for Partner apps; Local apps don't need it).
   - Open the app → Settings → OAuth Settings → **Consumer Key and Secret** (re-auth with password). Copy both into `backend/.env`.

### OAuth endpoints
- Auth/token URLs use the org's My Domain: `https://yourcompany.my.salesforce.com/services/oauth2/{authorize,token,revoke}`
- Userinfo is per-user, returned as the `id` field in the token response — call that URL directly with Bearer auth.

### MCP specifics — **different from Read.ai!**

- **Endpoint:** `https://api.salesforce.com/platform/mcp/v1/platform/sobject-all` (for production orgs; sandboxes use `/v1/sandbox/platform/sobject-all`).
- **Session-stateful.** Requires the full streamable-HTTP session lifecycle on every logical call:
  1. POST `initialize` — server returns `Mcp-Session-Id` header
  2. POST `notifications/initialized` (no `id` — it's a notification) — server returns 202 with empty body
  3. POST the actual `tools/call` — includes `Mcp-Session-Id` header
- If you skip step 2, SF returns 200 + empty body to step 3 (silent failure). `mcp_call()` in `salesforce.py` does all three steps inside one `httpx.AsyncClient` so the TLS connection is reused.

### Actual tool names (different from public docs!)

The public reference docs at developer.salesforce.com list snake_case names. The **live server** uses camelCase. Confirmed via `tools/list` against the actual MCP endpoint:

| Tool name (live) | Args (live) | Purpose |
|---|---|---|
| `getUserInfo` | `{}` | Identity + locale. Response: `{identity: {...}, userTimeAndLocale: {...}}`. |
| `soqlQuery` | `{q: string}` | Run SOQL. **Arg is `q`, not `query`.** |
| `getObjectSchema` | `{objects: "Account,Opportunity,..."}` | Full schema incl. picklist values and required-ness. Use this before any write to discover required fields. |
| `find` | text search across objects | Full-text. |
| `listRecentSobjectRecords` | `{sObjectType, limit}` | Recent records of a type. |
| `getRelatedRecords` | parent → children | Relationship traversal. |
| `createSobjectRecord` | `{sobject-name, body}` | **Note hyphen in arg name.** Body is the field map. |
| `updateSobjectRecord` | `{sobject-name, id, body}` | Update by Id. |
| `updateRelatedRecord` | parent traversal → update child | |

(`deleteSobjectRecord` is NOT in `sobject-all`. Use the `sobject-deletes` server if needed; enable it in Setup → MCP Servers if needed.)

### Env vars
```
SALESFORCE_CLIENT_ID=
SALESFORCE_CLIENT_SECRET=
SALESFORCE_LOGIN_HOST=yourcompany.my.salesforce.com    # or login.salesforce.com / test.salesforce.com
SALESFORCE_REDIRECT_URI=http://localhost:8000/api/integrations/salesforce/callback
SALESFORCE_SCOPE=mcp_api refresh_token
SALESFORCE_MCP_URL=https://api.salesforce.com/platform/mcp/v1/platform/sobject-all
SALESFORCE_POST_LOGIN_REDIRECT=http://localhost:5173/?screen=connections
```

---

## Production-org-specific quirks (may not apply to your SF org)

A mature production org typically has business workflows installed that a clean Developer Edition org does not. Two classes of friction we worked around:

1. **SFSSDupeCatcher managed package.** Triggers `SSDupeCatcherAccountTrigger` and `SSDupeCatcherContactTrigger` throw `System.UnexpectedException: Script-thrown exception` on every Account/Contact insert — the trigger code itself fails before it even evaluates dupe filters, so user-bypass settings don't help. We deactivated both triggers from Setup → Apex Triggers (Edit → uncheck Is Active → Save). Re-activate after the demo if dupe prevention is actively used.

2. **Required custom fields on Opportunity.** Beyond standard required fields:
   - `Start_Date__c` (date) — populated with `today`
   - `Duration_Weeks__c` (number) — populated with `8`
   - `Opp_Industry__c` (picklist) — use `"Distribution"` for Dunder Mifflin
   - `Practice_Area__c` (picklist) — use `"Carve-out and Integration Group"`

   Other picklist values for `Opp_Industry__c` include "Manufacturing", "Banking", "Energy", etc. For `Practice_Area__c`, options include "Cybersecurity & Cloud", "Transformation Strategy", "Data Analytics & AI", "Applications & Governance". Discovered via `getObjectSchema`; documented in `scripts/seed_demo_org.py`.

3. **23 active Opportunity validation rules** exist (visible at Setup → Object Manager → Opportunity → Validation Rules). Most are stage-gated and only fire on later-stage records (e.g., `Closed_Won_Modified`, `Countersigned_SOW_Checkbox_Validation`). Our seed creates Opportunities at `Prospecting` stage; none have fired yet. **If one fires, deactivate just that single rule** (Edit → uncheck Active → Save) — never delete validation rules in a production org.

---

## Seed data (TEST- prefix)

Run from `backend/`:
```bash
source .venv/bin/activate
python -m scripts.seed_demo_org
```

Idempotent — looks up records by Name before creating. Re-running just no-ops on existing records.

Record IDs after first successful run (also persisted to `data/sf_seed_state.json`):

| Type | Name | ID |
|---|---|---|
| Account | TEST-Dunder Mifflin Paper Company (hero) | `001Ro000015o6LSIAY` |
| Account | TEST-Sabre Printers (decoy) | `001Ro000015ot9CIAQ` |
| Account | TEST-Vance Refrigeration (decoy) | `001Ro000015otxBIAQ` |
| Contact | TEST-Stanley Hudson, VP Procurement | `003Ro00000xWmPLIA0` |
| Contact | TEST-David Wallace, CFO | `003Ro00000xXchHIAS` |
| Contact | TEST-Darryl Philbin, VP Facilities | `003Ro00000xY7zZIAS` |
| Opportunity | TEST-Dunder Mifflin — Freight RFP | `006Ro00000e4tJrIAI` |
| Opportunity | TEST-Dunder Mifflin — Office Supplies Conversion | `006Ro00000e5PtBIAU` |

**Cleanup after demo:** SF UI → search "TEST-" → mass-delete from the filtered list view. `sobject-all` MCP doesn't expose delete tools (would need to enable `sobject-deletes` server too).

---

## Common debugging recipes

### "I changed code in `backend/app/integrations/...` but the route still acts old"

The uvicorn `--reload` flag watches the `backend/` directory by default. Sometimes it misses changes inside `app/integrations/` — bytecode cache, watchfiles quirk, etc. Hard restart:
```bash
# in backend/
find . -name __pycache__ -type d -exec rm -rf {} + 2>/dev/null
lsof -nP -iTCP:8000 -sTCP:LISTEN | awk 'NR>1 {print $2}' | xargs -r kill -9
source .venv/bin/activate && ./run.sh
```

### "Connections page says I'm connected but the proof-of-life data fails"

The status cache is React state — if a fetch failed once it stays in error state until manual retry. The tile now has a **Retry** button. If the underlying token actually expired, hit Disconnect then reconnect.

### "I want to see what's in `.connections.json` without exposing tokens"

```bash
python3 -c "
import json, pathlib
d = json.loads(pathlib.Path('backend/.connections.json').read_text())
for integ, rec in d.items():
    print(f'{integ}:')
    for k, v in rec.items():
        if k in ('access_token','refresh_token'):
            print(f'  {k}: <{len(v)} chars>')
        else:
            print(f'  {k}: {v}')
"
```

### "I want to decode the access-token JWT to inspect aud/scope/exp"

```bash
python3 -c "
import json, base64, pathlib
rec = json.loads(pathlib.Path('backend/.connections.json').read_text())['readai']  # or 'salesforce'
access = rec['access_token']
header, payload, _ = access.split('.')
pad = lambda s: s + '=' * (-len(s) % 4)
print(json.dumps(json.loads(base64.urlsafe_b64decode(pad(payload))), indent=2))
"
```

### "I want to call the SF MCP from a one-off Python script"

```python
import asyncio
from dotenv import load_dotenv
from pathlib import Path
load_dotenv(Path('.env'))
from app.integrations.salesforce import SalesforceConfig, get_valid_access_token, mcp_call, _mcp_text_payload

async def main():
    cfg = SalesforceConfig.from_env()
    access = await get_valid_access_token(cfg)
    res = await mcp_call(cfg, access, 'tools/call',
        {'name': 'soqlQuery', 'arguments': {'q': "SELECT Id, Name FROM Account WHERE Name LIKE 'TEST-%'"}})
    print(_mcp_text_payload(res))

asyncio.run(main())
```

Same pattern for Read.ai with `readai.ReadaiConfig` and `readai.mcp_call`.
