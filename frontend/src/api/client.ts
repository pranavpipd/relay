import type {
  AccountCandidate,
  CommitDone,
  CommitRecord,
  CommitRequest,
  EffortLevel,
  EntityMap,
  IdentifyEntitiesResponse,
  ProcessResponse,
} from "../types";

export interface StreamProcessHandlers {
  onReasoning: (text: string) => void;
  onStatus?: (step: string) => void;
  onDone: (response: ProcessResponse) => void;
  onError: (message: string) => void;
}

/** Run the pass-1 entity extractor + SF search. ~10s end-to-end.
 *
 * Returns the candidate Accounts (each with its Contacts) + the participants
 * the agent identified. The Confirm Participants screen renders this and
 * lets the user assemble an EntityMap.
 */
export async function identifyEntities(
  transcript: string,
): Promise<IdentifyEntitiesResponse> {
  const res = await fetch("/api/identify-entities", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ transcript }),
  });
  if (!res.ok) {
    let detail = `identify-entities failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await res.json()) as IdentifyEntitiesResponse;
}

/** Result of POST /api/create-contact — an immediate idempotent SF Contact create. */
export interface CreateContactResult {
  id: string;
  name: string;
  title: string | null;
  account_id: string;
  url: string; // Lightning URL
  action: "created" | "reused";
}

/** Global Salesforce Contact search across ALL accounts. Used by the Confirm
 *  Participants screen when the per-account ranking surfaces the wrong person.
 *  Returns up to 10 candidates with their account context. */
export async function searchContacts(name: string) {
  const res = await fetch("/api/search-contacts", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    let detail = `search-contacts failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await res.json()) as { candidates: import("../types").ContactCandidate[] };
  return body.candidates;
}

/** Create a Contact in SF immediately. Idempotent: returns the existing
 *  contact (action="reused") if one already exists at the same
 *  (FirstName, LastName, AccountId). */
export async function createContact(args: {
  account_id: string;
  first_name: string;
  last_name: string;
  role_hint?: string | null;
  reason?: string | null;
}): Promise<CreateContactResult> {
  const res = await fetch("/api/create-contact", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(args),
  });
  if (!res.ok) {
    let detail = `create-contact failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  return (await res.json()) as CreateContactResult;
}

/** Fetch a single SF Account by Id with full context (Contacts + open Opps).
 *
 * Used by ConfirmEntities right after the user picks a Contact at an Account
 * that wasn't in the candidate list — we replace the placeholder
 * AccountCandidate (built from just the picked contact) with the real one so
 * opp selection + participant ranking under the new account work.
 *
 * Returns null if the account doesn't exist (or was just hard-deleted).
 */
export async function getAccountFull(account_id: string): Promise<AccountCandidate | null> {
  const res = await fetch("/api/account-full", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ account_id }),
  });
  if (!res.ok) {
    let detail = `account-full failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await res.json()) as { account: AccountCandidate | null };
  return body.account;
}

/** Free-text Salesforce Account search. Used by ConfirmEntities when the
 *  pass-1 agent didn't identify a portco (or its match returned nothing),
 *  and the user wants to manually pick the right Account.
 *
 *  Same candidate shape as identify-entities' account_candidates — each
 *  carries prefetched Contacts so the participant ranking still works
 *  client-side after the user picks.
 */
export async function searchAccounts(name: string): Promise<AccountCandidate[]> {
  const res = await fetch("/api/search-accounts", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    let detail = `search-accounts failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await res.json()) as { candidates: AccountCandidate[] };
  return body.candidates;
}

// Direct backend URL for the long-lived SSE call. Bypasses the Vite dev
// proxy, which doesn't reliably forward parallel POSTs while a streaming
// response is open. CORS is enabled on the backend for this origin.
//
// Env-aware so we can run a parallel "Stack B" instance on a different
// backend port (see vite.config.ts header for the recipe). Default points
// at the standard backend on :8000.
const BACKEND_DIRECT =
  (import.meta.env.VITE_BACKEND_DIRECT as string | undefined) ??
  "http://localhost:8000";

// ---- Saved analyses (pre-baked demo entries) ----

export interface SavedAnalysisSummary {
  id: string;
  title: string;
  subtitle: string | null;
  processed_at: string | null;
  duration_minutes: number | null;
  action_item_count: number;
  high_count: number;
  write_count: number;
}

/** Full saved payload — same shape the live pipeline would have produced
 *  through Identify + Extract, plus a frozen reasoning string. */
export interface SavedAnalysisPayload {
  id: string;
  title: string;
  subtitle: string | null;
  processed_at: string | null;
  duration_minutes: number | null;
  reasoning: string;
  entity_map: import("../types").EntityMap;
  process_response: import("../types").ProcessResponse;
}

export async function listSavedAnalyses(): Promise<SavedAnalysisSummary[]> {
  const r = await fetch("/api/saved-analyses");
  if (!r.ok) throw new Error(`saved-analyses list failed: ${r.status}`);
  const body = (await r.json()) as { analyses: SavedAnalysisSummary[] };
  return body.analyses;
}

export async function loadSavedAnalysis(id: string): Promise<SavedAnalysisPayload> {
  const r = await fetch(`/api/saved-analyses/${encodeURIComponent(id)}`);
  if (!r.ok) throw new Error(`saved-analysis load failed: ${r.status}`);
  return (await r.json()) as SavedAnalysisPayload;
}

/** Upload an image (handwritten / whiteboard note) and get back a normalized
 *  transcript-style text rendering. Backend uses Foundry Claude Sonnet 4.5
 *  vision to OCR + format. ~10-20s for a typical page.
 *
 *  Hits the backend directly (not the Vite proxy) because multipart bodies
 *  + the Foundry round-trip are long enough that proxies sometimes drop the
 *  connection, and we already have the CORS allow-list for :8000. */
export async function ocrPhotoToTranscript(file: File): Promise<string> {
  const form = new FormData();
  form.append("image", file);
  const res = await fetch(`${BACKEND_DIRECT}/api/ocr-photo`, {
    method: "POST",
    body: form,
    // Needed so the auth cookie flows across origin (5173 → 8000 in dev,
    // and across subdomains in prod).
    credentials: "include",
  });
  if (!res.ok) {
    let detail = `ocr-photo failed: ${res.status}`;
    try {
      const body = await res.json();
      if (body?.detail) detail = `${detail} — ${body.detail}`;
    } catch {
      /* ignore */
    }
    throw new Error(detail);
  }
  const body = (await res.json()) as { transcript: string };
  return body.transcript;
}

/** Stream the agent's reasoning + final ProcessResponse from /api/process.
 *
 * Server emits Server-Sent Events; we use fetch + ReadableStream because
 * EventSource is GET-only and we need the transcript in the body.
 * `entityMap` may be null for a speculative run that fires at T=0 (the
 * agent uses transcript-name references instead of SF Ids).
 * `effort` controls analysis depth (quick / balanced / deep). */
export async function streamProcess(
  transcript: string,
  entityMap: EntityMap | null,
  effort: EffortLevel,
  handlers: StreamProcessHandlers,
  opts?: { signal?: AbortSignal },
): Promise<void> {
  const res = await fetch(`${BACKEND_DIRECT}/api/process`, {
    method: "POST",
    headers: { "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify({ transcript, entity_map: entityMap, effort }),
    signal: opts?.signal,
    // Needed so the auth cookie flows across origin (5173 → 8000 in dev,
    // and across subdomains in prod).
    credentials: "include",
  });

  if (!res.ok || !res.body) {
    const detail = res.status ? `process failed: ${res.status}` : "process failed";
    handlers.onError(detail);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE frames are delimited by blank lines (\n\n).
    let sepIndex: number;
    while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      const parsed = parseFrame(frame);
      if (!parsed) continue;
      const { event, data } = parsed;
      try {
        if (event === "reasoning") {
          const payload = JSON.parse(data) as { text: string };
          handlers.onReasoning(payload.text);
        } else if (event === "status") {
          const payload = JSON.parse(data) as { step: string };
          handlers.onStatus?.(payload.step);
        } else if (event === "done") {
          const payload = JSON.parse(data) as ProcessResponse;
          handlers.onDone(payload);
        } else if (event === "error") {
          const payload = JSON.parse(data) as { message: string };
          handlers.onError(payload.message);
          return;
        }
      } catch (e) {
        handlers.onError(
          `Bad SSE payload for event=${event}: ${e instanceof Error ? e.message : String(e)}`,
        );
        return;
      }
    }
  }
}

function parseFrame(frame: string): { event: string; data: string } | null {
  let event = "message";
  const dataLines: string[] = [];
  for (const line of frame.split("\n")) {
    if (line.startsWith("event: ")) event = line.slice(7).trim();
    else if (line.startsWith("data: ")) dataLines.push(line.slice(6));
  }
  if (dataLines.length === 0) return null;
  return { event, data: dataLines.join("\n") };
}

export interface StreamCommitHandlers {
  /** Fired once per record as it's created / reused / updated / failed. */
  onRecord: (record: CommitRecord) => void;
  /** Fired once at the end with totals + final message. */
  onDone: (summary: CommitDone) => void;
  /** Fatal error (e.g. SF not connected). The stream stops after this fires. */
  onError: (message: string) => void;
}

/** Stream /api/commit's per-record SSE events. Same SSE parsing pattern as
 *  streamProcess; the audience watches Lightning URLs appear as each SF
 *  record lands. */
export async function streamCommit(
  payload: CommitRequest,
  handlers: StreamCommitHandlers,
  opts?: { signal?: AbortSignal },
): Promise<void> {
  const res = await fetch("/api/commit", {
    method: "POST",
    headers: { "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify(payload),
    signal: opts?.signal,
  });

  if (!res.ok || !res.body) {
    handlers.onError(res.status ? `commit failed: ${res.status}` : "commit failed");
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let sepIndex: number;
    while ((sepIndex = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sepIndex);
      buffer = buffer.slice(sepIndex + 2);
      const parsed = parseFrame(frame);
      if (!parsed) continue;
      const { event, data } = parsed;
      try {
        if (event === "record") {
          handlers.onRecord(JSON.parse(data) as CommitRecord);
        } else if (event === "done") {
          handlers.onDone(JSON.parse(data) as CommitDone);
        } else if (event === "error") {
          const payload = JSON.parse(data) as { message: string };
          handlers.onError(payload.message);
          return;
        }
      } catch (e) {
        handlers.onError(
          `Bad SSE payload for event=${event}: ${e instanceof Error ? e.message : String(e)}`,
        );
        return;
      }
    }
  }
}
