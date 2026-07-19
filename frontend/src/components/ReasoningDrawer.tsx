import { useEffect } from "react";

interface Props {
  open: boolean;
  reasoning: string;
  onClose: () => void;
}

/** Right-anchored drawer showing the agent's full chain-of-thought.
 *
 *  The text was streamed live during the Processing screen; this surfaces
 *  it again later when the user is on the Wizard and wants to know *why*
 *  the agent picked these action items. Designed to feel like a primary
 *  source document — serif body, monospace timestamps, hairline rules.
 */
export default function ReasoningDrawer({ open, reasoning, onClose }: Props) {
  // Close on ESC + freeze body scroll while open.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, onClose]);

  // Rough heuristics for the "stats" header — useful demo flavor.
  const wordCount = reasoning.trim().split(/\s+/).filter(Boolean).length;
  const sentenceCount = Math.max(
    1,
    (reasoning.match(/[.!?](\s|$)/g) || []).length,
  );

  return (
    <>
      {/* Backdrop */}
      <div
        className={[
          "fixed inset-0 z-40 bg-bx-ink/30 transition-opacity duration-200",
          open ? "opacity-100 pointer-events-auto" : "opacity-0 pointer-events-none",
        ].join(" ")}
        onClick={onClose}
        aria-hidden
      />

      {/* Drawer */}
      <aside
        role="dialog"
        aria-label="Agent reasoning"
        aria-modal="true"
        className={[
          "fixed top-0 right-0 z-50 h-full w-full max-w-[680px] bg-bx-bg",
          "border-l border-bx-line shadow-[-20px_0_40px_-20px_rgba(21,20,15,0.18)]",
          "flex flex-col transition-transform duration-300 ease-out",
          open ? "translate-x-0" : "translate-x-full",
        ].join(" ")}
      >
        <header className="px-8 py-6 border-b border-bx-line flex items-start justify-between gap-4">
          <div>
            <div className="bx-eyebrow mb-2">Why these action items</div>
            <h2 className="font-serif text-[28px] tracking-tightest text-bx-ink leading-tight">
              The agent's reasoning.
            </h2>
            <div className="bx-stamp mt-2">
              {wordCount.toLocaleString()} words · {sentenceCount} sentences ·
              streamed live during analysis
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="text-bx-muted hover:text-bx-ink text-2xl leading-none font-serif pt-1"
          >
            ×
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-8 py-8">
          {reasoning.trim() ? (
            <div className="border-l-2 border-bx-accent pl-6">
              <div className="font-serif text-[16px] leading-[1.75] text-bx-ink whitespace-pre-wrap">
                {reasoning}
              </div>
            </div>
          ) : (
            <div className="text-bx-muted italic">
              No reasoning was captured for this run.
            </div>
          )}
        </div>

        <footer className="px-8 py-4 border-t border-bx-line flex items-center justify-between">
          <div className="bx-stamp">
            Reasoning is the agent's plain-text analysis before it commits to
            a structured output.
          </div>
          <button type="button" onClick={onClose} className="bx-btn-ghost">
            Close
          </button>
        </footer>
      </aside>
    </>
  );
}
