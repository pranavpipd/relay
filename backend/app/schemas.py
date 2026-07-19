from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

Significance = Literal["high", "medium", "low"]


class SummaryBullet(BaseModel):
    text: str
    significance: Significance


class MeetingSummary(BaseModel):
    headline: str
    bullets: list[SummaryBullet]


class ActionItem(BaseModel):
    id: str
    description: str
    significance: Significance
    significance_reason: str
    owner: str
    due_date_hint: str | None = None


class TaskWrite(BaseModel):
    type: Literal["task"] = "task"
    id: str
    subject: str
    description: str
    priority: Literal["High", "Normal", "Low"]
    due_date: str | None = None
    owner_role: str
    opportunity_match: str | None = None
    contact_match: str | None = None


class OpportunityUpdate(BaseModel):
    type: Literal["opportunity_update"] = "opportunity_update"
    id: str
    opportunity_id: str
    opportunity_name: str
    fields_to_update: dict[str, str | int | float | None]
    reason: str


class OpportunityCreate(BaseModel):
    type: Literal["opportunity_create"] = "opportunity_create"
    id: str
    account_id: str
    account_name: str
    name: str
    stage: str
    category: str
    initiative_type: str
    projected_savings: float | None = None
    reason: str


class ContactCreate(BaseModel):
    type: Literal["contact_create"] = "contact_create"
    id: str
    account_id: str
    account_name: str
    first_name: str
    last_name: str
    role_hint: str
    reason: str


SalesforceWrite = Annotated[
    Union[TaskWrite, OpportunityUpdate, OpportunityCreate, ContactCreate],
    Field(discriminator="type"),
]


class EmailDraft(BaseModel):
    id: str
    to: str
    subject: str
    body: str
    tone: Literal["warm-professional", "concise-internal"]
    direction: Literal["external", "internal"]


class ConfirmedContact(BaseModel):
    """A single user-confirmed mapping from a name in the transcript to an SF Contact."""

    transcript_name: str  # the name as it appears in the transcript (e.g. "Stanley")
    sf_id: str            # Contact Id (003...)
    sf_name: str          # rendered Contact name as it lives in SF (e.g. "TEST-Stanley Hudson")
    sf_title: str | None = None


class ConfirmedAccount(BaseModel):
    """The SF Account the user confirmed this meeting is about."""

    sf_id: str
    sf_name: str


class ContactToCreate(BaseModel):
    """A participant the user explicitly marked 'Create as new contact'.

    The SF context block surfaces these to the agent as 'definitely emit a
    contact_create for each of these people under the picked Account' — so
    the agent doesn't second-guess (vs. participants who are simply absent
    from any list, which the agent decides about on its own based on the
    transcript content).
    """

    transcript_name: str
    role_hint: str | None = None


class ConfirmedOpportunity(BaseModel):
    """The SF Opportunity the user picked as the meeting's primary subject (optional)."""

    sf_id: str
    sf_name: str


class EntityMap(BaseModel):
    """User-confirmed mapping between transcript entities and Salesforce records.

    Produced by the /api/identify-entities flow + the Confirm Participants UI,
    consumed by /api/process to render an authoritative SF context block.
    """

    account: ConfirmedAccount
    primary_opportunity: ConfirmedOpportunity | None = None
    contacts: list[ConfirmedContact]
    contacts_to_create: list[ContactToCreate] = []


class ProcessRequest(BaseModel):
    transcript: str
    entity_map: EntityMap | None = None
    # User-selectable analysis depth. Mapped server-side in stream_extract:
    #   "quick"    → thinking disabled, ~10-20s (no streaming reasoning)
    #   "balanced" → adaptive thinking + effort=low, ~30-60s
    #   "deep"     → adaptive thinking + effort=high, ~2-4min
    # Default is "quick" so the demo's main flow is sub-minute. Audience can
    # toggle to "deep" if they want to see the agent reason at length.
    effort: Literal["quick", "balanced", "deep"] = "quick"


class IdentifyEntitiesRequest(BaseModel):
    transcript: str


class ExtractedParticipant(BaseModel):
    """One person the pass-1 agent identified in the transcript."""

    transcript_name: str  # exact name/handle as it appears
    role_hint: str | None = None  # e.g. "VP Procurement", "CFO"
    evidence: str | None = None  # short quote/context from the transcript


class ContactCandidate(BaseModel):
    """One SF Contact candidate suggested for a participant."""

    id: str
    name: str
    title: str | None = None
    account_id: str | None = None
    account_name: str | None = None


class OpportunityCandidate(BaseModel):
    """One open SF Opportunity under an Account, surfaced on the Confirm
    Participants screen so the user can optionally attach the meeting to a
    specific Opp ("primary opportunity"). The agent uses that hint to default
    action items / tasks to that Opp unless they're clearly about a different one.
    """

    id: str
    name: str
    stage: str | None = None
    amount: float | None = None
    close_date: str | None = None


class AccountCandidate(BaseModel):
    """One SF Account candidate suggested for the portco, with its contacts
    and open opportunities.

    `contacts` and `open_opportunities` are pre-fetched so the frontend can
    rank participant matches client-side and let the user optionally pick a
    primary Opp, avoiding extra round-trips.
    """

    id: str
    name: str
    industry: str | None = None
    contacts: list[ContactCandidate] = []
    open_opportunities: list[OpportunityCandidate] = []


class ParticipantMatch(BaseModel):
    participant: ExtractedParticipant
    candidates: list[ContactCandidate]


class IdentifyEntitiesResponse(BaseModel):
    """Result of /api/identify-entities — what the Confirm Participants screen renders."""

    portco_guess: str  # the company name the agent extracted from the transcript
    account_candidates: list[AccountCandidate]
    participants: list[ParticipantMatch]


class ProcessResponse(BaseModel):
    meeting_summary: MeetingSummary
    action_items: list[ActionItem]
    salesforce_writes: list[SalesforceWrite]
    email_drafts: list[EmailDraft]


class CommitRequest(BaseModel):
    meeting_summary: MeetingSummary
    approved_action_item_ids: list[str]
    approved_salesforce_writes: list[SalesforceWrite]
    approved_emails: list[EmailDraft]
    # User-confirmed entity_map from the Confirm screen. The analysis ran
    # WITHOUT an entity_map (parallel speculative mode), so the SF writes
    # may reference records by NAME instead of by SF Id. Commit uses this
    # map to resolve names → Ids and to fill in any "PENDING" account_ids.
    entity_map: EntityMap | None = None


class CommitResponse(BaseModel):
    ok: bool
    salesforce_record_urls: list[str]
    message: str
