import { useState } from "react";
import { pushOutlookDraft } from "../api/integrations";
import type { OutlookDraftResult } from "../api/integrations";
import type { EmailDraft } from "../types";

interface Props {
  emails: EmailDraft[];
  setEmails: (e: EmailDraft[]) => void;
}

type PushState =
  | { kind: "idle" }
  | { kind: "busy" }
  | { kind: "done"; result: OutlookDraftResult }
  | { kind: "error"; message: string };

export default function EmailsStep({ emails, setEmails }: Props) {
  const [push, setPush] = useState<Record<string, PushState>>({});

  const update = (id: string, patch: Partial<EmailDraft>) => {
    setEmails(emails.map((e) => (e.id === id ? { ...e, ...patch } : e)));
    // Editing after a push resets the push state so the user re-pushes
    // the edited content. Drafts in Outlook stay; we just don't pretend
    // the live draft matches the edited copy.
    setPush((p) => ({ ...p, [id]: { kind: "idle" } }));
  };

  const handlePush = async (e: EmailDraft) => {
    setPush((p) => ({ ...p, [e.id]: { kind: "busy" } }));
    try {
      const result = await pushOutlookDraft({
        to: e.to,
        subject: e.subject,
        body: e.body,
      });
      setPush((p) => ({ ...p, [e.id]: { kind: "done", result } }));
    } catch (err) {
      setPush((p) => ({
        ...p,
        [e.id]: {
          kind: "error",
          message: err instanceof Error ? err.message : String(err),
        },
      }));
    }
  };

  return (
    <div>
      <div className="border-l-2 border-bx-accent pl-6 mb-10">
        <div className="bx-eyebrow mb-3">Follow-up emails</div>
        <h3 className="font-serif text-[28px] leading-[1.1] tracking-tightest text-bx-ink">
          Edit drafts. Send when ready.
        </h3>
        <p className="text-[14.5px] text-bx-ink2 mt-3 max-w-2xl">
          Each draft can be pushed straight to your Outlook Drafts folder —
          nothing is sent. Open Outlook, review, edit your signature, send.
        </p>
      </div>

      <div className="space-y-6">
        {emails.map((e, idx) => {
          const state = push[e.id] ?? { kind: "idle" as const };
          return (
            <div key={e.id} className="bx-card p-6">
              <div className="flex items-center gap-3 mb-5 flex-wrap">
                <span className="bx-plate text-bx-muted">
                  {String(idx + 1).padStart(2, "0")}
                </span>
                <span
                  className={[
                    "inline-block text-[10px] uppercase tracking-widestest font-medium px-2 py-1",
                    e.direction === "external"
                      ? "bg-bx-accent text-bx-bg"
                      : "border border-bx-ink text-bx-ink",
                  ].join(" ")}
                >
                  {e.direction}
                </span>
                <span className="bx-stamp uppercase">{e.tone}</span>
                <div className="ml-auto flex items-center gap-3">
                  <PushControl state={state} onPush={() => handlePush(e)} />
                </div>
              </div>
              <Field label="To">
                <input
                  value={e.to}
                  onChange={(ev) => update(e.id, { to: ev.target.value })}
                  className="w-full border border-bx-line bg-bx-bg px-3 py-2 text-[14px] focus:outline-none focus:border-bx-accent transition-colors"
                />
              </Field>
              <Field label="Subject">
                <input
                  value={e.subject}
                  onChange={(ev) => update(e.id, { subject: ev.target.value })}
                  className="w-full border border-bx-line bg-bx-bg px-3 py-2 text-[14px] font-medium focus:outline-none focus:border-bx-accent transition-colors"
                />
              </Field>
              <Field label="Body">
                <textarea
                  value={e.body}
                  onChange={(ev) => update(e.id, { body: ev.target.value })}
                  rows={Math.max(8, e.body.split("\n").length + 1)}
                  className="w-full border border-bx-line bg-bx-bg px-3 py-2.5 text-[14px] leading-relaxed font-sans focus:outline-none focus:border-bx-accent whitespace-pre-wrap transition-colors"
                />
              </Field>
              {state.kind === "error" && (
                <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
                  {state.message}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function PushControl({
  state,
  onPush,
}: {
  state: PushState;
  onPush: () => void;
}) {
  if (state.kind === "done") {
    const link = state.result.web_link || state.result.open_url;
    return (
      <a
        href={link}
        target="_blank"
        rel="noreferrer"
        className="inline-flex items-center gap-2 text-[10.5px] uppercase tracking-widestest font-medium px-3 py-1.5 bg-bx-accent text-bx-bg whitespace-nowrap hover:bg-bx-accent2 transition-colors"
      >
        ✓ In your Drafts · Open ↗
      </a>
    );
  }
  if (state.kind === "busy") {
    return (
      <button
        type="button"
        disabled
        className="text-[10.5px] uppercase tracking-widestest font-medium px-3 py-1.5 border border-bx-line text-bx-muted whitespace-nowrap inline-flex items-center gap-2"
      >
        <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
        Pushing…
      </button>
    );
  }
  return (
    <button
      type="button"
      onClick={onPush}
      className="text-[10.5px] uppercase tracking-widestest font-medium px-3 py-1.5 border border-bx-accent text-bx-accent hover:bg-bx-accent hover:text-bx-bg whitespace-nowrap transition-colors"
    >
      Push to Outlook →
    </button>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="mb-4 last:mb-0">
      <label className="bx-eyebrow block mb-1.5">{label}</label>
      {children}
    </div>
  );
}
