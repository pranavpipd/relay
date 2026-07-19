"""Reset the connected org back to canonical demo state.

Demo state = seed only:
- 3 TEST- Accounts (Dunder Mifflin hero + 2 decoys)
- 3 TEST- Contacts (Stanley, David Wallace, Darryl) — anything else under the
  hero Account (Andy Bernard, plain commit-created contacts) is removed so each
  practice run gets to *create* them fresh (idempotent commit makes re-runs safe).
- 2 TEST- Opportunities (Freight RFP + Office Supplies) reset to `Prospecting`
  with their original Description; any extra Opp under the hero (e.g. the MRO
  Consolidation a commit creates) is deleted.
- 0 demo Tasks.

ORG-PORTABLE: the "keep" set is read from data/sf_seed_state.json (rewritten by
seed_demo_org for whichever org is connected) — NOT hardcoded. If the seed
state can't be loaded or is empty, this script ABORTS rather than risk deleting
the seed (an earlier hardcoded-ID version wiped the seed on a different org).

Pre-req: the `sobject-deletes` MCP server must be active in the org.

Run before a practice session:
    cd backend && source .venv/bin/activate && python -m scripts.cleanup_demo_state
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.integrations import salesforce  # noqa: E402
from app.runtime_env import load_runtime_env  # noqa: E402

load_runtime_env()

_SEED_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "sf_seed_state.json"


def _load_seed() -> dict:
    """Load the seed state for the CURRENT org. Aborts loudly if missing/empty —
    an empty keep-set would otherwise delete the records we mean to preserve."""
    try:
        seed = json.loads(_SEED_FILE.read_text())
    except Exception as e:
        sys.exit(f"ABORT: cannot read {_SEED_FILE} ({e}). Run seed_demo_org first.")
    accounts = seed.get("accounts") or {}
    contacts = seed.get("contacts") or {}
    opps = seed.get("opportunities") or {}
    if not (accounts and contacts and opps):
        sys.exit("ABORT: seed state is incomplete — refusing to delete (would nuke the seed).")
    return seed


def _deletes_cfg(base: salesforce.SalesforceConfig) -> salesforce.SalesforceConfig:
    """Same OAuth context, but point mcp_url at the sobject-deletes server."""
    return dataclasses.replace(
        base, mcp_url=base.mcp_url.replace("/sobject-all", "/sobject-deletes")
    )


async def delete_record(
    cfg: salesforce.SalesforceConfig, access: str, sobject: str, record_id: str
) -> None:
    res = await salesforce.mcp_call(
        cfg,
        access,
        "tools/call",
        {"name": "deleteSobjectRecord", "arguments": {"sobject-name": sobject, "id": record_id}},
    )
    payload = salesforce._mcp_text_payload(res)
    if isinstance(payload, list) and payload:
        raise RuntimeError(f"delete {sobject} {record_id} failed: {payload}")


async def main() -> None:
    seed = _load_seed()
    # Hero account + keep-sets derived from the live seed state (org-portable).
    accounts = seed["accounts"]
    hero = next((a for a in accounts.values() if a.get("role") == "hero"),
                accounts.get("dunder_mifflin") or next(iter(accounts.values())))
    hero_id = hero["id"]
    keep_contact_ids = {c["id"] for c in seed["contacts"].values()}
    keep_opp_ids = {o["id"] for o in seed["opportunities"].values()}

    base_cfg = salesforce.SalesforceConfig.from_env()
    access = await salesforce.get_valid_access_token(base_cfg)
    del_cfg = _deletes_cfg(base_cfg)
    today = date.today()

    # --- Inventory the demo records currently in the org -------------------
    # Scope to the hero Account so we catch commit-created records (Andy Bernard,
    # the MRO Consolidation opp, plain David Wallace) regardless of naming, while
    # never touching anything outside the demo account.
    print(f"Inventorying demo records under hero account {hero_id}…")
    opps_res = await salesforce.mcp_soql(
        base_cfg, access,
        f"SELECT Id, Name FROM Opportunity WHERE AccountId = '{hero_id}' ORDER BY CreatedDate",
    )
    opps = (opps_res or {}).get("records") or []
    opps_to_delete = [r for r in opps if r["Id"] not in keep_opp_ids]

    contacts_res = await salesforce.mcp_soql(
        base_cfg, access,
        f"SELECT Id, FirstName, LastName FROM Contact WHERE AccountId = '{hero_id}'",
    )
    contacts = (contacts_res or {}).get("records") or []
    contacts_to_delete = [r for r in contacts if r["Id"] not in keep_contact_ids]

    tasks_res = await salesforce.mcp_soql(
        base_cfg, access,
        # Demo-created Tasks all have either an Email-draft prefix or one of
        # the fixture subjects. Filter by CreatedDate to be safe.
        "SELECT Id, Subject FROM Task WHERE CreatedDate = LAST_N_DAYS:7 "
        "AND (Subject LIKE 'Email draft%' OR Subject LIKE 'Schedule Brian%' "
        "OR Subject LIKE 'Send MRO%' OR Subject LIKE 'Re-introduce Iron Mountain%' "
        "OR Subject LIKE 'Send Marsh%' OR Subject LIKE 'Follow up on three%' "
        "OR Subject = 'TEST-Probe Task') ORDER BY CreatedDate",
    )
    tasks = (tasks_res or {}).get("records") or []

    print(f"  Opportunities to delete: {len(opps_to_delete)}")
    for r in opps_to_delete:
        print(f"    - {r['Id']}  {r['Name']}")
    print(f"  Contacts to delete: {len(contacts_to_delete)}")
    for r in contacts_to_delete:
        print(f"    - {r['Id']}  {r.get('FirstName')} {r.get('LastName')}")
    print(f"  Tasks to delete: {len(tasks)}")

    # --- Delete --------------------------------------------------------------
    print("\nDeleting Tasks…")
    for r in tasks:
        try:
            await delete_record(del_cfg, access, "Task", r["Id"])
            print(f"  ✓ {r['Id']}")
        except Exception as e:
            print(f"  ✗ {r['Id']}: {e}")

    print("\nDeleting Contacts…")
    for r in contacts_to_delete:
        try:
            await delete_record(del_cfg, access, "Contact", r["Id"])
            print(f"  ✓ {r['Id']}  {r.get('FirstName')} {r.get('LastName')}")
        except Exception as e:
            print(f"  ✗ {r['Id']}: {e}")

    print("\nDeleting duplicate Opportunities…")
    for r in opps_to_delete:
        try:
            await delete_record(del_cfg, access, "Opportunity", r["Id"])
            print(f"  ✓ {r['Id']}  {r['Name']}")
        except Exception as e:
            print(f"  ✗ {r['Id']}: {e}")

    # --- Reset the two seed Opps back to Prospecting baseline ---------------
    # IDs come from the live seed state, not hardcoded.
    print("\nResetting seed Opportunities to Prospecting baseline…")
    freight_id = seed["opportunities"]["freight_rfp"]["id"]
    office_id = seed["opportunities"]["office_supplies"]["id"]
    freight_close = (today + timedelta(days=46)).isoformat()
    office_close = (today + timedelta(days=14)).isoformat()

    resets = [
        (
            freight_id, "TEST-Dunder Mifflin — Freight RFP",
            {
                "StageName": "Prospecting",
                "CloseDate": freight_close,
                "Description": "Meridian demo — annualized freight savings opportunity.",
            },
        ),
        (
            office_id, "TEST-Dunder Mifflin — Office Supplies Conversion",
            {
                "StageName": "Prospecting",
                "CloseDate": office_close,
                "Description": "Meridian demo — office supplies preferred-agreement conversion.",
            },
        ),
    ]
    for opp_id, label, body in resets:
        try:
            res = await salesforce.mcp_call(
                base_cfg, access, "tools/call",
                {"name": "updateSobjectRecord",
                 "arguments": {"sobject-name": "Opportunity", "id": opp_id, "body": body}},
            )
            payload = salesforce._mcp_text_payload(res)
            if isinstance(payload, list) and payload:
                raise RuntimeError(payload)
            print(f"  ✓ {opp_id}  {label}  → Prospecting")
        except Exception as e:
            print(f"  ✗ {opp_id}: {e}")

    print("\nDone. Demo state should now be: 3 Accounts + 3 Contacts + 2 Opportunities (Prospecting) + 0 demo Tasks.")


if __name__ == "__main__":
    asyncio.run(main())
