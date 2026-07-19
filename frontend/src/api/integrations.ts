// Integration status + Read.ai live calls. Connect happens via direct browser
// navigation (see Connections.tsx) so cookies are scoped to :8000.

export interface IntegrationStatusItem {
  connected: boolean;
  status: "connected" | "disconnected" | "coming-soon" | "unconfigured";
  user_email: string | null;
  user_display: string | null;
  org_id: string | null;
  instance_url: string | null;
  last_refreshed_at: number | null;
  scope: string | null;
}

export interface IntegrationStatus {
  readai: IntegrationStatusItem;
  salesforce: IntegrationStatusItem;
  outlook: IntegrationStatusItem;
}

export interface OutlookEvent {
  id: string;
  subject: string;
  start: string | null;
  end: string | null;
  organizer: string | null;
  is_online: boolean;
  web_link: string | null;
  body_preview: string | null;
}

export interface OutlookEventTranscriptPayload {
  id: string;
  subject: string;
  transcript: string;
}

export interface SalesforceIdentity {
  user_id: string | null;
  username: string | null;
  display_name: string | null;
  organization_id: string | null;
  organization_name: string | null;
  profile_name: string | null;
  role_name: string | null;
  timezone: string | null;
  instance_url: string | null;
}

export interface SalesforceRecord {
  id: string;
  name: string;
  sobject_type: string;
  record_url: string | null;
}

export interface MeetingSummary {
  id: string;
  title: string;
  start_time: string | null;
  duration_minutes: number | null;
  owner: string | null;
  report_url: string | null;
}

export async function getIntegrationStatus(): Promise<IntegrationStatus> {
  const r = await fetch("/api/integrations/status");
  if (!r.ok) throw new Error(`status failed: ${r.status}`);
  return (await r.json()) as IntegrationStatus;
}

export async function disconnectReadai(): Promise<void> {
  const r = await fetch("/api/integrations/readai/disconnect", { method: "POST" });
  if (!r.ok) throw new Error(`disconnect failed: ${r.status}`);
}

export async function listReadaiMeetings(): Promise<MeetingSummary[]> {
  const r = await fetch("/api/integrations/readai/meetings");
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await r.json()) as { meetings: MeetingSummary[] };
  return body.meetings;
}

export interface MeetingTranscriptPayload {
  id: string;
  title: string;
  transcript: string;
  summary: string | null;
}

export async function getReadaiTranscript(
  meetingId: string,
): Promise<MeetingTranscriptPayload> {
  const r = await fetch(
    `/api/integrations/readai/meeting/${encodeURIComponent(meetingId)}/transcript`,
  );
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await r.json()) as MeetingTranscriptPayload;
}

// Full-page navigation — required so the signed state cookie lives on :8000.
export function startReadaiConnect(): void {
  window.location.href = "http://localhost:8000/api/integrations/readai/connect";
}

export function startSalesforceConnect(): void {
  window.location.href = "http://localhost:8000/api/integrations/salesforce/connect";
}

export async function disconnectSalesforce(): Promise<void> {
  const r = await fetch("/api/integrations/salesforce/disconnect", { method: "POST" });
  if (!r.ok) throw new Error(`SF disconnect failed: ${r.status}`);
}

export async function getSalesforceIdentity(): Promise<SalesforceIdentity> {
  const r = await fetch("/api/integrations/salesforce/whoami");
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await r.json()) as SalesforceIdentity;
}

export function startOutlookConnect(): void {
  window.location.href = "http://localhost:8000/api/integrations/outlook/connect";
}

export async function disconnectOutlook(): Promise<void> {
  const r = await fetch("/api/integrations/outlook/disconnect", { method: "POST" });
  if (!r.ok) throw new Error(`Outlook disconnect failed: ${r.status}`);
}

export async function listOutlookEvents(): Promise<OutlookEvent[]> {
  const r = await fetch("/api/integrations/outlook/events");
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await r.json()) as { events: OutlookEvent[] };
  return body.events;
}

export interface OutlookDraftResult {
  id: string;
  web_link: string | null;
  open_url: string;
}

/** Push one email draft to the signed-in user's Outlook Drafts folder.
 *  Does NOT send. Returns a Graph webLink that opens the draft directly. */
export async function pushOutlookDraft(args: {
  to: string;
  subject: string;
  body: string;
}): Promise<OutlookDraftResult> {
  const r = await fetch("/api/integrations/outlook/draft", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await r.json()) as OutlookDraftResult;
}

export async function getOutlookTranscript(
  eventId: string,
): Promise<OutlookEventTranscriptPayload> {
  const r = await fetch(
    `/api/integrations/outlook/event/${encodeURIComponent(eventId)}/transcript`,
  );
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await r.json()) as OutlookEventTranscriptPayload;
}

export async function getSalesforceRecent(): Promise<SalesforceRecord[]> {
  const r = await fetch("/api/integrations/salesforce/recent");
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      if (j?.detail) detail = j.detail;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await r.json()) as { records: SalesforceRecord[] };
  return body.records;
}
