"""Prep the Salesforce org for the live demo (Freight RFP / Michael Scott / CEO escalation story).

Runs cleanup_demo_state first, then ALSO removes David Wallace from SF so the
audience watches him get created live during the ConfirmEntities → Commit flow.

The story expects:
- TEST-Dunder Mifflin Paper Company (Account) — present
- TEST-Stanley Hudson (Contact, VP Procurement) — present
- TEST-Darryl Philbin (Contact, VP Facilities) — present (kept for realism)
- TEST-David Wallace — **DELETED** by this script. Audience adds him live via
  the "+ Create as new contact" radio on the ConfirmEntities screen.
- TEST-Dunder Mifflin — Freight RFP (Opportunity) — Prospecting (reset)
- TEST-Dunder Mifflin — Office Supplies Conversion (Opportunity) — Prospecting (reset)

After the demo, run `seed_demo_org.py` to restore David Wallace.

Pre-req: `sobject-deletes` MCP server active in the org (Setup → API
Catalog → MCP Servers → Salesforce Servers → toggle on).

Usage:
    cd backend && source .venv/bin/activate && python -m scripts.demo_prep
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import json  # noqa: E402

from app.integrations import salesforce  # noqa: E402
from app.runtime_env import load_runtime_env  # noqa: E402
from scripts.cleanup_demo_state import (  # noqa: E402
    _deletes_cfg,
    delete_record,
    main as cleanup_main,
)

load_runtime_env()


_SEED_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "sf_seed_state.json"


def _david_wallace_id() -> str | None:
    """Resolve David Wallace's Contact Id from the current org's seed state.

    Reads data/sf_seed_state.json (rewritten by seed_demo_org.py for whichever
    org is connected), so this works against any org — not just one specific org.
    """
    try:
        seed = json.loads(_SEED_FILE.read_text())
        return seed.get("contacts", {}).get("david_wallace", {}).get("id")
    except Exception:
        return None


async def delete_david_wallace() -> None:
    """Delete the David Wallace Contact so the audience adds him live."""
    dw_id = _david_wallace_id()
    if not dw_id:
        print("\n! No David Wallace Id in sf_seed_state.json — run seed first.")
        print("  Skipping his deletion (nothing to remove).")
        return

    cfg = salesforce.SalesforceConfig.from_env()
    access = await salesforce.get_valid_access_token(cfg)
    deletes = _deletes_cfg(cfg)

    print(f"\nDeleting TEST-David Wallace ({dw_id}) for demo prep…")
    try:
        await delete_record(deletes, access, "Contact", dw_id)
        print(f"  ✓ {dw_id}  TEST-David Wallace deleted")
    except Exception as e:  # noqa: BLE001
        # Often "already deleted" if you re-run. Surface but don't fail the prep.
        print(f"  ! could not delete David Wallace: {type(e).__name__}: {e}")
        print("    (probably already deleted — check the org UI if unsure)")


async def main() -> None:
    print("=" * 60)
    print("DEMO PREP — Freight RFP / Michael Scott / CEO escalation story")
    print("=" * 60)

    # Phase 1: regular cleanup (delete demo-created records, reset opps).
    await cleanup_main()

    # Phase 2: remove David Wallace so the audience sees contact_create live.
    await delete_david_wallace()

    print("\nDone. Demo state:")
    print("  · TEST-Dunder Mifflin + 2 decoy Accounts")
    print("  · 2 Contacts (Stanley Hudson, Darryl Philbin) — David Wallace REMOVED")
    print("  · 2 Opportunities at Prospecting (Freight RFP, Office Supplies)")
    print("  · 0 demo Tasks")
    print("\nWhen the call is processed, David Wallace will appear in the transcript")
    print("but won't be in SF — audience clicks '+ Create as new contact' on the")
    print("ConfirmEntities screen and watches him get created live.")
    print("\nTo restore David Wallace after the demo:")
    print("  python -m scripts.seed_demo_org")


if __name__ == "__main__":
    asyncio.run(main())
