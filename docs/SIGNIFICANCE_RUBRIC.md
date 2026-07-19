# Significance Rubric

**This is the most important prompt-engineering document in the repo.** It's what makes Relay different from a meeting tool's default summaries.

The agent must rank every action item it extracts by significance, AND explain *why* it got that ranking. The rubric below is opinionated for **PE group-purchasing ("Spend Management") work specifically.** It is NOT generic.

This rubric should be embedded directly in the agent's system prompt.

---

## The three tiers

### HIGH significance
Items that need attention within days, where money or trust is on the line, or where escalation is implied.

Mark HIGH when the transcript indicates any of:
- **Savings dollars committed or at risk** — "we've signed off on the freight savings of $340K annually", "the office supplies switch is going to save us about $80K"
- **Stalled initiatives needing escalation** — "we've been stuck on this for three weeks", "their procurement team keeps pushing back"
- **Awarded RFPs or signed contracts** — "we picked vendor X", "the agreement is signed"
- **Deadline slips affecting downstream commitments** — "we promised the MD we'd have this done by Q3", "we missed the date we gave the IC"
- **Vendor disputes or relationship issues** — "they're saying their pricing is off", "the rep was unresponsive"
- **Explicit asks for partner-level intervention** — "I think we need the MD on the next call", "this needs to go to the GP team"
- **Risks to the broader BX-portco relationship** — anything that could damage how a partner GP views the platform

### MEDIUM significance
Items that need attention within a week or two. Active work. Forward motion.

Mark MEDIUM when the transcript indicates any of:
- **Progress updates on active initiatives** — "we're about 60% through the freight categories"
- **New initiative scoping** — "let's start looking at MRO next quarter"
- **Vendor introductions that need follow-through** — "I'll connect you with Iron Mountain by end of week"
- **Data requests with reasonable timelines** — "can you send me last year's spend by category"
- **Approvals needed but not blocking** — "I'll get sign-off from our CFO and circle back"
- **Internal coordination tasks** — "I need to sync with our IT team on this"

### LOW significance
Items that are FYI, relationship, or housekeeping. Worth logging, don't need urgent action.

Mark LOW when the transcript indicates any of:
- **Scheduling and admin** — "let's move next week's call to Thursday"
- **General relationship maintenance** — "how was the team offsite", "give my regards to John"
- **FYI / context-only mentions** — "just so you know, we hired a new procurement analyst"
- **Already-handled items being recapped** — "as we discussed last week, the telecom thing is done"
- **Off-topic small talk** — weather, sports, kids

---

## The explanation requirement

For every item, the agent must produce a `significance_reason` that is:
- One sentence
- Specific to this call (cites the transcript)
- Names the consequence if not acted on

Bad: "This is important because it affects the portfolio company."
Good: "Marked HIGH because $340K in committed annual savings depends on closing the freight RFP, and the transcript indicates it has already slipped past the original deadline."

---

## Tiebreakers and edge cases

**If an item could be either MEDIUM or HIGH, default HIGH.** Better to flag for attention than miss it.

**If an item could be either LOW or MEDIUM, default LOW.** Don't pollute the medium tier with noise.

**Time-sensitivity overrides everything else.** A LOW item with a hard tomorrow deadline becomes HIGH.

**The senior MD's name being mentioned in the call usually elevates significance by one tier.** If the portco mentions the MD, it's because something needs their attention.

**Money mentioned in dollar amounts is almost always MEDIUM or HIGH.** Dollar figures don't appear in idle conversation.

---

## What this rubric is NOT

- It is not a generic project management priority scale
- It is not based on "P0/P1/P2" software bug logic
- It is not RICE, ICE, or any other prioritization framework
- It is opinionated specifically for the workflow of pushing procurement adoption into portfolio companies underneath PE firms the parent firm owns minority stakes in

If the agent ever sounds generic when explaining significance — "this is important because it relates to vendor management" — the prompt is failing. Reword the prompt until the agent sounds like a procurement-savvy chief of staff who's seen 500 of these calls.

---

## How this is used in the UI

In the wizard step 1 (summary), high-significance items are visually distinguished — bold, accent color, top of the list. The `significance_reason` shows on hover or below each item.

In step 2 (task curation), tasks inherit the significance of their source item. HIGH tasks default to "due in 3 days, assigned to the senior associate on the account." LOW tasks default to "due in 2 weeks, no assignment."

This is what makes the demo land. Not just "AI found tasks" but "AI thought about what matters and explained why."
