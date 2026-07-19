import { useState } from "react";
import SummaryStep from "./SummaryStep";
import TasksStep from "./TasksStep";
import EmailsStep from "./EmailsStep";
import type { EmailDraft, ProcessResponse } from "../types";

interface Props {
  data: ProcessResponse;
  /** The streamed CoT prose from the extract agent. Shown in the
   *  ReasoningDrawer when the user clicks "View reasoning" inside the
   *  Summary step. */
  reasoning: string;
  approvedItemIds: Set<string>;
  setApprovedItemIds: (s: Set<string>) => void;
  approvedWriteIds: Set<string>;
  setApprovedWriteIds: (s: Set<string>) => void;
  emails: EmailDraft[];
  setEmails: (e: EmailDraft[]) => void;
  onCommit: () => void;
  onCancel: () => void;
}

const STEPS = [
  { label: "Meeting summary", sub: "Headline, bullets, action items" },
  { label: "Salesforce writes", sub: "Tasks, opportunity updates, new records" },
  { label: "Follow-up emails", sub: "Drafts queued to Salesforce EmailMessage" },
];

export default function Wizard(props: Props) {
  const [step, setStep] = useState(0);
  const next = () => setStep((s) => Math.min(s + 1, STEPS.length - 1));
  const back = () => setStep((s) => Math.max(s - 1, 0));
  const isLast = step === STEPS.length - 1;

  const approvedItems = props.approvedItemIds.size;
  const totalItems = props.data.action_items.length;
  const approvedWrites = props.approvedWriteIds.size;
  const totalWrites = props.data.salesforce_writes.length;

  return (
    <div>
      <div className="mb-10">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Review and approve.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          Nothing is in Salesforce yet. Approve, reject, or edit each item —
          then commit the approved set.
        </p>
      </div>

      {/* Sub-stepper */}
      <ol className="grid grid-cols-3 border border-bx-line mb-10 bg-bx-surface">
        {STEPS.map((s, i) => {
          const active = i === step;
          const done = i < step;
          return (
            <li
              key={s.label}
              className={[
                "px-5 py-4 border-r last:border-r-0 border-bx-line cursor-pointer transition-colors",
                active
                  ? "bg-bx-bg"
                  : done
                    ? "bg-bx-surface hover:bg-bx-mist"
                    : "bg-bx-surface",
                done ? "cursor-pointer" : active ? "" : "cursor-default",
              ].join(" ")}
              onClick={() => done && setStep(i)}
            >
              <div className="flex items-center gap-3">
                <span
                  className={[
                    "bx-plate",
                    active
                      ? "bg-bx-accent text-bx-bg"
                      : done
                        ? "bg-bx-ink text-bx-bg"
                        : "border border-bx-line text-bx-muted",
                  ].join(" ")}
                >
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div className="min-w-0">
                  <div
                    className={[
                      "text-[12px] uppercase tracking-widestest font-medium",
                      active ? "text-bx-ink" : "text-bx-muted",
                    ].join(" ")}
                  >
                    {s.label}
                  </div>
                  <div className="bx-stamp mt-0.5 truncate">{s.sub}</div>
                </div>
              </div>
            </li>
          );
        })}
      </ol>

      <div className="mb-12">
        {step === 0 && (
          <SummaryStep
            summary={props.data.meeting_summary}
            actionItems={props.data.action_items}
            reasoning={props.reasoning}
            approvedItemIds={props.approvedItemIds}
            setApprovedItemIds={props.setApprovedItemIds}
          />
        )}
        {step === 1 && (
          <TasksStep
            writes={props.data.salesforce_writes}
            approvedWriteIds={props.approvedWriteIds}
            setApprovedWriteIds={props.setApprovedWriteIds}
          />
        )}
        {step === 2 && <EmailsStep emails={props.emails} setEmails={props.setEmails} />}
      </div>

      {/* Footer bar with cumulative state */}
      <div className="flex items-center justify-between border-t border-bx-line pt-6">
        <button
          onClick={step === 0 ? props.onCancel : back}
          className="bx-eyebrow hover:text-bx-ink transition-colors"
        >
          {step === 0 ? "← Cancel" : "← Back"}
        </button>
        <div className="hidden md:flex items-center gap-8">
          <Counter label="Action items" approved={approvedItems} total={totalItems} />
          <Counter label="SF writes" approved={approvedWrites} total={totalWrites} />
        </div>
        {isLast ? (
          <button onClick={props.onCommit} className="bx-btn-primary">
            Commit to Salesforce →
          </button>
        ) : (
          <button onClick={next} className="bx-btn-primary">
            Continue →
          </button>
        )}
      </div>
    </div>
  );
}

function Counter({
  label,
  approved,
  total,
}: {
  label: string;
  approved: number;
  total: number;
}) {
  return (
    <div className="flex items-baseline gap-2">
      <span className="bx-eyebrow">{label}</span>
      <span className="font-serif text-[18px] tabular-nums text-bx-ink">
        {approved}
        <span className="text-bx-muted">/{total}</span>
      </span>
    </div>
  );
}
