import { useEffect, useState } from "react";
import { getIntegrationStatus } from "../api/integrations";
import type {
  IntegrationStatus,
  OutlookEvent,
  OutlookEventTranscriptPayload,
} from "../api/integrations";
import { listSavedAnalyses, loadSavedAnalysis } from "../api/client";
import type { SavedAnalysisPayload, SavedAnalysisSummary } from "../api/client";
import CalendarAgenda from "./CalendarAgenda";
import { maskUser } from "../utils/identity";

interface Props {
  onStartUpload: () => void;
  onStartReadaiPicker: () => void;
  onStartPaste: () => void;
  onStartCapture: () => void;
  onOutlookEventPicked: (
    payload: OutlookEventTranscriptPayload,
    event: OutlookEvent,
  ) => void;
  onLoadSavedAnalysis: (payload: SavedAnalysisPayload) => void;
  onManageConnections: () => void;
}

type SourceId = "readai" | "upload" | "paste" | "capture";

interface SourceTile {
  id: SourceId;
  num: string;
  title: string;
  sub: string;
  enabled: boolean;
  cta: string;
  hint: string;
}

const SOURCE_TILES: SourceTile[] = [
  {
    id: "readai",
    num: "01",
    title: "Read.ai meeting",
    sub: "Pull a recorded call's transcript.",
    hint: "",
    enabled: true,
    cta: "Browse",
  },
  {
    id: "upload",
    num: "02",
    title: "Upload a transcript",
    sub: "Drop a .txt or .vtt file.",
    hint: "",
    enabled: true,
    cta: "Choose",
  },
  {
    id: "paste",
    num: "03",
    title: "Paste notes",
    sub: "Type or paste a memo.",
    hint: "",
    enabled: true,
    cta: "Open",
  },
  {
    id: "capture",
    num: "04",
    title: "Photo of notes",
    sub: "Snap a notepad or whiteboard.",
    hint: "",
    enabled: true,
    cta: "Capture",
  },
];

export default function Dashboard({
  onStartUpload,
  onStartReadaiPicker,
  onStartPaste,
  onStartCapture,
  onOutlookEventPicked,
  onLoadSavedAnalysis,
  onManageConnections,
}: Props) {
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [statusErr, setStatusErr] = useState<string | null>(null);
  const [savedItems, setSavedItems] = useState<SavedAnalysisSummary[]>([]);
  const [loadingSavedId, setLoadingSavedId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getIntegrationStatus()
      .then((s) => {
        if (!cancelled) setStatus(s);
      })
      .catch((e) => {
        if (!cancelled) setStatusErr(e instanceof Error ? e.message : String(e));
      });
    listSavedAnalyses()
      .then((items) => {
        if (!cancelled) setSavedItems(items);
      })
      .catch(() => {
        /* non-fatal — the section just won't render */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSource = (id: SourceId) => {
    if (id === "readai") onStartReadaiPicker();
    else if (id === "upload") onStartUpload();
    else if (id === "paste") onStartPaste();
    else if (id === "capture") onStartCapture();
  };

  const handleSavedClick = async (id: string) => {
    setLoadingSavedId(id);
    try {
      const payload = await loadSavedAnalysis(id);
      onLoadSavedAnalysis(payload);
    } catch {
      setLoadingSavedId(null);
    }
  };

  return (
    <div>
      {/* HERO */}
      <section className="pb-12 mb-12 border-b border-bx-line max-w-3xl">
        <h1 className="font-serif text-[68px] leading-[0.96] tracking-tightest text-bx-ink">
          From a check‑in to{" "}
          <span className="italic font-normal">Salesforce</span>, in minutes.
        </h1>
        <p className="text-[17px] text-bx-ink2 leading-relaxed mt-7 max-w-2xl">
          Drop in a check‑in. Relay surfaces the action items that matter,
          drafts the Salesforce updates and follow‑up emails, and lands
          them in your org — with you in the loop.
        </p>
      </section>

      {/* CALENDAR AGENDA — primary action surface */}
      <CalendarAgenda
        outlook={status?.outlook}
        onPick={onOutlookEventPicked}
      />

      {/* RECENTLY PROCESSED — pre-baked saved analyses. Click → straight
          into the Wizard with the saved ProcessResponse + EntityMap. */}
      {savedItems.length > 0 && (
        <section className="mb-16">
          <div className="flex items-baseline justify-between mb-5">
            <h2 className="font-serif text-[24px] tracking-tightest text-bx-ink">
              Recently processed
            </h2>
            <div className="bx-eyebrow">Open instantly · no re‑analysis</div>
          </div>
          <ul className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {savedItems.map((s) => (
              <li key={s.id}>
                <button
                  type="button"
                  onClick={() => handleSavedClick(s.id)}
                  disabled={loadingSavedId !== null}
                  className={[
                    "w-full h-full text-left p-5 flex flex-col border bg-bx-surface",
                    // Hairline left edge that fills evergreen on hover — the
                    // one accent the resting card withholds.
                    "border-bx-line border-l-2 border-l-bx-line",
                    "hover:border-bx-ink hover:border-l-bx-accent hover:bg-bx-bg transition-colors duration-150",
                    "disabled:opacity-60 disabled:cursor-not-allowed",
                    "group",
                  ].join(" ")}
                >
                  <div className="flex items-baseline justify-between mb-2">
                    <span className="bx-eyebrow text-bx-accent">
                      {loadingSavedId === s.id ? "Loading…" : "Saved run"}
                    </span>
                    <span className="bx-stamp uppercase">
                      {s.processed_at
                        ? new Date(s.processed_at).toLocaleDateString(undefined, {
                            month: "short",
                            day: "numeric",
                          })
                        : "—"}
                      {s.duration_minutes ? ` · ${s.duration_minutes}m` : ""}
                    </span>
                  </div>
                  <div className="font-serif text-[18px] tracking-tightest text-bx-ink leading-tight mb-1">
                    {s.title}
                  </div>
                  {s.subtitle && (
                    <div className="text-[13px] text-bx-ink2 leading-snug">
                      {s.subtitle}
                    </div>
                  )}
                  {/* Shape-of-the-run footer: tells the audience what's inside
                      before they open it. The high-priority chip maps straight
                      to the significance rubric — the product's core thesis. */}
                  <div className="mt-auto pt-3 border-t border-bx-lineSoft flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5 text-[11px] text-bx-muted min-w-0">
                      <span className="whitespace-nowrap">
                        {s.action_item_count} action
                        {s.action_item_count === 1 ? "" : "s"}
                      </span>
                      {s.high_count > 0 && (
                        <span className="inline-flex items-center gap-1.5 text-bx-ink whitespace-nowrap">
                          <span
                            className="w-1.5 h-1.5 bg-bx-accent shrink-0"
                            aria-hidden
                          />
                          {s.high_count} high
                        </span>
                      )}
                      <span className="text-bx-line">·</span>
                      <span className="whitespace-nowrap">
                        {s.write_count} SF write
                        {s.write_count === 1 ? "" : "s"}
                      </span>
                    </div>
                    <span className="text-[10.5px] uppercase tracking-widestest font-medium text-bx-accent flex items-center gap-1 shrink-0">
                      Open
                      <span className="transition-transform group-hover:translate-x-1">
                        →
                      </span>
                    </span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* SOURCE TILES — secondary, "or start another way" */}
      <section className="mb-16">
        <div className="flex items-baseline justify-between mb-5">
          <h2 className="font-serif text-[22px] tracking-tightest text-bx-ink">
            Or start from another source
          </h2>
          <div className="bx-eyebrow">Read.ai · file · notes · photo</div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {SOURCE_TILES.map((t) => (
            <Tile key={t.id} tile={t} onClick={handleSource} />
          ))}
        </div>
      </section>

      {/* INTEGRATIONS */}
      <section>
        <div className="flex items-baseline justify-between mb-6">
          <h2 className="font-serif text-[28px] tracking-tightest text-bx-ink">
            Integrations
          </h2>
          <button
            type="button"
            onClick={onManageConnections}
            className="bx-eyebrow hover:text-bx-ink transition-colors"
          >
            Manage all →
          </button>
        </div>

        {statusErr ? (
          <div className="bx-card p-5 text-sm text-bx-alarm border-bx-alarm/40">
            Couldn't load integration status: {statusErr}
          </div>
        ) : (
          <div className="bx-card divide-y divide-bx-lineSoft">
            <IntegrationRow
              name="Read.ai"
              sub="Meeting transcripts"
              connected={!!status?.readai.connected}
              detail={
                status?.readai.connected
                  ? `Connected as ${maskUser(status.readai.user_email, status.readai.user_display)}`
                  : "Authorize Relay to read your meetings"
              }
              loading={status === null}
              onManage={onManageConnections}
            />
            <IntegrationRow
              name="Salesforce"
              sub="Accounts · Opportunities · Tasks · Contacts"
              connected={!!status?.salesforce.connected}
              detail={
                status?.salesforce.connected
                  ? status.salesforce.instance_url ?? "Connected"
                  : "Authorize Relay to read & write your org"
              }
              loading={status === null}
              onManage={onManageConnections}
            />
            <IntegrationRow
              name="Microsoft 365"
              sub="Outlook calendar · Email drafts"
              connected={!!status?.outlook.connected}
              detail={
                status?.outlook.connected
                  ? `Connected as ${maskUser(status.outlook.user_email, status.outlook.user_display)}`
                  : status?.outlook.status === "unconfigured"
                    ? "Needs Azure AD app registration (see outlook.py)"
                    : "Authorize Relay to read your calendar"
              }
              loading={status === null}
              onManage={onManageConnections}
            />
          </div>
        )}
      </section>
    </div>
  );
}

function Tile({
  tile,
  onClick,
}: {
  tile: SourceTile;
  onClick: (id: SourceId) => void;
}) {
  return (
    <button
      type="button"
      disabled={!tile.enabled}
      onClick={tile.enabled ? () => onClick(tile.id) : undefined}
      className={[
        "group text-left flex flex-col justify-between p-5 min-h-[140px] transition-all duration-150 border",
        tile.enabled
          ? "bg-bx-surface border-bx-line hover:border-bx-ink hover:bg-bx-bg cursor-pointer"
          : "bg-transparent border-bx-lineSoft opacity-55 cursor-not-allowed",
      ].join(" ")}
    >
      <div>
        <div className="font-serif text-[19px] tracking-tightest text-bx-ink leading-tight mb-1.5">
          {tile.title}
        </div>
        <div className="text-[12.5px] text-bx-muted leading-snug">
          {tile.sub}
        </div>
      </div>
      <div
        className={[
          "mt-4 text-[10.5px] uppercase tracking-widestest font-medium flex items-center justify-between",
          tile.enabled ? "text-bx-ink" : "text-bx-muted",
        ].join(" ")}
      >
        <span>{tile.cta}</span>
        {tile.enabled && (
          <span className="transition-transform group-hover:translate-x-1 text-bx-accent">
            →
          </span>
        )}
      </div>
    </button>
  );
}

function IntegrationRow({
  name,
  sub,
  connected,
  detail,
  loading,
  comingSoon,
  onManage,
}: {
  name: string;
  sub: string;
  connected: boolean;
  detail: string;
  loading: boolean;
  comingSoon?: boolean;
  onManage: () => void;
}) {
  return (
    <div className="flex items-center justify-between px-6 py-5 gap-6">
      <div className="flex items-center gap-5 min-w-0 flex-1">
        <span
          className={[
            "w-1.5 h-1.5 rounded-full shrink-0",
            loading
              ? "bg-bx-line"
              : connected
                ? "bg-bx-accent"
                : comingSoon
                  ? "bg-bx-line"
                  : "bg-bx-alarm/60",
          ].join(" ")}
          aria-hidden
        />
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline gap-2.5">
            <span className="font-serif text-[18px] tracking-tightest leading-none">
              {name}
            </span>
            {comingSoon && (
              <span className="bx-stamp uppercase">preview</span>
            )}
          </div>
          <div className="bx-eyebrow mt-1.5">{sub}</div>
          <div className="text-[13px] text-bx-ink2 mt-1.5 truncate">
            {loading ? (
              <span className="text-bx-muted">Checking…</span>
            ) : (
              detail
            )}
          </div>
        </div>
      </div>
      <button
        type="button"
        onClick={onManage}
        disabled={comingSoon}
        className={[
          "text-[11px] uppercase tracking-widestest font-medium px-4 py-2 border whitespace-nowrap transition-colors",
          comingSoon
            ? "border-bx-line text-bx-muted cursor-not-allowed opacity-60"
            : connected
              ? "border-bx-line text-bx-muted hover:text-bx-ink hover:border-bx-ink"
              : "border-bx-accent text-bx-accent hover:bg-bx-accent hover:text-bx-bg",
        ].join(" ")}
      >
        {connected ? "Manage" : comingSoon ? "Soon" : "Connect"}
      </button>
    </div>
  );
}
