"""Re-point the saved-analysis fixtures' Salesforce Ids at the current org.

The pre-baked "Recently processed" fixtures in data/saved_analyses/*.json carry
concrete SF record Ids (Account / Opportunity / Contact) so that clicking a card
→ Commit writes against real records. Those Ids are org-specific. After seeding
a DIFFERENT org (e.g. a clean Developer Edition org via seed_demo_org.py),
this script rewrites every Id in the fixtures to the new org's Ids, matching by
the record NAME recorded in data/sf_seed_state.json.

Names are stable across orgs (we always seed "TEST-Dunder Mifflin …"); Ids are
not. So name → Id from the freshly-written seed state is the source of truth.

Run AFTER seeding:
    cd backend && source .venv/bin/activate
    RELAY_ENV_FILE=.env.sandbox python -m scripts.seed_demo_org
    python -m scripts.sync_saved_analyses        # env file doesn't matter here
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_ROOT = Path(__file__).resolve().parent.parent.parent
_SEED_FILE = _ROOT / "data" / "sf_seed_state.json"
_SAVED_DIR = _ROOT / "data" / "saved_analyses"


def _maps() -> dict[str, dict[str, str]]:
    seed = json.loads(_SEED_FILE.read_text())
    return {
        "account": {a["name"]: a["id"] for a in seed["accounts"].values()},
        "contact": {c["name"]: c["id"] for c in seed["contacts"].values()},
        "opportunity": {o["name"]: o["id"] for o in seed["opportunities"].values()},
    }


def _sync_one(data: dict, m: dict[str, dict[str, str]]) -> list[str]:
    """Mutate one fixture in place. Returns a list of human-readable changes."""
    changes: list[str] = []

    def repoint(obj: dict, id_key: str, name_key: str, kind: str) -> None:
        name = obj.get(name_key)
        if not name:
            return
        new_id = m[kind].get(name)
        if new_id and obj.get(id_key) != new_id:
            changes.append(f"{kind} {name!r}: {obj.get(id_key)} → {new_id}")
            obj[id_key] = new_id

    em = data.get("entity_map") or {}
    if em.get("account"):
        repoint(em["account"], "sf_id", "sf_name", "account")
    if em.get("primary_opportunity"):
        repoint(em["primary_opportunity"], "sf_id", "sf_name", "opportunity")
    for c in em.get("contacts") or []:
        repoint(c, "sf_id", "sf_name", "contact")

    # Salesforce writes that pin a record by literal Id (not by name).
    for w in (data.get("process_response") or {}).get("salesforce_writes") or []:
        if w.get("type") == "opportunity_update":
            repoint(w, "opportunity_id", "opportunity_name", "opportunity")
        if w.get("type") in ("opportunity_create", "contact_create"):
            repoint(w, "account_id", "account_name", "account")

    return changes


def main() -> None:
    if not _SEED_FILE.is_file():
        print(f"! No seed state at {_SEED_FILE} — run seed_demo_org first.")
        sys.exit(1)
    m = _maps()
    files = sorted(_SAVED_DIR.glob("*.json"))
    if not files:
        print(f"No fixtures in {_SAVED_DIR}.")
        return
    total = 0
    for f in files:
        data = json.loads(f.read_text())
        changes = _sync_one(data, m)
        if changes:
            f.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
            total += len(changes)
            print(f"✓ {f.name}")
            for c in changes:
                print(f"    {c}")
        else:
            print(f"· {f.name} — already current")
    print(f"\nDone. {total} Id(s) repointed across {len(files)} fixture(s).")


if __name__ == "__main__":
    main()
