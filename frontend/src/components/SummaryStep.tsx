import { useState } from "react";
import ReasoningDrawer from "./ReasoningDrawer";
import type { ActionItem, MeetingSummary, Significance } from "../types";

interface Props {
  summary: MeetingSummary;
  actionItems: ActionItem[];
  reasoning: string;
  approvedItemIds: Set<string>;
  setApprovedItemIds: (s: Set<string>) => void;
}

const sigStyles: Record<Significance, string> = {
  high: "bg-bx-accent text-bx-bg border border-bx-accent",
  medium: "border border-bx-ink text-bx-ink",
  low: "border border-bx-line text-bx-muted",
};

const sigOrder: Record<Significance, number> = { high: 0, medium: 1, low: 2 };

export default function SummaryStep({
  summary,
  actionItems,
  reasoning,
  approvedItemIds,
  setApprovedItemIds,
}: Props) {
  const [drawerOpen, setDrawerOpen] = useState(false);

  const toggle = (id: string) => {
    const next = new Set(approvedItemIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setApprovedItemIds(next);
  };

  const sorted = [...actionItems].sort(
    (a, b) => sigOrder[a.significance] - sigOrder[b.significance],
  );

  const hasReasoning = reasoning.trim().length > 0;

  return (
    <div>
      <ReasoningDrawer
        open={drawerOpen}
        reasoning={reasoning}
        onClose={() => setDrawerOpen(false)}
      />

      {/* Pull-quote headline + bullets */}
      <div className="border-l-2 border-bx-accent pl-6 mb-12">
        <div className="flex items-center justify-between mb-3 gap-4">
          <div className="bx-eyebrow">Meeting summary</div>
          {hasReasoning && (
            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              className="inline-flex items-center gap-2 text-[11px] uppercase tracking-widestest font-medium text-bx-accent hover:underline"
            >
              <ReasoningGlyph />
              View reasoning
            </button>
          )}
        </div>
        <h3 className="font-serif text-[34px] leading-[1.1] tracking-tightest text-bx-ink mb-6">
          {summary.headline}
        </h3>
        <ul className="space-y-3">
          {[...summary.bullets]
            .sort((a, b) => sigOrder[a.significance] - sigOrder[b.significance])
            .map((b, i) => (
              <li key={i} className="flex gap-3 items-start">
                <span
                  className={`inline-block text-[10px] uppercase tracking-widestest font-medium px-2 py-1 mt-0.5 whitespace-nowrap ${sigStyles[b.significance]}`}
                >
                  {b.significance}
                </span>
                <span
                  className={[
                    "text-[15.5px] leading-relaxed",
                    b.significance === "high"
                      ? "text-bx-ink font-medium"
                      : "text-bx-ink2",
                  ].join(" ")}
                >
                  {b.text}
                </span>
              </li>
            ))}
        </ul>
      </div>

      {/* Action items */}
      <div className="flex items-baseline justify-between mb-5">
        <h3 className="font-serif text-[22px] tracking-tightest text-bx-ink">
          Action items
        </h3>
        <div className="bx-eyebrow">
          {approvedItemIds.size}/{actionItems.length} approved
        </div>
      </div>
      <ul className="space-y-3">
        {sorted.map((item) => {
          const approved = approvedItemIds.has(item.id);
          return (
            <li
              key={item.id}
              className={[
                "p-5 border transition-all duration-200",
                approved
                  ? "border-bx-accent bg-bx-accentSoft"
                  : "border-bx-line bg-bx-surface opacity-65",
              ].join(" ")}
            >
              <div className="flex items-start justify-between gap-5">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-3 mb-2 flex-wrap">
                    <span
                      className={`inline-block text-[10px] uppercase tracking-widestest font-medium px-2 py-1 ${sigStyles[item.significance]}`}
                    >
                      {item.significance}
                    </span>
                    <span className="bx-stamp uppercase">
                      {item.owner}
                      {item.due_date_hint ? ` · ${item.due_date_hint}` : ""}
                    </span>
                  </div>
                  <div className="text-[15px] text-bx-ink leading-relaxed mb-2">
                    {item.description}
                  </div>
                  <div className="text-[13px] text-bx-ink2 italic leading-snug">
                    {item.significance_reason}
                  </div>
                </div>
                <button
                  onClick={() => toggle(item.id)}
                  className={[
                    "text-[10.5px] uppercase tracking-widestest font-medium px-3 py-2 border whitespace-nowrap transition-colors",
                    approved
                      ? "border-bx-accent bg-bx-accent text-bx-bg hover:bg-bx-accent2"
                      : "border-bx-line text-bx-muted hover:border-bx-ink hover:text-bx-ink",
                  ].join(" ")}
                >
                  {approved ? "✓ Approved" : "Approve"}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ReasoningGlyph() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      aria-hidden
    >
      <circle cx="7" cy="7" r="5.5" />
      <path d="M4.5 7h5M4.5 4.5h5M4.5 9.5h3" strokeLinecap="round" />
    </svg>
  );
}
