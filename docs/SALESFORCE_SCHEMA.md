# Salesforce Schema — Relay Demo Org

**Read after:** `CLAUDE.md`, `BUILD_PLAN.md`

This documents the seeded Salesforce structure for the demo. Your job is to script the seeding so a fresh org can be set up in minutes.

## Philosophy

Use standard Salesforce Sales Cloud objects wherever they're a clean fit. Add custom fields where procurement context demands it. **Avoid custom objects unless absolutely necessary** — every custom object adds setup complexity and slows the demo flow during the SF reveal moment.

## Objects used

### Account (standard, custom fields added)

Each `Account` represents a **portfolio company** underneath one of BX's partner GPs.

Custom fields to add:
- `Partner_GP__c` (Picklist) — which BX-invested PE firm owns this portco. Values: Sentinel, GTCR, Great Hill, Leonard Green, FTV Capital, Nautic Partners, AIP, etc. **Use anonymized stand-ins** like "Apex Partners," "Meridian Capital," "Northwind Partners," "Crescent Capital," "Linden Capital." Do not use real BX partner names.
- `Onboarding_Status__c` (Picklist) — Not Started / In Progress / Active / Mature
- `Annual_Spend_Under_Management__c` (Currency) — what they're putting through BX preferred vendors
- `Primary_Procurement_Contact__c` (Lookup to Contact)
- `Last_Touchpoint__c` (Date)

### Contact (standard)

People at the portcos. Procurement leads, CFOs, IT directors, ops VPs, etc. Each Account has 2-4 Contacts.

### Opportunity (standard, custom fields added — REPURPOSED as "Initiative")

An `Opportunity` in this org represents an **active procurement initiative** at a portco. Not a sales opportunity in the traditional sense — it's a piece of work the Spend Management team is pushing.

Custom fields to add:
- `Category__c` (Picklist) — Freight, Office Supplies, MRO, Telecom, Insurance, IT Hardware, Travel, Janitorial, Print, Packaging
- `Initiative_Type__c` (Picklist) — RFP, Conversion, Renewal, Vendor Switch, Net-new Adoption
- `Projected_Annual_Savings__c` (Currency)
- `Committed_Savings__c` (Currency)
- `Initiative_Status__c` (Picklist) — Scoping / Active RFP / Vendor Selected / Implementation / Live / Stalled
- `Blocker__c` (Long Text Area)
- `Stage` (standard, but use stages: Discovery → Scoping → RFP → Selection → Implementation → Live)

### Task (standard)

Native Tasks attached to Opportunities (for initiative-specific actions) or Accounts (for relationship-level actions). The agent creates these.

Default Task creation fields the agent fills:
- `Subject` (string)
- `Description` (rich text — include the significance_reason)
- `Priority` (High/Normal/Low — maps to significance HIGH/MEDIUM/LOW)
- `ActivityDate` (due date — defaults per significance tier)
- `OwnerId` (assigned to)
- `WhatId` (linked Opportunity or Account)
- `WhoId` (linked Contact if applicable)

Custom field:
- `Source__c` (Text) — set to "Relay" so we can filter to demo-created tasks later

### EmailMessage (standard)

The drafted follow-up emails get logged here, linked to the relevant Opportunity. Status: Draft.

Custom field:
- `Source__c` (Text) — set to "Relay"

### User (standard)

Pre-create a few Users to represent the BX team for task assignment:
- "BX SP Associate – Demo" (the primary user who runs the demo)
- "Firm VP – Blake" (fictional)
- "Firm MD – James" (fictional)

Don't use real names — use role labels so it's obvious in the demo that the agent is choosing the right level of seniority.

## Seed data: the portfolio companies

Create 15 Accounts with this rough distribution:

| Anonymized Name | Partner GP | Industry | Status | Annual Spend |
|---|---|---|---|---|
| Vertex Industrials | Apex Partners | Manufacturing | Active | $4.2M |
| Cascade Logistics | Apex Partners | Freight/3PL | Mature | $8.1M |
| Beacon Health Services | Meridian Capital | Healthcare | Active | $2.3M |
| Stratus Software | Meridian Capital | SaaS | In Progress | $1.8M |
| Granite Building Products | Meridian Capital | Building Materials | Mature | $5.7M |
| Pine Ridge Foods | Northwind Partners | Food & Bev | Active | $6.4M |
| Heritage Insurance Services | Northwind Partners | Insurance | In Progress | $1.1M |
| Atlas Auto Parts | Northwind Partners | Auto Aftermarket | Active | $3.9M |
| Sterling Office Solutions | Crescent Capital | B2B Services | Mature | $2.8M |
| Driftwood Hospitality | Crescent Capital | Hotels | Active | $4.6M |
| Copperline Energy | Linden Capital | Energy Services | Not Started | $0 |
| Magnolia Pharmaceuticals | Linden Capital | Pharma | Active | $3.2M |
| Riverstone Distribution | Apex Partners | Wholesale Distribution | Mature | $7.3M |
| Hawthorne Print & Packaging | Crescent Capital | Print | Active | $2.1M |
| Sterling Materials Group | Linden Capital | Industrial Materials | In Progress | $5.4M |

For each Account, create 2-3 Contacts (CFO, VP Procurement, IT Director, etc.) and 3-5 Opportunities representing initiatives in various stages.

## The "hero" account for the demo

The transcript will be a call with **one specific portco**. Make that portco's data extra-realistic:

- Pick one of the above (suggest **Cascade Logistics** — freight/3PL is a procurement-rich industry and the freight category is high-savings)
- Add detailed Contact records
- Add 4-5 Opportunities with realistic stage progression and history
- Add 15-20 historical Tasks completed in the last 90 days
- Add some EmailMessage history
- This is the account that lights up when the agent processes the transcript

## Seed script

Build `salesforce/seed.py` that:
1. Connects via simple-salesforce + OAuth
2. Wipes any existing demo data (filter on `Source__c = 'Relay'` for tasks, custom tag on accounts)
3. Creates all custom fields if not present (use Metadata API or assume manual setup — easier to manual since this is a one-time)
4. Creates all Accounts, Contacts, Opportunities per the table above
5. Creates the hero account's historical Tasks and EmailMessages
6. Outputs a JSON file `data/sf_seed_state.json` that the agent uses for context

The agent receives this JSON as part of its prompt context so it can resolve entities without making live SF read calls during the demo (which would slow it down). Live SF only happens on the WRITE side.

## What the agent reads from SF (live)

Nothing. For demo speed, the agent works off the cached `sf_seed_state.json`. The whole org fits comfortably in a system prompt.

## What the agent writes to SF (live)

- New Tasks
- New EmailMessage records (status Draft)
- Field updates on existing Opportunities (Stage, Initiative_Status__c, Blocker__c, Committed_Savings__c)

Writes happen on the wizard's final "Commit" button. They are batched and parallelized where possible.

## OAuth / connection

- Username-Password OAuth flow (simplest for a single-user demo dev org)
- Credentials in `.env`: `SF_USERNAME`, `SF_PASSWORD`, `SF_SECURITY_TOKEN`, `SF_DOMAIN` (test or login)
- Refresh token in the morning of the demo — set a calendar reminder
