import { useCallback, useEffect, useState } from "react";
import {
  disconnectOutlook,
  disconnectReadai,
  disconnectSalesforce,
  getIntegrationStatus,
  getSalesforceIdentity,
  getSalesforceRecent,
  listOutlookEvents,
  listReadaiMeetings,
  startOutlookConnect,
  startReadaiConnect,
  startSalesforceConnect,
} from "../api/integrations";
import type {
  IntegrationStatus,
  MeetingSummary,
  OutlookEvent,
  SalesforceIdentity,
  SalesforceRecord,
} from "../api/integrations";
import { maskUser } from "../utils/identity";

interface Props {
  initialFlash: { kind: "success" | "error"; message: string } | null;
  clearFlash: () => void;
}

export default function Connections({ initialFlash, clearFlash }: Props) {
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busyReadai, setBusyReadai] = useState(false);
  const [busySf, setBusySf] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [flash, setFlash] = useState(initialFlash);

  const [meetings, setMeetings] = useState<MeetingSummary[] | null>(null);
  const [meetingsErr, setMeetingsErr] = useState<string | null>(null);

  const [sfIdentity, setSfIdentity] = useState<SalesforceIdentity | null>(null);
  const [sfIdentityErr, setSfIdentityErr] = useState<string | null>(null);
  const [sfRecent, setSfRecent] = useState<SalesforceRecord[] | null>(null);
  const [sfRecentErr, setSfRecentErr] = useState<string | null>(null);

  // Outlook live state
  const [busyOutlook, setBusyOutlook] = useState(false);
  const [outlookEvents, setOutlookEvents] = useState<OutlookEvent[] | null>(null);
  const [outlookEventsErr, setOutlookEventsErr] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setLoading(true);
      const s = await getIntegrationStatus();
      setStatus(s);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const loadMeetings = useCallback(async () => {
    setMeetingsErr(null);
    try {
      setMeetings(await listReadaiMeetings());
    } catch (e) {
      setMeetingsErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadSfIdentity = useCallback(async () => {
    setSfIdentityErr(null);
    try {
      setSfIdentity(await getSalesforceIdentity());
    } catch (e) {
      setSfIdentityErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  const loadSfRecent = useCallback(async () => {
    setSfRecentErr(null);
    try {
      setSfRecent(await getSalesforceRecent());
    } catch (e) {
      setSfRecentErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    if (status?.readai.connected && meetings === null && !meetingsErr) loadMeetings();
  }, [status, meetings, meetingsErr, loadMeetings]);

  useEffect(() => {
    if (status?.salesforce.connected && sfIdentity === null && !sfIdentityErr) loadSfIdentity();
  }, [status, sfIdentity, sfIdentityErr, loadSfIdentity]);

  useEffect(() => {
    if (status?.salesforce.connected && sfRecent === null && !sfRecentErr) loadSfRecent();
  }, [status, sfRecent, sfRecentErr, loadSfRecent]);

  const loadOutlookEvents = useCallback(async () => {
    setOutlookEventsErr(null);
    try {
      setOutlookEvents(await listOutlookEvents());
    } catch (e) {
      setOutlookEventsErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    if (
      status?.outlook.connected &&
      outlookEvents === null &&
      !outlookEventsErr
    ) {
      loadOutlookEvents();
    }
  }, [status, outlookEvents, outlookEventsErr, loadOutlookEvents]);

  const handleOutlookDisconnect = async () => {
    setBusyOutlook(true);
    try {
      await disconnectOutlook();
      setOutlookEvents(null);
      setOutlookEventsErr(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyOutlook(false);
    }
  };

  const handleReadaiDisconnect = async () => {
    setBusyReadai(true);
    try {
      await disconnectReadai();
      setMeetings(null);
      setMeetingsErr(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusyReadai(false);
    }
  };

  const handleSfDisconnect = async () => {
    setBusySf(true);
    try {
      await disconnectSalesforce();
      setSfIdentity(null);
      setSfIdentityErr(null);
      setSfRecent(null);
      setSfRecentErr(null);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusySf(false);
    }
  };

  const readai = status?.readai;
  const sf = status?.salesforce;
  const outlook = status?.outlook;

  return (
    <div>
      <div className="mb-12">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Connections.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Connect Relay to your tools. Sign in once with your existing
          credentials; permissions stay yours.
        </p>
      </div>

      {flash && (
        <div
          className={[
            "border px-5 py-4 text-[14px] mb-6 flex items-start justify-between gap-4",
            flash.kind === "success"
              ? "border-bx-accent bg-bx-accentSoft text-bx-ink"
              : "border-bx-alarm/40 bg-bx-alarmSoft text-bx-alarm",
          ].join(" ")}
        >
          <span>{flash.message}</span>
          <button
            className="bx-eyebrow hover:opacity-70"
            onClick={() => {
              setFlash(null);
              clearFlash();
            }}
          >
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div className="border border-bx-alarm/40 bg-bx-alarmSoft text-bx-alarm px-4 py-3 text-sm mb-6">
          {error}
        </div>
      )}

      {loading && !status ? (
        <div className="bx-eyebrow">Checking connection status…</div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {/* Read.ai */}
          <div className="bx-card p-7 flex flex-col gap-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="font-serif text-[22px] tracking-tightest text-bx-ink leading-tight">
                  Read.ai
                </div>
                <div className="bx-eyebrow mt-1.5">
                  Meeting transcripts
                </div>
              </div>
              <StatusBadge connected={!!readai?.connected} status={readai?.status} />
            </div>

            {readai?.connected ? (
              <>
                <div>
                  <div className="bx-eyebrow mb-1">Connected as</div>
                  <div className="text-[14px] text-bx-ink font-medium">
                    {maskUser(readai.user_email, readai.user_display)}
                  </div>
                </div>
                <div className="border-t border-bx-lineSoft pt-4">
                  <div className="bx-eyebrow mb-3">Recent meetings</div>
                  {meetingsErr ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="text-sm text-bx-alarm">
                        Couldn't fetch meetings: {meetingsErr}
                      </div>
                      <button onClick={loadMeetings} className="bx-btn-ghost py-1">
                        Retry
                      </button>
                    </div>
                  ) : meetings === null ? (
                    <div className="text-sm text-bx-muted">Loading…</div>
                  ) : meetings.length === 0 ? (
                    <div className="text-sm text-bx-muted">No meetings found.</div>
                  ) : (
                    <ul className="space-y-2.5">
                      {meetings.slice(0, 8).map((m) => (
                        <li key={m.id} className="text-[13.5px] leading-tight">
                          <div className="text-bx-ink">
                            {m.report_url ? (
                              <a
                                href={m.report_url}
                                target="_blank"
                                rel="noreferrer"
                                className="bx-link"
                              >
                                {m.title}
                              </a>
                            ) : (
                              m.title
                            )}
                          </div>
                          <div className="bx-stamp uppercase mt-0.5">
                            {m.start_time
                              ? new Date(m.start_time).toLocaleString()
                              : "—"}
                            {m.duration_minutes ? ` · ${m.duration_minutes} min` : ""}
                            {m.owner ? ` · ${m.owner}` : ""}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <button
                  onClick={handleReadaiDisconnect}
                  disabled={busyReadai}
                  className="bx-btn-ghost self-start py-1.5"
                >
                  {busyReadai ? "Disconnecting…" : "Disconnect"}
                </button>
              </>
            ) : (
              <>
                <p className="text-[14px] text-bx-ink2">
                  Authorize Relay to read your Read.ai meeting transcripts.
                  You'll log in on Read.ai's site; we never see your password.
                </p>
                <button
                  onClick={startReadaiConnect}
                  className="bx-btn-primary self-start"
                >
                  Connect Read.ai →
                </button>
              </>
            )}
          </div>

          {/* Salesforce */}
          <div className="bx-card p-7 flex flex-col gap-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="font-serif text-[22px] tracking-tightest text-bx-ink leading-tight">
                  Salesforce
                </div>
                <div className="bx-eyebrow mt-1.5">
                  Accounts · Opportunities · Tasks · Contacts
                </div>
              </div>
              <StatusBadge connected={!!sf?.connected} status={sf?.status} />
            </div>

            {sf?.connected ? (
              <>
                <div>
                  <div className="bx-eyebrow mb-1">Connected as</div>
                  <div className="text-[14px] text-bx-ink font-medium">
                    {sf.user_display ?? sf.user_email ?? "(SF user unavailable)"}
                  </div>
                  {sfIdentityErr ? (
                    <div className="text-xs text-bx-alarm mt-1.5">
                      Identity probe failed: {sfIdentityErr}{" "}
                      <button onClick={loadSfIdentity} className="bx-link">
                        Retry
                      </button>
                    </div>
                  ) : sfIdentity ? (
                    <div className="bx-stamp mt-1.5 space-x-3">
                      {sfIdentity.organization_name && (
                        <span>Org: {sfIdentity.organization_name}</span>
                      )}
                      {sfIdentity.profile_name && (
                        <span>Profile: {sfIdentity.profile_name}</span>
                      )}
                      {sfIdentity.timezone && <span>{sfIdentity.timezone}</span>}
                    </div>
                  ) : (
                    <div className="text-xs text-bx-muted mt-1.5">Loading identity…</div>
                  )}
                  {sf.instance_url && (
                    <div className="bx-stamp font-mono mt-1.5 break-all">
                      {sf.instance_url}
                    </div>
                  )}
                </div>
                <div className="border-t border-bx-lineSoft pt-4">
                  <div className="bx-eyebrow mb-3">Recent Accounts</div>
                  {sfRecentErr ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="text-sm text-bx-alarm">
                        Couldn't fetch accounts: {sfRecentErr}
                      </div>
                      <button onClick={loadSfRecent} className="bx-btn-ghost py-1">
                        Retry
                      </button>
                    </div>
                  ) : sfRecent === null ? (
                    <div className="text-sm text-bx-muted">Loading…</div>
                  ) : sfRecent.length === 0 ? (
                    <div className="text-sm text-bx-muted">
                      No Account records visible in this org.
                    </div>
                  ) : (
                    <ul className="space-y-1.5">
                      {sfRecent.map((r) => (
                        <li key={r.id} className="text-[13.5px]">
                          {r.record_url ? (
                            <a
                              href={r.record_url}
                              target="_blank"
                              rel="noreferrer"
                              className="bx-link"
                            >
                              {r.name}
                            </a>
                          ) : (
                            <span className="text-bx-ink">{r.name}</span>
                          )}
                          <span className="bx-stamp ml-2 font-mono">{r.id}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <button
                  onClick={handleSfDisconnect}
                  disabled={busySf}
                  className="bx-btn-ghost self-start py-1.5"
                >
                  {busySf ? "Disconnecting…" : "Disconnect"}
                </button>
              </>
            ) : (
              <>
                <p className="text-[14px] text-bx-ink2">
                  Authorize Relay to read and write your Salesforce org.
                  Your sharing rules and permissions carry through.
                </p>
                <button
                  onClick={startSalesforceConnect}
                  className="bx-btn-primary self-start"
                >
                  Connect Salesforce →
                </button>
              </>
            )}
          </div>

          {/* Outlook / Microsoft 365 */}
          <div className="bx-card p-7 flex flex-col gap-5">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="font-serif text-[22px] tracking-tightest text-bx-ink leading-tight">
                  Microsoft 365
                </div>
                <div className="bx-eyebrow mt-1.5">
                  Outlook calendar · Mail drafts via MS Graph
                </div>
              </div>
              <StatusBadge connected={!!outlook?.connected} status={outlook?.status} />
            </div>

            {outlook?.status === "unconfigured" ? (
              <>
                <p className="text-[14px] text-bx-ink2 leading-relaxed">
                  Outlook isn't wired up yet. Register an Azure AD app in
                  Entra ID, grant{" "}
                  <span className="font-mono text-[12.5px]">
                    Calendars.Read + offline_access
                  </span>{" "}
                  delegated permissions, then add{" "}
                  <span className="font-mono text-[12.5px]">
                    OUTLOOK_TENANT_ID
                  </span>
                  ,{" "}
                  <span className="font-mono text-[12.5px]">
                    OUTLOOK_CLIENT_ID
                  </span>{" "}
                  (+ secret + redirect URI) to{" "}
                  <span className="font-mono text-[12.5px]">backend/.env</span>{" "}
                  and restart uvicorn.
                </p>
                <div className="bx-stamp">
                  Full setup steps in{" "}
                  <span className="font-mono">
                    backend/app/integrations/outlook.py
                  </span>
                  .
                </div>
              </>
            ) : outlook?.connected ? (
              <>
                <div>
                  <div className="bx-eyebrow mb-1">Connected as</div>
                  <div className="text-[14px] text-bx-ink font-medium">
                    {maskUser(outlook.user_email, outlook.user_display)}
                  </div>
                </div>
                <div className="border-t border-bx-lineSoft pt-4">
                  <div className="bx-eyebrow mb-3">Recent calendar events</div>
                  {outlookEventsErr ? (
                    <div className="flex items-start justify-between gap-3">
                      <div className="text-sm text-bx-alarm">
                        Couldn't fetch events: {outlookEventsErr}
                      </div>
                      <button onClick={loadOutlookEvents} className="bx-btn-ghost py-1">
                        Retry
                      </button>
                    </div>
                  ) : outlookEvents === null ? (
                    <div className="text-sm text-bx-muted">Loading…</div>
                  ) : outlookEvents.length === 0 ? (
                    <div className="text-sm text-bx-muted">No events visible.</div>
                  ) : (
                    <ul className="space-y-2.5">
                      {outlookEvents.slice(0, 8).map((e) => (
                        <li key={e.id} className="text-[13.5px] leading-tight">
                          <div className="text-bx-ink">{e.subject}</div>
                          <div className="bx-stamp uppercase mt-0.5">
                            {e.start ? new Date(e.start).toLocaleString() : "—"}
                            {e.organizer ? ` · ${e.organizer}` : ""}
                            {e.is_online ? " · online" : ""}
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
                <button
                  onClick={handleOutlookDisconnect}
                  disabled={busyOutlook}
                  className="bx-btn-ghost self-start py-1.5"
                >
                  {busyOutlook ? "Disconnecting…" : "Disconnect"}
                </button>
              </>
            ) : (
              <>
                <p className="text-[14px] text-bx-ink2">
                  Authorize Relay to read your Outlook calendar via Microsoft
                  Graph. You'll log in on Microsoft's site; we use OAuth 2.0 +
                  PKCE with delegated permissions.
                </p>
                <button
                  onClick={startOutlookConnect}
                  className="bx-btn-primary self-start"
                >
                  Connect Microsoft 365 →
                </button>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function StatusBadge({
  connected,
  status,
}: {
  connected: boolean;
  status: string | undefined;
}) {
  if (connected) {
    return (
      <span className="inline-flex items-center gap-2 text-[10px] uppercase tracking-widestest font-medium px-2 py-1 border border-bx-accent text-bx-accent">
        <span className="w-1.5 h-1.5 rounded-full bg-bx-accent" />
        Connected
      </span>
    );
  }
  if (status === "coming-soon") {
    return (
      <span className="inline-flex items-center gap-2 text-[10px] uppercase tracking-widestest font-medium px-2 py-1 border border-bx-line text-bx-muted">
        Phase 3
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-2 text-[10px] uppercase tracking-widestest font-medium px-2 py-1 border border-bx-line text-bx-muted">
      Not connected
    </span>
  );
}
