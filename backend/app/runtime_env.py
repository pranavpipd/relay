"""Pick which env file to load at startup.

Default is `backend/.env` (prod). Set `RELAY_ENV_FILE` to load an
alternate file instead — e.g. `.env.sandbox` for the clean Developer Edition org
— so the prod config is never touched when running the non-prod stack. Relative
paths resolve against the backend directory; absolute paths are used as-is.

Used by `app.main` and the `scripts/*` entrypoints so the server AND the seed /
cleanup scripts all read the same org config when RELAY_ENV_FILE is set.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

_BACKEND_DIR = Path(__file__).resolve().parent.parent  # backend/


def load_runtime_env() -> Path:
    """Load the active env file and return the path that was loaded."""
    name = (os.environ.get("RELAY_ENV_FILE") or "").strip() or ".env"
    path = Path(name)
    if not path.is_absolute():
        path = _BACKEND_DIR / path
    load_dotenv(path)
    return path
