import { useCallback, useEffect, useState } from "react";
import {
  getIntegrationStatus,
  getOutlookTranscript,
  listOutlookEvents,
  startOutlookConnect,
} from "../api/integrations";
import { maskUser } from "../utils/identity";
import type {
  IntegrationStatus,
  OutlookEvent,
  OutlookEventTranscriptPayload,
} from "../api/integrations";

interface Props {
  /** Hand the picked transcript + event metadata up so App.tsx can route to
   *  the same downstream pipeline. */
  onTranscript: (payload: OutlookEventTranscriptPayload, event: OutlookEvent) => void;
  onBack: () => void;
}

export default function OutlookPicker({ onTranscript, onBack }: Props) {
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [statusErr, setStatusErr] = useState<string | null>(null);
  const [events, setEvents] = useState<OutlookEvent[] | null>(null);
  const [eventsErr, setEventsErr] = useState<string | null>(null);
  const [loadingId, setLoadingId] = useState<string | null>(null);
  const [pickErr, setPickErr] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    setStatusErr(null);
    try {
      setStatus(await getIntegrationStatus());
    } catch (e) {
      setStatusErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadEvents = useCallback(async () => {
    setEventsErr(null);
    setEvents(null);
    try {
      setEvents(await listOutlookEvents());
    } catch (e) {
      setEventsErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (status?.outlook.connected && events === null && !eventsErr) loadEvents();
  }, [status, events, eventsErr, loadEvents]);

  const handlePick = async (e: OutlookEvent) => {
    setLoadingId(e.id);
    setPickErr(null);
    try {
      const payload = await getOutlookTranscript(e.id);
      onTranscript(payload, e);
    } catch (err) {
      setPickErr(err instanceof Error ? err.message : String(err));
      setLoadingId(null);
    }
  };

  const outlook = status?.outlook;
  const unconfigured = outlook?.status === "unconfigured";

  return (
    <div>
      <button
        onClick={onBack}
        className="bx-eyebrow hover:text-bx-ink mb-8 inline-flex items-center gap-2 transition-colors"
      >
        ← Back
      </button>

      <div className="mb-10">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Pick a calendar event.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Choose a meeting from your Outlook calendar. We read the subject,
          attendees, and notes and surface the action items.
        </p>
      </div>

      {statusErr && (
        <div className="border border-bx-alarm/40 bg-bx-alarmSoft text-bx-alarm px-4 py-3 text-sm mb-6">
          Couldn't check Outlook status: {statusErr}
        </div>
      )}

      {!status ? (
        <div className="bx-eyebrow">Checking Outlook connection…</div>
      ) : unconfigured ? (
        <div className="bx-card p-7 max-w-2xl">
          <div className="font-serif text-[24px] tracking-tightest text-bx-ink mb-3">
            Outlook needs setup first
          </div>
          <p className="text-[14px] text-bx-ink2 mb-4 leading-relaxed">
            Relay needs an Azure AD app registered in your tenant before it
            can read your calendar. Once-only setup:
          </p>
          <ol className="text-[13.5px] text-bx-ink2 space-y-1.5 mb-5 list-decimal list-inside leading-snug">
            <li>portal.azure.com → Microsoft Entra ID → App registrations → New.</li>
            <li>
              Redirect URI (Web):{" "}
              <span className="font-mono text-bx-ink">
                http://localhost:8000/api/integrations/outlook/callback
              </span>
            </li>
            <li>
              API permissions: <span className="font-mono">User.Read</span>,{" "}
              <span className="font-mono">Calendars.Read</span>,{" "}
              <span className="font-mono">offline_access</span>. Grant admin
              consent.
            </li>
            <li>Copy Application (client) ID + create a client secret.</li>
            <li>
              Paste{" "}
              <span className="font-mono">OUTLOOK_TENANT_ID</span>,{" "}
              <span className="font-mono">OUTLOOK_CLIENT_ID</span>,{" "}
              <span className="font-mono">OUTLOOK_CLIENT_SECRET</span>,{" "}
              <span className="font-mono">OUTLOOK_REDIRECT_URI</span>,{" "}
              <span className="font-mono">OUTLOOK_POST_LOGIN_REDIRECT</span>{" "}
              into <span className="font-mono">backend/.env</span> and restart uvicorn.
            </li>
          </ol>
          <div className="bx-stamp">
            Full instructions live at{" "}
            <span className="font-mono">
              backend/app/integrations/outlook.py
            </span>
            .
          </div>
        </div>
      ) : !outlook?.connected ? (
        <div className="bx-card p-7 flex flex-col gap-4 max-w-xl">
          <div className="font-serif text-[24px] tracking-tightest text-bx-ink">
            Microsoft 365 not connected
          </div>
          <p className="text-[14px] text-bx-ink2 max-w-md">
            Authorize Relay to read your Outlook calendar. You'll log in on
            Microsoft's site; we use OAuth 2.0 + PKCE with delegated
            permissions.
          </p>
          <button
            onClick={startOutlookConnect}
            className="bx-btn-primary self-start"
          >
            Connect Microsoft 365 →
          </button>
        </div>
      ) : (
        <>
          <div className="flex items-center justify-between mb-4">
            <div className="bx-eyebrow">
              Connected as{" "}
              <span className="text-bx-ink2 normal-case tracking-normal">
                {maskUser(outlook.user_email, outlook.user_display)}
              </span>
            </div>
            <button
              onClick={loadEvents}
              className="bx-eyebrow hover:text-bx-ink transition-colors"
            >
              Refresh ⟲
            </button>
          </div>

          {pickErr && (
            <div className="border border-bx-alarm/40 bg-bx-alarmSoft text-bx-alarm px-4 py-3 text-sm mb-4">
              {pickErr}
            </div>
          )}

          {eventsErr ? (
            <div className="bx-card p-5 flex items-start justify-between gap-3">
              <div className="text-sm text-bx-alarm">
                Couldn't fetch events: {eventsErr}
              </div>
              <button onClick={loadEvents} className="bx-btn-ghost py-1.5">
                Retry
              </button>
            </div>
          ) : events === null ? (
            <div className="text-sm text-bx-muted">Loading events…</div>
          ) : events.length === 0 ? (
            <div className="text-sm text-bx-muted">
              No calendar events visible in this mailbox.
            </div>
          ) : (
            <ul className="bx-card divide-y divide-bx-lineSoft">
              {events.map((e, idx) => {
                const busy = loadingId === e.id;
                const disabled = loadingId !== null;
                return (
                  <li key={e.id}>
                    <button
                      type="button"
                      onClick={() => handlePick(e)}
                      disabled={disabled}
                      className={[
                        "w-full text-left px-6 py-5 flex items-center justify-between gap-5 transition-colors",
                        disabled
                          ? "opacity-60 cursor-not-allowed"
                          : "hover:bg-bx-mist cursor-pointer",
                      ].join(" ")}
                    >
                      <div className="flex items-center gap-4 min-w-0">
                        <span className="bx-plate text-bx-muted">
                          {String(idx + 1).padStart(2, "0")}
                        </span>
                        <div className="min-w-0">
                          <div className="font-serif text-[18px] tracking-tightest text-bx-ink truncate leading-tight">
                            {e.subject}
                          </div>
                          <div className="bx-stamp uppercase mt-1">
                            {e.start
                              ? new Date(e.start).toLocaleString()
                              : "—"}
                            {e.organizer ? ` · ${e.organizer}` : ""}
                            {e.is_online ? " · online" : ""}
                          </div>
                        </div>
                      </div>
                      <div className="bx-eyebrow text-bx-accent whitespace-nowrap">
                        {busy ? "Loading…" : "Use this →"}
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      )}
    </div>
  );
}
