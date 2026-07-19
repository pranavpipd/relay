import { useCallback, useEffect, useState } from "react";
import {
  getIntegrationStatus,
  getReadaiTranscript,
  listReadaiMeetings,
  startReadaiConnect,
} from "../api/integrations";
import { maskUser } from "../utils/identity";
import type {
  IntegrationStatus,
  MeetingSummary,
  MeetingTranscriptPayload,
} from "../api/integrations";

interface Props {
  onMeetingPicked: (payload: MeetingTranscriptPayload, meeting: MeetingSummary) => void;
  onBack: () => void;
}

export default function MeetingPicker({ onMeetingPicked, onBack }: Props) {
  const [status, setStatus] = useState<IntegrationStatus | null>(null);
  const [statusErr, setStatusErr] = useState<string | null>(null);
  const [meetings, setMeetings] = useState<MeetingSummary[] | null>(null);
  const [meetingsErr, setMeetingsErr] = useState<string | null>(null);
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

  const loadMeetings = useCallback(async () => {
    setMeetingsErr(null);
    setMeetings(null);
    try {
      setMeetings(await listReadaiMeetings());
    } catch (e) {
      setMeetingsErr(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  useEffect(() => {
    if (status?.readai.connected && meetings === null && !meetingsErr) loadMeetings();
  }, [status, meetings, meetingsErr, loadMeetings]);

  const handlePick = async (m: MeetingSummary) => {
    setLoadingId(m.id);
    setPickErr(null);
    try {
      const payload = await getReadaiTranscript(m.id);
      onMeetingPicked(payload, m);
    } catch (e) {
      setPickErr(e instanceof Error ? e.message : String(e));
      setLoadingId(null);
    }
  };

  const readai = status?.readai;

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
          Pick a recorded meeting.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Pull the full transcript from your Read.ai workspace and hand it to
          the agent. Streaming begins immediately.
        </p>
      </div>

      {statusErr && (
        <div className="bx-card border-bx-alarm/40 text-bx-alarm px-4 py-3 text-sm mb-6">
          Couldn't check Read.ai status: {statusErr}
        </div>
      )}

      {!status ? (
        <div className="bx-eyebrow">Checking Read.ai connection…</div>
      ) : !readai?.connected ? (
        <div className="bx-card p-7 flex flex-col gap-4 max-w-xl">
          <div className="font-serif text-[24px] tracking-tightest text-bx-ink">
            Read.ai not connected
          </div>
          <p className="text-[14px] text-bx-ink2 max-w-md">
            Authorize Relay to read your Read.ai meeting transcripts. You'll
            log in on Read.ai's site — credentials never reach us.
          </p>
          <button
            onClick={startReadaiConnect}
            className="bx-btn-primary self-start"
          >
            Connect Read.ai →
          </button>
        </div>
      ) : (
        <>
          <div className="flex items-center justify-between mb-4">
            <div className="bx-eyebrow">
              Connected as <span className="text-bx-ink2 normal-case tracking-normal">{maskUser(readai.user_email, readai.user_display)}</span>
            </div>
            <button
              onClick={loadMeetings}
              className="bx-eyebrow hover:text-bx-ink transition-colors"
            >
              Refresh ⟲
            </button>
          </div>

          {pickErr && (
            <div className="bx-card border-bx-alarm/40 text-bx-alarm px-4 py-3 text-sm mb-4">
              {pickErr}
            </div>
          )}

          {meetingsErr ? (
            <div className="bx-card p-5 flex items-start justify-between gap-3">
              <div className="text-sm text-bx-alarm">
                Couldn't fetch meetings: {meetingsErr}
              </div>
              <button
                onClick={loadMeetings}
                className="bx-btn-ghost py-1.5"
              >
                Retry
              </button>
            </div>
          ) : meetings === null ? (
            <div className="text-sm text-bx-muted">Loading meetings…</div>
          ) : meetings.length === 0 ? (
            <div className="text-sm text-bx-muted">
              No meetings found in your account.
            </div>
          ) : (
            <ul className="bx-card divide-y divide-bx-lineSoft">
              {meetings.map((m, idx) => {
                const busy = loadingId === m.id;
                const disabled = loadingId !== null;
                return (
                  <li key={m.id}>
                    <button
                      type="button"
                      onClick={() => handlePick(m)}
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
                            {m.title}
                          </div>
                          <div className="bx-stamp uppercase mt-1">
                            {m.start_time
                              ? new Date(m.start_time).toLocaleString()
                              : "—"}
                            {m.duration_minutes ? ` · ${m.duration_minutes} min` : ""}
                            {m.owner ? ` · ${m.owner}` : ""}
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
