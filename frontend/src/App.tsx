import { useEffect, useMemo, useRef, useState } from "react";
import Dashboard from "./components/Dashboard";
import Upload from "./components/Upload";
import MeetingPicker from "./components/MeetingPicker";
import PasteNotes from "./components/PasteNotes";
import Capture from "./components/Capture";
import OutlookPicker from "./components/OutlookPicker";
import Processing from "./components/Processing";
import Wizard from "./components/Wizard";
import Confirmation from "./components/Confirmation";
import Connections from "./components/Connections";
import ConfirmEntities from "./components/ConfirmEntities";
import Identifying from "./components/Identifying";
import AgentMap from "./components/AgentMap";
import Login from "./components/Login";
import Stepper, { type FlowStep } from "./components/Stepper";
import { identifyEntities, streamCommit, streamProcess } from "./api/client";
import type {
  MeetingSummary,
  MeetingTranscriptPayload,
} from "./api/integrations";
import type {
  CommitDone,
  CommitRecord,
  EmailDraft,
  EntityMap,
  IdentifyEntitiesResponse,
  ProcessResponse,
} from "./types";

type Screen =
  | "landing"
  | "upload"
  | "picker"
  | "outlook"
  | "paste"
  | "capture"
  | "identifying"
  | "confirm"
  | "processing"
  | "wizard"
  | "done"
  | "connections"
  | "agents";

type Flash = { kind: "success" | "error"; message: string } | null;

type AnalysisStatus = "idle" | "streaming" | "done" | "error";

function readInitialFromUrl(): { screen: Screen | null; flash: Flash } {
  const params = new URLSearchParams(window.location.search);
  const screen = (params.get("screen") as Screen | null) || null;
  let flash: Flash = null;
  const readai = params.get("readai");
  const sf = params.get("salesforce");
  if (readai === "connected") {
    flash = { kind: "success", message: "Read.ai connected." };
  } else if (readai === "error") {
    const reason = params.get("reason") || "unknown error";
    flash = { kind: "error", message: `Read.ai connect failed: ${reason}` };
  } else if (sf === "connected") {
    flash = { kind: "success", message: "Salesforce connected." };
  } else if (sf === "error") {
    const reason = params.get("reason") || "unknown error";
    flash = { kind: "error", message: `Salesforce connect failed: ${reason}` };
  }
  return { screen, flash };
}

function stripUrlParams() {
  const url = new URL(window.location.href);
  ["screen", "readai", "salesforce", "reason"].forEach((k) => url.searchParams.delete(k));
  window.history.replaceState({}, "", url.toString());
}

type GateState =
  | { kind: "checking" }
  | { kind: "open" } // gate disabled OR already authenticated
  | { kind: "locked" };

async function fetchGateStatus(): Promise<GateState> {
  try {
    const r = await fetch("/api/gate/status", { credentials: "include" });
    if (!r.ok) return { kind: "open" }; // fail open in dev — backend missing
    const body = (await r.json()) as { enabled: boolean; authenticated: boolean };
    if (!body.enabled) return { kind: "open" };
    return body.authenticated ? { kind: "open" } : { kind: "locked" };
  } catch {
    return { kind: "open" };
  }
}

export default function App() {
  const initial = readInitialFromUrl();
  const [screen, setScreen] = useState<Screen>(initial.screen ?? "landing");
  const [flash, setFlash] = useState<Flash>(initial.flash);
  const [gate, setGate] = useState<GateState>({ kind: "checking" });

  // Bootstrap: check the gate before rendering anything.
  useEffect(() => {
    fetchGateStatus().then(setGate);
  }, []);

  // Pipeline inputs / identify result.
  const [identifyResult, setIdentifyResult] =
    useState<IdentifyEntitiesResponse | null>(null);
  const [entityMap, setEntityMap] = useState<EntityMap | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Analysis state — fires ONCE at T=0 alongside identify, never restarted.
  const [analysisStatus, setAnalysisStatus] = useState<AnalysisStatus>("idle");
  const [analysisReasoning, setAnalysisReasoning] = useState<string>("");
  const [analysisPayload, setAnalysisPayload] = useState<ProcessResponse | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);
  const analysisAbortRef = useRef<AbortController | null>(null);

  // Wizard / commit state.
  const [data, setData] = useState<ProcessResponse | null>(null);
  const [approvedItemIds, setApprovedItemIds] = useState<Set<string>>(new Set());
  const [approvedWriteIds, setApprovedWriteIds] = useState<Set<string>>(new Set());
  const [emails, setEmails] = useState<EmailDraft[]>([]);
  const [commitRecords, setCommitRecords] = useState<CommitRecord[]>([]);
  const [commitDone, setCommitDone] = useState<CommitDone | null>(null);
  const [commitError, setCommitError] = useState<string | null>(null);

  useEffect(() => {
    stripUrlParams();
  }, []);

  const cancelAnalysis = () => {
    analysisAbortRef.current?.abort();
    analysisAbortRef.current = null;
  };

  const reset = () => {
    cancelAnalysis();
    setScreen("landing");
    setIdentifyResult(null);
    setEntityMap(null);
    setError(null);
    setAnalysisStatus("idle");
    setAnalysisReasoning("");
    setAnalysisPayload(null);
    setAnalysisError(null);
    setData(null);
    setApprovedItemIds(new Set());
    setApprovedWriteIds(new Set());
    setEmails([]);
    setCommitRecords([]);
    setCommitDone(null);
    setCommitError(null);
  };

  // Fire the analysis (pass-2 extract) in the background. Runs ONCE per
  // transcript pick — never restarted. Uses entity_map=null so the backend
  // returns transcript-grounded names; commit.py resolves names → SF Ids
  // later using the user-confirmed entity_map.
  const startAnalysis = (transcriptText: string) => {
    cancelAnalysis();
    const ctrl = new AbortController();
    analysisAbortRef.current = ctrl;
    setAnalysisStatus("streaming");
    setAnalysisReasoning("");
    setAnalysisPayload(null);
    setAnalysisError(null);
    streamProcess(
      transcriptText,
      null,           // no entity_map — speculative run
      "balanced",     // user spec: medium analysis, always
      {
        onReasoning: (chunk) =>
          setAnalysisReasoning((prev) => prev + chunk),
        onDone: (result) => {
          setAnalysisPayload(result);
          setAnalysisStatus("done");
        },
        onError: (message) => {
          setAnalysisError(message);
          setAnalysisStatus("error");
        },
      },
      { signal: ctrl.signal },
    ).catch((e) => {
      if (e instanceof DOMException && e.name === "AbortError") return;
      setAnalysisError(e instanceof Error ? e.message : String(e));
      setAnalysisStatus("error");
    });
  };

  // Read.ai picker → straight into the pipeline (no preview screen).
  const handleMeetingPicked = (
    payload: MeetingTranscriptPayload,
    _meeting: MeetingSummary,
  ) => {
    void handleUpload(payload.transcript);
  };

  // Outlook picker → same shape: feed the event-as-transcript text in.
  const handleOutlookEvent = (payload: { transcript: string }) => {
    void handleUpload(payload.transcript);
  };

  // "Recently processed" dashboard card click → jump STRAIGHT to the
  // Wizard with the pre-baked ProcessResponse + EntityMap. Used during
  // demos to show a completed analysis without waiting ~45s for live
  // Identify + Extract. Skips Identifying / Confirm / Processing entirely.
  const handleLoadSavedAnalysis = (
    saved: import("./api/client").SavedAnalysisPayload,
  ) => {
    setIdentifyResult(null);
    setError(null);
    setEntityMap(saved.entity_map);
    setAnalysisReasoning(saved.reasoning || "");
    setAnalysisStatus("done");
    setAnalysisPayload(saved.process_response);
    goToWizard(saved.process_response);
  };

  // Pick a transcript →
  //   T=0   fire BOTH identify AND analysis in parallel.
  //   T=~8s identify completes → navigate to Confirm.
  //   T=??  analysis completes (independently). Continue button uses
  //         whatever state analysis is in.
  const handleUpload = async (incoming: string) => {
    setIdentifyResult(null);
    setError(null);
    setEntityMap(null);
    setScreen("identifying");

    // Kick off analysis BEFORE awaiting identify so it actually runs in
    // parallel. The fetch hits backend directly (not Vite proxy) so the
    // long-lived SSE response doesn't block the identify POST.
    startAnalysis(incoming);

    try {
      const result = await identifyEntities(incoming);
      setIdentifyResult(result);
      setScreen("confirm");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setScreen("upload");
    }
  };

  // User confirmed entities → save the map and route to wizard or
  // processing based on whether analysis is done yet. CRITICAL: do NOT
  // re-fire analysis. The user spec was explicit: it runs once.
  const handleConfirmEntities = (confirmed: EntityMap) => {
    setEntityMap(confirmed);
    setError(null);
    if (analysisStatus === "done" && analysisPayload) {
      goToWizard(analysisPayload);
      return;
    }
    if (analysisStatus === "error") {
      setError(analysisError ?? "Analysis failed.");
      return;
    }
    // Still streaming → wait on the Processing screen.
    setScreen("processing");
  };

  const goToWizard = (result: ProcessResponse) => {
    setData(result);
    setApprovedItemIds(new Set(result.action_items.map((i) => i.id)));
    setApprovedWriteIds(new Set(result.salesforce_writes.map((w) => w.id)));
    setEmails(result.email_drafts);
    setScreen("wizard");
  };

  // While we're on the Processing screen waiting for analysis to finish,
  // auto-advance to the wizard the moment it lands.
  useEffect(() => {
    if (screen !== "processing") return;
    if (analysisStatus === "done" && analysisPayload) {
      const t = window.setTimeout(() => goToWizard(analysisPayload), 800);
      return () => window.clearTimeout(t);
    }
    if (analysisStatus === "error") {
      setError(analysisError ?? "Analysis failed.");
      setScreen("confirm");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [screen, analysisStatus, analysisPayload, analysisError]);

  const handleCommit = async () => {
    if (!data) return;
    const approvedWrites = data.salesforce_writes.filter((w) => approvedWriteIds.has(w.id));

    setCommitRecords([]);
    setCommitDone(null);
    setCommitError(null);
    setScreen("done");

    await streamCommit(
      {
        meeting_summary: data.meeting_summary,
        approved_action_item_ids: Array.from(approvedItemIds),
        approved_salesforce_writes: approvedWrites,
        approved_emails: emails,
        entity_map: entityMap,
      },
      {
        onRecord: (r) => setCommitRecords((prev) => [...prev, r]),
        onDone: (summary) => setCommitDone(summary),
        onError: (message) => setCommitError(message),
      },
    );
  };

  // Stepper mapping. Landing + Connections are off-flow.
  const currentStep: FlowStep | null = useMemo(() => {
    switch (screen) {
      case "upload":
      case "picker":
      case "outlook":
      case "paste":
      case "capture":
        return "source";
      case "identifying":
        return "identify";
      case "confirm":
        return "assign";
      case "processing":
      case "wizard":
        return "review";
      case "done":
        return "commit";
      default:
        return null;
    }
  }, [screen]);

  const body = useMemo(() => {
    switch (screen) {
      case "landing":
        return (
          <Dashboard
            onStartUpload={() => setScreen("upload")}
            onStartReadaiPicker={() => setScreen("picker")}
            onStartPaste={() => setScreen("paste")}
            onStartCapture={() => setScreen("capture")}
            onOutlookEventPicked={handleOutlookEvent}
            onLoadSavedAnalysis={handleLoadSavedAnalysis}
            onManageConnections={() => setScreen("connections")}
          />
        );
      case "upload":
        return <Upload onTranscript={handleUpload} error={error} onBack={reset} />;
      case "picker":
        return <MeetingPicker onMeetingPicked={handleMeetingPicked} onBack={reset} />;
      case "outlook":
        return <OutlookPicker onTranscript={handleOutlookEvent} onBack={reset} />;
      case "paste":
        return <PasteNotes onTranscript={handleUpload} error={error} onBack={reset} />;
      case "capture":
        return <Capture onTranscript={handleUpload} error={error} onBack={reset} />;
      case "identifying":
        return <Identifying />;
      case "confirm":
        if (!identifyResult) return null;
        return (
          <ConfirmEntities
            result={identifyResult}
            analysisStatus={analysisStatus}
            onConfirm={handleConfirmEntities}
            onBack={() => setScreen("upload")}
          />
        );
      case "processing":
        return (
          <Processing
            reasoning={analysisReasoning}
            done={analysisStatus === "done"}
            entityMap={entityMap}
          />
        );
      case "wizard":
        if (!data) return null;
        return (
          <Wizard
            data={data}
            reasoning={analysisReasoning}
            approvedItemIds={approvedItemIds}
            setApprovedItemIds={setApprovedItemIds}
            approvedWriteIds={approvedWriteIds}
            setApprovedWriteIds={setApprovedWriteIds}
            emails={emails}
            setEmails={setEmails}
            onCommit={handleCommit}
            onCancel={reset}
          />
        );
      case "done":
        return (
          <Confirmation
            records={commitRecords}
            done={commitDone}
            error={commitError}
            onReset={reset}
          />
        );
      case "connections":
        return <Connections initialFlash={flash} clearFlash={() => setFlash(null)} />;
      case "agents":
        return <AgentMap />;
    }
  }, [
    screen,
    data,
    approvedItemIds,
    approvedWriteIds,
    emails,
    commitRecords,
    commitDone,
    commitError,
    error,
    flash,
    analysisStatus,
    analysisReasoning,
    identifyResult,
    entityMap,
  ]);

  // Gate: render the login screen instead of the app shell when locked.
  // While checking, render a near-empty paper background so we don't flash
  // the app and then yank it. The check is ~100ms.
  if (gate.kind === "checking") {
    return (
      <div className="min-h-full flex flex-col bx-paper">
        <div className="h-[3px] bg-bx-accent" aria-hidden />
      </div>
    );
  }
  if (gate.kind === "locked") {
    return (
      <Login
        onAuthenticated={() => {
          // Re-fetch authoritatively, then reveal the app.
          fetchGateStatus().then(setGate);
        }}
      />
    );
  }

  return (
    <div className="min-h-full flex flex-col bx-paper">
      {/* Hairline accent strip — institutional letterpress feel. */}
      <div className="h-[3px] bg-bx-accent" aria-hidden />
      <header className="border-b border-bx-line bg-bx-bg">
        <div className="max-w-shell mx-auto px-8 py-5 flex items-center justify-between">
          <button
            onClick={reset}
            className="group flex items-center gap-3 text-left"
            aria-label="Relay home"
          >
            {/* Monogram plate — "Relay" in Fraunces, tight tracking. */}
            <span
              className="inline-flex items-center justify-center w-12 h-10 bg-bx-ink text-bx-bg font-serif text-[15px] leading-none font-medium"
              style={{ letterSpacing: "0.06em" }}
            >
              Relay
            </span>
            <span className="leading-tight">
              <span className="block font-serif text-[22px] tracking-tightest text-bx-ink font-medium">
                Relay
              </span>
              <span className="block bx-eyebrow mt-0.5">
                Procurement intelligence
              </span>
            </span>
          </button>
          <nav className="flex items-center gap-8">
            <button
              onClick={() => setScreen("agents")}
              className={[
                "text-[11px] uppercase tracking-widestest font-medium transition-colors",
                screen === "agents"
                  ? "text-bx-accent border-b border-bx-accent pb-0.5"
                  : "text-bx-muted hover:text-bx-ink",
              ].join(" ")}
            >
              How it works
            </button>
            <button
              onClick={() => setScreen("connections")}
              className={[
                "text-[11px] uppercase tracking-widestest font-medium transition-colors",
                screen === "connections"
                  ? "text-bx-accent border-b border-bx-accent pb-0.5"
                  : "text-bx-muted hover:text-bx-ink",
              ].join(" ")}
            >
              Connections
            </button>
          </nav>
        </div>
      </header>
      {currentStep && <Stepper current={currentStep} />}
      <main className="flex-1">
        <div className="max-w-shell mx-auto px-8 py-12">{body}</div>
      </main>
      <footer className="border-t border-bx-line mt-8">
        <div className="max-w-shell mx-auto px-8 py-5 flex items-center justify-between">
          <div className="bx-eyebrow">
            Relay · procurement intelligence
          </div>
          <div className="bx-stamp">
            private demo · do not redistribute
          </div>
        </div>
      </footer>
    </div>
  );
}
