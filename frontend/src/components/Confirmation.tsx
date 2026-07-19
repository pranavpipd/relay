import type { CommitDone, CommitRecord } from "../types";

interface Props {
  records: CommitRecord[];
  done: CommitDone | null;
  error: string | null;
  onReset: () => void;
}

const ACTION_BADGES: Record<CommitRecord["action"], { label: string; cls: string }> = {
  created: { label: "CREATED", cls: "bg-bx-accent text-bx-bg border border-bx-accent" },
  reused: { label: "REUSED", cls: "bg-bx-ink text-bx-bg border border-bx-ink" },
  updated: { label: "UPDATED", cls: "bg-bx-ink2 text-bx-bg border border-bx-ink2" },
  failed: {
    label: "FAILED",
    cls: "bg-bx-alarmSoft text-bx-alarm border border-bx-alarm/40",
  },
};

export default function Confirmation({ records, done, error, onReset }: Props) {
  const inFlight = !done && !error;
  const totalProcessed = records.length;

  return (
    <div>
      <div className="mb-10">
        <div className="bx-eyebrow mb-3 flex items-center gap-3">
          {inFlight && (
            <span className="text-bx-accent inline-flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
              Writing to Salesforce
            </span>
          )}
          {done && <span className="text-bx-accent">● Committed</span>}
          {error && <span className="text-bx-alarm">✕ Failed</span>}
        </div>
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          {done
            ? "Salesforce updated."
            : error
              ? "Something went wrong."
              : "Writing records to Salesforce…"}
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          {done ? (
            done.message
          ) : error ? (
            error
          ) : (
            <>
              Each row is a real record. Click any link to open it.{" "}
              <span className="bx-stamp">{totalProcessed} so far</span>
            </>
          )}
        </p>
      </div>

      <div className="bx-card">
        <div className="px-6 py-4 border-b border-bx-line flex items-center justify-between">
          <div className="bx-eyebrow">
            {done
              ? `${done.total_created + done.total_reused + done.total_updated} records committed`
              : `${totalProcessed} record${totalProcessed === 1 ? "" : "s"} so far`}
          </div>
          {done && (
            <div className="bx-stamp uppercase">
              {done.total_created} created · {done.total_reused} reused
              {done.total_updated ? ` · ${done.total_updated} updated` : ""}
              {done.total_failed ? ` · ${done.total_failed} failed` : ""}
            </div>
          )}
        </div>
        <ul>
          {records.length === 0 && inFlight && (
            <li className="px-6 py-5 text-[14px] text-bx-muted italic">
              Connecting to Salesforce…
            </li>
          )}
          {records.map((r, i) => {
            const badge = ACTION_BADGES[r.action];
            return (
              <li
                key={i}
                className="px-6 py-4 border-b last:border-b-0 border-bx-lineSoft bx-fade-in"
              >
                <div className="flex items-baseline gap-3">
                  <span
                    className={[
                      "text-[10px] uppercase tracking-widestest font-medium px-2 py-1 whitespace-nowrap",
                      badge.cls,
                    ].join(" ")}
                  >
                    {badge.label}
                  </span>
                  <span className="bx-eyebrow whitespace-nowrap">
                    {r.sobject}
                  </span>
                  <span className="flex-1 min-w-0 truncate text-[14.5px] text-bx-ink">
                    {r.label}
                  </span>
                </div>
                {r.url && (
                  <div className="mt-1.5 ml-[95px] font-mono text-[11.5px] break-all">
                    <a
                      href={r.url}
                      target="_blank"
                      rel="noreferrer"
                      className="bx-link"
                    >
                      {r.url}
                    </a>
                  </div>
                )}
                {r.error && (
                  <div className="mt-1.5 ml-[95px] text-[12px] text-bx-alarm">
                    {r.error}
                  </div>
                )}
              </li>
            );
          })}
          {inFlight && records.length > 0 && (
            <li className="px-6 py-4 text-[13px] text-bx-muted italic flex items-center gap-2">
              <span className="w-1.5 h-1.5 bg-bx-accent rounded-full animate-pulse" />
              Writing the next record…
            </li>
          )}
        </ul>
      </div>

      <div className="mt-10 flex items-center gap-3">
        <button
          onClick={onReset}
          disabled={inFlight}
          className={inFlight ? "bx-btn-ghost opacity-50 cursor-not-allowed" : "bx-btn-ghost"}
        >
          Process another call
        </button>
      </div>
    </div>
  );
}
