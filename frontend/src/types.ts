// Mirror of backend/app/schemas.py. Keep in sync manually.

export type Significance = "high" | "medium" | "low";

export interface SummaryBullet {
  text: string;
  significance: Significance;
}

export interface MeetingSummary {
  headline: string;
  bullets: SummaryBullet[];
}

export interface ActionItem {
  id: string;
  description: string;
  significance: Significance;
  significance_reason: string;
  owner: string;
  due_date_hint: string | null;
}

export interface TaskWrite {
  type: "task";
  id: string;
  subject: string;
  description: string;
  priority: "High" | "Normal" | "Low";
  due_date: string | null;
  owner_role: string;
  opportunity_match: string | null;
  contact_match: string | null;
}

export interface OpportunityUpdate {
  type: "opportunity_update";
  id: string;
  opportunity_id: string;
  opportunity_name: string;
  fields_to_update: Record<string, string | number | null>;
  reason: string;
}

export interface OpportunityCreate {
  type: "opportunity_create";
  id: string;
  account_id: string;
  account_name: string;
  name: string;
  stage: string;
  category: string;
  initiative_type: string;
  projected_savings: number | null;
  reason: string;
}

export interface ContactCreate {
  type: "contact_create";
  id: string;
  account_id: string;
  account_name: string;
  first_name: string;
  last_name: string;
  role_hint: string;
  reason: string;
}

export type SalesforceWrite =
  | TaskWrite
  | OpportunityUpdate
  | OpportunityCreate
  | ContactCreate;

export interface EmailDraft {
  id: string;
  to: string;
  subject: string;
  body: string;
  tone: "warm-professional" | "concise-internal";
  direction: "external" | "internal";
}

export interface ProcessResponse {
  meeting_summary: MeetingSummary;
  action_items: ActionItem[];
  salesforce_writes: SalesforceWrite[];
  email_drafts: EmailDraft[];
}

export interface CommitRequest {
  meeting_summary: MeetingSummary;
  approved_action_item_ids: string[];
  approved_salesforce_writes: SalesforceWrite[];
  approved_emails: EmailDraft[];
  /** User-confirmed entity_map. Commit uses it to resolve speculative
   *  name placeholders (e.g. "Freight RFP") into real SF Ids. */
  entity_map: EntityMap | null;
}

export interface CommitResponse {
  ok: boolean;
  salesforce_record_urls: string[];
  message: string;
}

/** One record event streamed from /api/commit as the SF writes happen. */
export interface CommitRecord {
  action: "created" | "reused" | "updated" | "failed";
  sobject: string; // "Opportunity" | "Contact" | "Task" — or the failing write type
  label: string; // human-readable record name (e.g. the Subject or Name)
  url: string | null; // Lightning URL, null on failure
  error: string | null;
}

/** Final summary event from /api/commit after every record has been processed. */
export interface CommitDone {
  ok: boolean;
  total_created: number;
  total_reused: number;
  total_updated: number;
  total_failed: number;
  message: string;
  salesforce_record_urls: string[];
}

// --- Entity resolution (pass-1) types ---
// Mirror of `IdentifyEntitiesResponse` + `EntityMap` in backend/app/schemas.py.

export interface ExtractedParticipant {
  transcript_name: string;
  role_hint: string | null;
  evidence: string | null;
}

export interface ContactCandidate {
  id: string;
  name: string;
  title: string | null;
  account_id: string | null;
  account_name: string | null;
}

export interface OpportunityCandidate {
  id: string;
  name: string;
  stage: string | null;
  amount: number | null;
  close_date: string | null;
}

export interface AccountCandidate {
  id: string;
  name: string;
  industry: string | null;
  contacts: ContactCandidate[];
  open_opportunities: OpportunityCandidate[];
}

export interface ParticipantMatch {
  participant: ExtractedParticipant;
  candidates: ContactCandidate[]; // currently empty server-side; ranked client-side
}

export interface IdentifyEntitiesResponse {
  portco_guess: string;
  account_candidates: AccountCandidate[];
  participants: ParticipantMatch[];
}

export interface ConfirmedContact {
  transcript_name: string;
  sf_id: string;
  sf_name: string;
  sf_title: string | null;
}

export interface ConfirmedAccount {
  sf_id: string;
  sf_name: string;
}

export interface ContactToCreate {
  transcript_name: string;
  role_hint: string | null;
}

export interface ConfirmedOpportunity {
  sf_id: string;
  sf_name: string;
}

/** Analysis depth the user picks before /api/process runs.
 *  quick    = no thinking, ~10-20s — for live demos where time matters
 *  balanced = adaptive thinking + low effort, ~30-60s — sweet spot
 *  deep     = adaptive thinking + high effort, ~2-4min — most rigorous
 */
export type EffortLevel = "quick" | "balanced" | "deep";

export interface EntityMap {
  account: ConfirmedAccount;
  primary_opportunity: ConfirmedOpportunity | null;
  contacts: ConfirmedContact[];
  contacts_to_create: ContactToCreate[];
}
