"""Pre-baked Dunder Mifflin fixture.

Mirrors the expected output for `data/sample_transcript.md`. Used by
`/api/process` until Phase 2 wires the real Claude call. Same envelope as
`ProcessResponse`, so the frontend stays unchanged when the real agent lands.

Seed IDs are loaded from `data/sf_seed_state.json` at import time so the
fixture and the live org records can never drift. Field choices stay
inside the standard SF object model — no custom fields in `fields_to_update`
because a stock org doesn't have `Initiative_Status__c` / `Blocker__c` / etc.
Org-required custom fields for new Opportunity creates
(`Start_Date__c`, `Duration_Weeks__c`, `Opp_Industry__c`, `Practice_Area__c`)
are injected by the commit route at write time, not carried here.
"""

from __future__ import annotations

import json
from pathlib import Path

_SEED_PATH = Path(__file__).resolve().parents[3] / "data" / "sf_seed_state.json"
_SEED = json.loads(_SEED_PATH.read_text())

HERO_ACCOUNT_ID = _SEED["accounts"]["dunder_mifflin"]["id"]
HERO_ACCOUNT_NAME = _SEED["accounts"]["dunder_mifflin"]["name"]
FREIGHT_OPP_ID = _SEED["opportunities"]["freight_rfp"]["id"]
FREIGHT_OPP_NAME = _SEED["opportunities"]["freight_rfp"]["name"]
OFFICE_OPP_ID = _SEED["opportunities"]["office_supplies"]["id"]
OFFICE_OPP_NAME = _SEED["opportunities"]["office_supplies"]["name"]


DUNDER_FIXTURE: dict = {
    "meeting_summary": {
        "headline": "Dunder Mifflin Paper Company — Q2 Procurement Check-in (May 12, 2026)",
        "bullets": [
            {
                "text": "Freight RFP slipped six weeks past committed date; $340K annual savings on the line. Stanley requested Brian engage David Wallace (CFO) directly.",
                "significance": "high",
            },
            {
                "text": "Office supplies migration to Staples completed; $80K annual savings to validate in Q2 reporting.",
                "significance": "medium",
            },
            {
                "text": "MRO initiative ready to scope — send discovery questionnaire today, copy Darryl Philbin (VP Facilities).",
                "significance": "medium",
            },
            {
                "text": "Iron Mountain re-introduction needed and insurance broker intros (Marsh, Lockton) lined up for Q4 renewal.",
                "significance": "medium",
            },
            {
                "text": "Telecom remains parked to 2027; Stamford branch opened with Andy Bernard as new branch manager (log as contact).",
                "significance": "low",
            },
        ],
    },
    "action_items": [
        {
            "id": "ai-1",
            "description": "Schedule call between Brian Geraghty and David Wallace (CFO) to unblock freight RFP.",
            "significance": "high",
            "significance_reason": "Marked HIGH because $340K in committed annual savings depends on closing the freight RFP, which has slipped six weeks past the April deadline; Stanley explicitly invoked Brian to engage David Wallace.",
            "owner": "Marcus Patel (BX)",
            "due_date_hint": "this week",
        },
        {
            "id": "ai-2",
            "description": "Send MRO discovery questionnaire to Stanley with Darryl Philbin copied.",
            "significance": "medium",
            "significance_reason": "Marked MEDIUM because it kicks off a new initiative in a typically 12–18% savings category, but no dollars are committed yet.",
            "owner": "Marcus Patel (BX)",
            "due_date_hint": "today",
        },
        {
            "id": "ai-3",
            "description": "Re-introduce Stanley Hudson to the Iron Mountain rep (records management).",
            "significance": "medium",
            "significance_reason": "Marked MEDIUM because Stanley dropped the original intro; an easy save but no dollars at risk yet.",
            "owner": "Marcus Patel (BX)",
            "due_date_hint": "today",
        },
        {
            "id": "ai-4",
            "description": "Send Marsh and Lockton broker info to Stanley for Q4 insurance renewal.",
            "significance": "medium",
            "significance_reason": "Marked MEDIUM because November renewal needs broker engagement by July/August; no commitments yet.",
            "owner": "Marcus Patel (BX)",
            "due_date_hint": "this week",
        },
        {
            "id": "ai-5",
            "description": "Validate $80K Q2 office-supplies savings now that Staples migration is live.",
            "significance": "medium",
            "significance_reason": "Marked MEDIUM because savings are projected and need confirmation in reporting; not at risk.",
            "owner": "BX Spend Management team",
            "due_date_hint": "end of Q2",
        },
        {
            "id": "ai-6",
            "description": "Follow up in August on the three Dunder Mifflin regional offices still on local office-supply vendors.",
            "significance": "medium",
            "significance_reason": "Marked MEDIUM because incremental savings depend on onboarding the regional offices by end of Q3.",
            "owner": "Marcus Patel (BX)",
            "due_date_hint": "August",
        },
        {
            "id": "ai-7",
            "description": "Log Andy Bernard (Stamford branch manager) as a Dunder Mifflin contact for future reference.",
            "significance": "low",
            "significance_reason": "Marked LOW because it's relationship hygiene; no action depends on it.",
            "owner": "BX Spend Management team",
            "due_date_hint": None,
        },
        {
            "id": "ai-8",
            "description": "Note: telecom initiative remains parked at 2027 per Stanley's request.",
            "significance": "low",
            "significance_reason": "Marked LOW because it confirms an already-agreed decision; no new action.",
            "owner": "BX Spend Management team",
            "due_date_hint": None,
        },
        {
            "id": "ai-9",
            "description": "Note: Dunder Mifflin opened Stamford branch; relationship context only.",
            "significance": "low",
            "significance_reason": "Marked LOW because it's context for future calls, not actionable now.",
            "owner": "BX Spend Management team",
            "due_date_hint": None,
        },
    ],
    "salesforce_writes": [
        {
            "type": "opportunity_update",
            "id": "sfw-1",
            "opportunity_id": FREIGHT_OPP_ID,
            "opportunity_name": FREIGHT_OPP_NAME,
            "fields_to_update": {
                "StageName": "Qualification",
                "CloseDate": "2026-06-30",
                "Description": (
                    "Relay update: Freight RFP slipped six weeks (April → end of June). "
                    "Blocker: David Wallace (CFO) requesting one more pricing-validation round; "
                    "incumbent counter-offered. Stanley confirmed switch is committed — $340K "
                    "annual savings still on the table. Stanley asked for Brian Geraghty to "
                    "engage David Wallace directly to accelerate close."
                ),
            },
            "reason": "Stanley confirmed slip from end-April to end-June and the cause; push CloseDate, advance Stage off Prospecting, and capture the blocker + escalation ask in Description so Brian has context.",
        },
        {
            "type": "opportunity_update",
            "id": "sfw-2",
            "opportunity_id": OFFICE_OPP_ID,
            "opportunity_name": OFFICE_OPP_NAME,
            "fields_to_update": {
                "StageName": "Closed Won",
                "Amount": 80000,
                "Description": (
                    "Relay update: Staples preferred-agreement migration completed last week. "
                    "$80K projected annual savings to validate in Q2 reporting. Three regional "
                    "offices in the Southeast still on local vendors — follow up in August to "
                    "onboard before end of Q3."
                ),
            },
            "reason": "Migration completed per Stanley; close the initiative Won and lock in committed savings amount.",
        },
        {
            "type": "opportunity_create",
            "id": "sfw-3",
            "account_id": HERO_ACCOUNT_ID,
            "account_name": HERO_ACCOUNT_NAME,
            "name": "TEST-Dunder Mifflin — MRO Scoping",
            "stage": "Prospecting",
            "category": "MRO",
            "initiative_type": "Net-new Adoption",
            "projected_savings": None,
            "reason": "Stanley greenlit MRO scoping kickoff; create the initiative now so the discovery questionnaire attaches to a real record. Darryl Philbin is the operating stakeholder.",
        },
        {
            "type": "opportunity_create",
            "id": "sfw-4",
            "account_id": HERO_ACCOUNT_ID,
            "account_name": HERO_ACCOUNT_NAME,
            "name": "TEST-Dunder Mifflin — Insurance Broker Q4 Renewal",
            "stage": "Prospecting",
            "category": "Insurance",
            "initiative_type": "Vendor Switch",
            "projected_savings": None,
            "reason": "November renewal needs broker engagement starting July/August; create the initiative to track Marsh/Lockton intros.",
        },
        {
            "type": "task",
            "id": "sfw-5",
            "subject": "Schedule Brian + David Wallace call (freight RFP escalation)",
            "description": "$340K annual savings stalled six weeks past April deadline. Stanley explicitly asked for Brian to engage David Wallace. Propose times next week.",
            "priority": "High",
            "due_date": "2026-05-18",
            "owner_role": "BX SP Associate – Demo",
            "opportunity_match": FREIGHT_OPP_NAME,
            "contact_match": "TEST-Stanley Hudson",
        },
        {
            "type": "task",
            "id": "sfw-6",
            "subject": "Send MRO discovery questionnaire to Stanley Hudson (cc Darryl Philbin)",
            "description": "Kicks off MRO initiative. Darryl Philbin (VP Facilities) is the operating stakeholder.",
            "priority": "Normal",
            "due_date": "2026-05-15",
            "owner_role": "BX SP Associate – Demo",
            "opportunity_match": "TEST-Dunder Mifflin — MRO Scoping",
            "contact_match": "TEST-Stanley Hudson",
        },
        {
            "type": "task",
            "id": "sfw-7",
            "subject": "Re-introduce Iron Mountain rep to Stanley Hudson",
            "description": "Original intro was dropped; resend with brief context on records-management offering.",
            "priority": "Normal",
            "due_date": "2026-05-15",
            "owner_role": "BX SP Associate – Demo",
            "opportunity_match": None,
            "contact_match": "TEST-Stanley Hudson",
        },
        {
            "type": "task",
            "id": "sfw-8",
            "subject": "Send Marsh + Lockton broker info for Dunder Mifflin Q4 renewal",
            "description": "Policy renews November; brokers need to be engaged July/August.",
            "priority": "Normal",
            "due_date": "2026-05-22",
            "owner_role": "BX SP Associate – Demo",
            "opportunity_match": "TEST-Dunder Mifflin — Insurance Broker Q4 Renewal",
            "contact_match": "TEST-Stanley Hudson",
        },
        {
            "type": "task",
            "id": "sfw-9",
            "subject": "Follow up on three Dunder Mifflin regional offices (office supplies onboarding)",
            "description": "Three Southeast offices still on local vendors; target master agreement by end of Q3.",
            "priority": "Normal",
            "due_date": "2026-08-15",
            "owner_role": "BX SP Associate – Demo",
            "opportunity_match": OFFICE_OPP_NAME,
            "contact_match": "TEST-Stanley Hudson",
        },
        {
            "type": "contact_create",
            "id": "sfw-10",
            "account_id": HERO_ACCOUNT_ID,
            "account_name": HERO_ACCOUNT_NAME,
            "first_name": "TEST-Andy",
            "last_name": "Bernard",
            "role_hint": "Branch Manager — Stamford branch",
            "reason": "New hire mentioned for future reference; relationship context.",
        },
    ],
    "email_drafts": [
        {
            "id": "em-1",
            "to": "Stanley Hudson (Dunder Mifflin Paper Company, VP Procurement)",
            "subject": "Quick recap — today's check-in",
            "body": (
                "Hi Stanley,\n\n"
                "Quick recap from today:\n\n"
                "- Freight RFP: I'll set up a call between Brian and David Wallace this/next week to walk through the savings model.\n"
                "- MRO: discovery questionnaire heading your way today, with Darryl Philbin copied.\n"
                "- Iron Mountain: re-introduction going out today.\n"
                "- Insurance: I'll send Marsh and Lockton intros by end of week so we're set up for the November renewal.\n"
                "- Office supplies: nice work on the Staples migration — we'll track the $80K savings in your Q2 reporting and circle back in August on the three regional offices.\n\n"
                "Talk next month.\n\n"
                "Marcus"
            ),
            "tone": "warm-professional",
            "direction": "external",
        },
        {
            "id": "em-2",
            "to": "Brian Geraghty (MD)",
            "subject": "Dunder Mifflin freight RFP — need 30 min with their CFO",
            "body": (
                "Brian,\n\n"
                "Dunder Mifflin's freight RFP slipped six weeks (April → end of June). $340K in annual savings is committed in their model and they're still switching carriers, but their CFO David Wallace wants one more pricing-validation round.\n\n"
                "Stanley Hudson explicitly asked for you to walk David Wallace through the savings model — he said David respects senior BX engagement and it would accelerate close.\n\n"
                "Can I put 30 minutes on your calendar next week? I'll send proposed times.\n\n"
                "Marcus"
            ),
            "tone": "concise-internal",
            "direction": "internal",
        },
    ],
}
