from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

# Load the active env file (backend/.env by default, or RELAY_ENV_FILE) before
# importing routes, so cwd doesn't matter when starting via run.sh.
from app.runtime_env import load_runtime_env

load_runtime_env()

from app.routes import (  # noqa: E402
    commit,
    create_contact,
    gate,
    identify,
    integrations,
    ocr,
    process,
    saved,
)

app = FastAPI(title="Relay", version="0.1.0")

# CORS: allow the Vite dev origin to hit us directly. Frontend uses this
# specifically for the long-lived SSE call (/api/process) so it bypasses
# the Vite dev proxy — which doesn't reliably forward parallel POSTs while
# a streaming response is open.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Paths the gate middleware lets through without a session cookie. We need:
#   - /api/health: liveness for hosting platforms
#   - /api/gate/*: the gate itself (status check + login)
#   - /api/integrations/<provider>/connect, /callback: OAuth flow can't carry
#     our cookie when the provider redirects back; the frontend hides these
#     behind the gate UI so unauthorized access is structurally blocked.
_GATE_EXEMPT_PREFIXES = (
    "/api/health",
    "/api/gate/",
    "/docs",
    "/openapi.json",
    "/redoc",
)
_GATE_EXEMPT_SUFFIXES = ("/connect", "/callback")


@app.middleware("http")
async def gate_middleware(request: Request, call_next):
    # OAuth dance + diag endpoints are exempt; everything else under /api
    # requires the session cookie if gating is enabled. If RELAY_GATE_PASSWORD
    # isn't set, is_gate_enabled() returns False and we pass through.
    if not gate.is_gate_enabled():
        return await call_next(request)
    # CORS preflight requests must NEVER be auth-checked. Browsers send the
    # OPTIONS request without credentials by design; if we 401 it, the
    # actual POST is never made and the cross-origin call dies silently.
    # The CORS middleware (registered above) will respond to the OPTIONS
    # with the right Access-Control-Allow-* headers.
    if request.method == "OPTIONS":
        return await call_next(request)
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)
    if any(path.startswith(p) for p in _GATE_EXEMPT_PREFIXES):
        return await call_next(request)
    if any(path.endswith(s) for s in _GATE_EXEMPT_SUFFIXES):
        return await call_next(request)
    token = request.cookies.get(gate.COOKIE_NAME)
    if not gate._verify_session(token):
        return JSONResponse(
            {"detail": "Authentication required."},
            status_code=401,
        )
    return await call_next(request)


app.include_router(gate.router)
app.include_router(process.router)
app.include_router(commit.router)
app.include_router(integrations.router)
app.include_router(identify.router)
app.include_router(create_contact.router)
app.include_router(ocr.router)
app.include_router(saved.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
