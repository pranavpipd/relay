"""Atomic JSON file store for integration tokens.

Single-rotating refresh tokens (Read.ai uses these) mean a crash mid-refresh
can lock us out of the account permanently. We write a temp file and rename
into place so the on-disk state is always either the old token or the new one,
never a half-written mess.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

_LOCK = threading.Lock()
_DEFAULT_PATH = Path(__file__).resolve().parent.parent.parent / ".connections.json"


def _path() -> Path:
    override = os.environ.get("RELAY_CONNECTIONS_FILE")
    return Path(override) if override else _DEFAULT_PATH


def load() -> dict[str, Any]:
    p = _path()
    if not p.exists():
        return {}
    try:
        with p.open("r", encoding="utf-8") as f:
            return json.load(f) or {}
    except (OSError, json.JSONDecodeError):
        return {}


def save(state: dict[str, Any]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with _LOCK:
        with tmp.open("w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)


def get(integration: str) -> dict[str, Any]:
    return load().get(integration, {}) or {}


def set_(integration: str, value: dict[str, Any]) -> None:
    state = load()
    state[integration] = value
    save(state)


def delete(integration: str) -> None:
    state = load()
    if integration in state:
        del state[integration]
        save(state)
