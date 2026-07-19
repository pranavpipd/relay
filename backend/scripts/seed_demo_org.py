"""One-off seed script — creates TEST-prefixed demo data in the connected SF org.

Usage (from backend/):
    source .venv/bin/activate
    python -m scripts.seed_demo_org

Reads the persisted SF OAuth token from backend/.connections.json (must be
connected via the Connections page first). Writes the resulting record IDs to
backend/../data/sf_seed_state.json so the agent and the fixture can resolve
"the freight RFP we discussed" → the real Opportunity ID.

All record Names are prefixed `TEST-` so cleanup from the SF UI is a single
filtered list-view deletion.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path

# Allow running as a module (-m scripts.seed_demo_org) from backend/.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.integrations import salesforce  # noqa: E402
from app.runtime_env import load_runtime_env  # noqa: E402

load_runtime_env()


SEED_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "sf_seed_state.json"


async def create_record(cfg, access, sobject: str, fields: dict) -> str:
    """Create a record via SF MCP. Tool arg names are `sobject-name` and `body`
    (camel-then-hyphen — counter-intuitive but verified against the live server)."""
    result = await salesforce.mcp_call(
        cfg,
        access,
        "tools/call",
        {"name": "createSobjectRecord", "arguments": {"sobject-name": sobject, "body": fields}},
    )
    payload = salesforce._mcp_text_payload(result) or {}
    if isinstance(payload, list) and payload:
        # Error envelope: [{message, errorCode, fields:[]}]
        raise RuntimeError(f"create {sobject} failed: {payload}")
    if isinstance(payload, dict):
        rec_id = payload.get("id") or payload.get("Id")
        if rec_id:
            return str(rec_id)
    raise RuntimeError(f"create {sobject} returned no Id; payload: {payload}")


async def find_id_by_name(cfg, access, sobject: str, name: str, *, account_id: str | None = None) -> str | None:
    """Look up an existing record by Name (or LastName for Contact). Idempotent
    re-runs of the seed script reuse existing TEST- records instead of duplicating."""
    if sobject == "Contact":
        # Names were stored as FirstName="TEST-Firstname", LastName="Lastname"
        first_last = name.split(" ", 1)
        first = first_last[0] if first_last else ""
        last = first_last[1] if len(first_last) > 1 else ""
        soql = (
            f"SELECT Id FROM Contact WHERE FirstName = '{first}' AND LastName = '{last}'"
            + (f" AND AccountId = '{account_id}'" if account_id else "")
            + " LIMIT 1"
        )
    else:
        soql = f"SELECT Id FROM {sobject} WHERE Name = '{name}' LIMIT 1"
    res = await salesforce.mcp_soql(cfg, access, soql)
    rows = (res or {}).get("records") or []
    return rows[0].get("Id") if rows else None


async def upsert_by_name(
    cfg, access, sobject: str, name: str, fields: dict, *, account_id: str | None = None
) -> tuple[str, bool]:
    """Return (id, created_now). Looks up by Name first."""
    existing = await find_id_by_name(cfg, access, sobject, name, account_id=account_id)
    if existing:
        return existing, False
    new_id = await create_record(cfg, access, sobject, fields)
    return new_id, True


async def main() -> None:
    cfg = salesforce.SalesforceConfig.from_env()
    access = await salesforce.get_valid_access_token(cfg)

    state: dict = {"accounts": {}, "contacts": {}, "opportunities": {}, "instance_url": None}
    record = salesforce.get_record()
    state["instance_url"] = record.get("instance_url")

    today = date.today()

    # --- Accounts -----------------------------------------------------------
    print("Upserting Accounts…")
    hero_id, hero_new = await upsert_by_name(
        cfg, access, "Account", "TEST-Dunder Mifflin Paper Company",
        {"Name": "TEST-Dunder Mifflin Paper Company",
         "Description": "Relay demo hero portco — Spend Management check-in scenario."},
    )
    state["accounts"]["dunder_mifflin"] = {
        "id": hero_id, "name": "TEST-Dunder Mifflin Paper Company", "role": "hero",
    }
    print(f"  hero: {hero_id}  ({'created' if hero_new else 'existing'})")

    sabre_id, sabre_new = await upsert_by_name(
        cfg, access, "Account", "TEST-Sabre Printers",
        {"Name": "TEST-Sabre Printers", "Description": "Relay demo decoy portco."},
    )
    state["accounts"]["sabre"] = {"id": sabre_id, "name": "TEST-Sabre Printers", "role": "decoy"}
    print(f"  decoy: {sabre_id}  ({'created' if sabre_new else 'existing'})")

    vance_id, vance_new = await upsert_by_name(
        cfg, access, "Account", "TEST-Vance Refrigeration",
        {"Name": "TEST-Vance Refrigeration", "Description": "Relay demo decoy portco."},
    )
    state["accounts"]["vance"] = {"id": vance_id, "name": "TEST-Vance Refrigeration", "role": "decoy"}
    print(f"  decoy: {vance_id}  ({'created' if vance_new else 'existing'})")

    # --- Contacts (under hero account) --------------------------------------
    print("Upserting Contacts under hero…")
    stanley_id, sn = await upsert_by_name(
        cfg, access, "Contact", "TEST-Stanley Hudson",
        {"FirstName": "TEST-Stanley", "LastName": "Hudson",
         "Title": "VP Procurement", "AccountId": hero_id,
         "Email": "stanley.hudson+test@dundermifflin.example",
         "Description": "Relay demo contact."},
        account_id=hero_id,
    )
    state["contacts"]["stanley_hudson"] = {
        "id": stanley_id, "name": "TEST-Stanley Hudson", "title": "VP Procurement",
        "account_id": hero_id,
    }
    print(f"  stanley: {stanley_id}  ({'created' if sn else 'existing'})")

    wallace_id, wn = await upsert_by_name(
        cfg, access, "Contact", "TEST-David Wallace",
        {"FirstName": "TEST-David", "LastName": "Wallace",
         "Title": "CFO", "AccountId": hero_id,
         "Email": "david.wallace+test@dundermifflin.example",
         "Description": "Dunder Mifflin CFO — freight RFP escalation."},
        account_id=hero_id,
    )
    state["contacts"]["david_wallace"] = {
        "id": wallace_id, "name": "TEST-David Wallace", "title": "CFO",
        "account_id": hero_id,
    }
    print(f"  david wallace: {wallace_id}  ({'created' if wn else 'existing'})")

    darryl_id, dn = await upsert_by_name(
        cfg, access, "Contact", "TEST-Darryl Philbin",
        {"FirstName": "TEST-Darryl", "LastName": "Philbin",
         "Title": "VP Facilities", "AccountId": hero_id,
         "Email": "darryl.philbin+test@dundermifflin.example",
         "Description": "VP Facilities — MRO initiative stakeholder."},
        account_id=hero_id,
    )
    state["contacts"]["darryl_philbin"] = {
        "id": darryl_id, "name": "TEST-Darryl Philbin", "title": "VP Facilities",
        "account_id": hero_id,
    }
    print(f"  darryl: {darryl_id}  ({'created' if dn else 'existing'})")

    # --- Opportunities (pre-existing ones the wizard will UPDATE) ------------
    # Any org-specific required custom fields on Opportunity come from
    # SALESFORCE_OPP_CUSTOM_FIELDS (see salesforce.opp_custom_fields). Prod orgs
    # needs Start_Date__c / Duration_Weeks__c / etc.; a clean org needs none.
    print("Upserting Opportunities under hero…")
    freight_close = (today + timedelta(days=46)).isoformat()
    freight_id, fn = await upsert_by_name(
        cfg, access, "Opportunity", "TEST-Dunder Mifflin — Freight RFP",
        {"Name": "TEST-Dunder Mifflin — Freight RFP",
         "AccountId": hero_id,
         "StageName": "Prospecting",
         "Amount": 340000,
         "CloseDate": freight_close,
         **salesforce.opp_custom_fields(),
         "Description": "Relay demo — annualized freight savings opportunity."},
    )
    state["opportunities"]["freight_rfp"] = {
        "id": freight_id, "name": "TEST-Dunder Mifflin — Freight RFP",
        "account_id": hero_id, "stage": "Prospecting", "amount": 340000,
    }
    print(f"  freight RFP: {freight_id}  ({'created' if fn else 'existing'})")

    office_close = (today + timedelta(days=14)).isoformat()
    office_id, on_ = await upsert_by_name(
        cfg, access, "Opportunity", "TEST-Dunder Mifflin — Office Supplies Conversion",
        {"Name": "TEST-Dunder Mifflin — Office Supplies Conversion",
         "AccountId": hero_id,
         "StageName": "Prospecting",
         "Amount": 80000,
         "CloseDate": office_close,
         **salesforce.opp_custom_fields(),
         "Description": "Relay demo — office supplies preferred-agreement conversion."},
    )
    state["opportunities"]["office_supplies"] = {
        "id": office_id, "name": "TEST-Dunder Mifflin — Office Supplies Conversion",
        "account_id": hero_id, "stage": "Prospecting", "amount": 80000,
    }
    print(f"  office supplies: {office_id}  ({'created' if on_ else 'existing'})")

    SEED_FILE.parent.mkdir(parents=True, exist_ok=True)
    SEED_FILE.write_text(json.dumps(state, indent=2))
    print(f"\nWrote seed state to {SEED_FILE}")
    print(f"Total records created: {len(state['accounts'])} Accounts, "
          f"{len(state['contacts'])} Contacts, {len(state['opportunities'])} Opportunities.")


if __name__ == "__main__":
    asyncio.run(main())
