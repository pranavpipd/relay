import { useCallback, useEffect, useState } from "react";
import {
  getOutlookTranscript,
  listOutlookEvents,
  startOutlookConnect,
} from "../api/integrations";
import type {
  IntegrationStatusItem,
  OutlookEvent,
  OutlookEventTranscriptPayload,
} from "../api/integrations";

interface Props {
  /** Outlook integration status. We only fetch events when connected. */
  outlook: IntegrationStatusItem | undefined;
  /** Fire when the user clicks an event row — same handoff as OutlookPicker
   *  uses. The Dashboard wires this to the same handleUpload pipeline so
   *  the row click goes straight into Identify + Extract. */
  onPick: (payload: OutlookEventTranscriptPayload, event: OutlookEvent) => void;
}

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "loaded"; events: OutlookEvent[] }
  | { kind: "error"; message: string };

export default function CalendarAgenda({ outlook, onPick }: Props) {
  const [state, setState] = useState<State>({ kind: "idle" });
  const [busyId, setBusyId] = useState<string | null>(null);
  const [pickErr, setPickErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    setState({ kind: "loading" });
    try {
      const events = await listOutlookEvents();
      setState({ kind: "loaded", events });
    } catch (e) {
      setState({
        kind: "error",
        message: e instanceof Error ? e.message : String(e),
      });
    }
  }, []);

  useEffect(() => {
    if (outlook?.connected) load();
  }, [outlook?.connected, load]);

  const handlePick = async (e: OutlookEvent) => {
    setBusyId(e.id);
    setPickErr(null);
    try {
      const payload = await getOutlookTranscript(e.id);
      onPick(payload, e);
    } catch (err) {
      setPickErr(err instanceof Error ? err.message : String(err));
      setBusyId(null);
    }
  };

  // --- Not connected → connect cta -----------------------------------------
  if (outlook && !outlook.connected && outlook.status !== "unconfigured") {
    return (
      <section className="mb-14">
        <Header />
        <div className="bx-card p-8 max-w-2xl">
          <div className="font-serif text-[24px] tracking-tightest text-bx-ink mb-2">
            Connect Microsoft 365 to see your calendar here.
          </div>
          <p className="text-[14px] text-bx-ink2 mb-5 leading-relaxed max-w-md">
            Sign in once with your work account. Your meetings appear below
            the moment you connect — click any to begin a check-in.
          </p>
          <button onClick={startOutlookConnect} className="bx-btn-primary">
            Connect Microsoft 365 →
          </button>
        </div>
      </section>
    );
  }

  // --- Unconfigured (no Azure AD app yet) → silent skip --------------------
  // Don't surface "this needs setup" prominently on the dashboard. The
  // Connections page already explains it.
  if (!outlook || outlook.status === "unconfigured") {
    return null;
  }

  return (
    <section className="mb-14">
      <Header onRefresh={state.kind === "loaded" ? load : undefined} />

      {state.kind === "loading" && <Skeleton />}

      {state.kind === "error" && (
        <div className="bx-card p-5 text-sm text-bx-alarm border-bx-alarm/40 flex items-start justify-between gap-3">
          <span>Couldn't load your calendar: {state.message}</span>
          <button onClick={load} className="bx-btn-ghost py-1.5">
            Retry
          </button>
        </div>
      )}

      {state.kind === "loaded" && state.events.length === 0 && (
        <div className="bx-card p-7 text-[14px] text-bx-ink2 max-w-2xl">
          Nothing on your calendar for the next two weeks. Use one of the
          sources below to begin a check-in.
        </div>
      )}

      {state.kind === "loaded" && state.events.length > 0 && (
        <Agenda events={state.events} busyId={busyId} onPick={handlePick} />
      )}

      {pickErr && (
        <div className="mt-3 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          {pickErr}
        </div>
      )}
    </section>
  );
}

// --- Header ---------------------------------------------------------------

function Header({ onRefresh }: { onRefresh?: () => void }) {
  return (
    <div className="flex items-baseline justify-between mb-6">
      <div>
        <h2 className="font-serif text-[28px] tracking-tightest text-bx-ink leading-tight">
          Your upcoming check‑ins
        </h2>
        <div className="bx-stamp mt-1">
          From your Microsoft 365 calendar · click any meeting to begin
        </div>
      </div>
      {onRefresh && (
        <button
          onClick={onRefresh}
          className="bx-eyebrow hover:text-bx-ink transition-colors"
        >
          Refresh ⟲
        </button>
      )}
    </div>
  );
}

// --- Loading skeleton ----------------------------------------------------

function Skeleton() {
  return (
    <div className="bx-card divide-y divide-bx-lineSoft">
      {[0, 1, 2].map((i) => (
        <div key={i} className="px-6 py-5 flex items-center gap-6 animate-pulse">
          <div className="w-16 h-12 bg-bx-mist" />
          <div className="flex-1">
            <div className="h-3 w-1/3 bg-bx-mist mb-2" />
            <div className="h-2.5 w-1/2 bg-bx-mist/70" />
          </div>
          <div className="h-2.5 w-16 bg-bx-mist/70" />
        </div>
      ))}
    </div>
  );
}

// --- Grouped agenda ------------------------------------------------------

interface DayGroup {
  key: string;       // YYYY-MM-DD for stable sorting
  date: Date;        // parsed start-of-day for display
  events: OutlookEvent[];
  isToday: boolean;
  isPast: boolean;   // whole day before today
}

function groupByDay(events: OutlookEvent[]): DayGroup[] {
  const map = new Map<string, DayGroup>();
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const todayKey = ymd(today);

  for (const e of events) {
    if (!e.start) continue;
    const d = new Date(e.start);
    if (isNaN(d.getTime())) continue;
    const dayStart = new Date(d);
    dayStart.setHours(0, 0, 0, 0);
    const key = ymd(dayStart);
    let group = map.get(key);
    if (!group) {
      group = {
        key,
        date: dayStart,
        events: [],
        isToday: key === todayKey,
        isPast: dayStart < today,
      };
      map.set(key, group);
    }
    group.events.push(e);
  }
  return [...map.values()].sort((a, b) => a.key.localeCompare(b.key));
}

function ymd(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function Agenda({
  events,
  busyId,
  onPick,
}: {
  events: OutlookEvent[];
  busyId: string | null;
  onPick: (e: OutlookEvent) => void;
}) {
  const groups = groupByDay(events);

  return (
    <div className="bx-card">
      <ol className="divide-y divide-bx-lineSoft">
        {groups.map((g) => (
          <li key={g.key}>
            <DayHeader group={g} />
            <ul>
              {g.events.map((e, idx) => (
                <EventRow
                  key={e.id || `${g.key}-${idx}`}
                  event={e}
                  busy={busyId === e.id}
                  disabled={busyId !== null && busyId !== e.id}
                  onClick={() => onPick(e)}
                />
              ))}
            </ul>
          </li>
        ))}
      </ol>
    </div>
  );
}

const WEEKDAYS = ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"];
const MONTHS = [
  "JAN", "FEB", "MAR", "APR", "MAY", "JUN",
  "JUL", "AUG", "SEP", "OCT", "NOV", "DEC",
];

function DayHeader({ group }: { group: DayGroup }) {
  const d = group.date;
  const weekday = WEEKDAYS[d.getDay()];
  const dayNum = d.getDate();
  const month = MONTHS[d.getMonth()];
  return (
    <div
      className={[
        "px-6 py-4 flex items-baseline gap-4 border-b border-bx-lineSoft",
        group.isToday
          ? "bg-bx-accentSoft"
          : group.isPast
            ? "bg-bx-mist/40"
            : "bg-bx-surface",
      ].join(" ")}
    >
      <span
        className={[
          "font-serif text-[36px] leading-none tracking-tightest tabular-nums",
          group.isToday ? "text-bx-accent" : "text-bx-ink",
        ].join(" ")}
      >
        {String(dayNum).padStart(2, "0")}
      </span>
      <div className="leading-tight">
        <div className="bx-eyebrow text-bx-ink">
          {weekday} · {month}
        </div>
        {group.isToday && (
          <div className="bx-stamp uppercase text-bx-accent font-medium">
            Today
          </div>
        )}
        {group.isPast && !group.isToday && (
          <div className="bx-stamp uppercase">Recent</div>
        )}
      </div>
    </div>
  );
}

function EventRow({
  event,
  busy,
  disabled,
  onClick,
}: {
  event: OutlookEvent;
  busy: boolean;
  disabled: boolean;
  onClick: () => void;
}) {
  const start = event.start ? new Date(event.start) : null;
  const end = event.end ? new Date(event.end) : null;
  const timeLabel = start
    ? `${formatTime(start)}${end ? `–${formatTime(end)}` : ""}`
    : "—";
  return (
    <li>
      <button
        type="button"
        onClick={onClick}
        disabled={disabled}
        className={[
          "w-full text-left px-6 py-4 grid grid-cols-[80px_1fr_auto] items-center gap-5 transition-colors border-b border-bx-lineSoft last:border-b-0 group",
          disabled
            ? "opacity-60 cursor-not-allowed"
            : "hover:bg-bx-mist/60 cursor-pointer",
        ].join(" ")}
      >
        {/* Time block */}
        <div className="flex flex-col text-bx-ink2">
          <span className="font-mono text-[13px] tabular-nums">{timeLabel}</span>
        </div>

        {/* Title + meta */}
        <div className="min-w-0">
          <div className="font-serif text-[19px] tracking-tightest text-bx-ink leading-tight truncate">
            {event.subject || "(no subject)"}
          </div>
          <div className="bx-stamp uppercase mt-1 truncate">
            {event.organizer ? event.organizer : "—"}
            {event.is_online && (
              <span className="text-bx-accent"> · online</span>
            )}
          </div>
        </div>

        {/* CTA */}
        <div className="text-[10.5px] uppercase tracking-widestest font-medium text-bx-accent whitespace-nowrap flex items-center gap-2">
          {busy ? (
            <span>Loading…</span>
          ) : (
            <>
              <span>Use this</span>
              <span className="transition-transform group-hover:translate-x-1">
                →
              </span>
            </>
          )}
        </div>
      </button>
    </li>
  );
}

function formatTime(d: Date): string {
  const h = d.getHours();
  const m = d.getMinutes();
  const hh = String(h).padStart(2, "0");
  const mm = String(m).padStart(2, "0");
  return `${hh}:${mm}`;
}
