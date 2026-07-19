/** Stepper bar shown above every flow screen (not on Dashboard / Connections).
 *
 *  Five steps map to App.tsx Screen states:
 *    ① Source    = upload / picker / previewTranscript
 *    ② Identify  = identifying  (pass-1 + initial parallel pass-2 fire)
 *    ③ Assign    = confirm
 *    ④ Review    = processing / wizard
 *    ⑤ Commit    = done
 */

export type FlowStep = "source" | "identify" | "assign" | "review" | "commit";

const STEPS: { id: FlowStep; label: string }[] = [
  { id: "source", label: "Source" },
  { id: "identify", label: "Identify" },
  { id: "assign", label: "Assign" },
  { id: "review", label: "Review" },
  { id: "commit", label: "Commit" },
];

interface Props {
  current: FlowStep;
  onJump?: (step: FlowStep) => void;
}

export default function Stepper({ current, onJump }: Props) {
  const currentIdx = STEPS.findIndex((s) => s.id === current);

  return (
    <nav
      aria-label="Progress"
      className="border-b border-bx-line bg-bx-surface"
    >
      <div className="max-w-shell mx-auto px-8 py-4">
        <ol className="flex items-center">
          {STEPS.map((s, i) => {
            const state: "past" | "current" | "future" =
              i < currentIdx ? "past" : i === currentIdx ? "current" : "future";
            const interactive = state === "past" && !!onJump;
            const isLast = i === STEPS.length - 1;
            return (
              <li
                key={s.id}
                className="flex items-center"
                style={{ flex: isLast ? "0 0 auto" : 1 }}
              >
                <button
                  type="button"
                  disabled={!interactive}
                  onClick={() => interactive && onJump?.(s.id)}
                  className={[
                    "flex items-center gap-3 group transition-colors",
                    interactive ? "cursor-pointer" : "cursor-default",
                  ].join(" ")}
                  aria-current={state === "current" ? "step" : undefined}
                >
                  <span
                    className={[
                      "bx-plate transition-colors",
                      state === "current"
                        ? "bg-bx-accent text-bx-bg"
                        : state === "past"
                          ? "bg-bx-ink text-bx-bg"
                          : "border border-bx-line text-bx-muted bg-transparent",
                      interactive
                        ? "group-hover:bg-bx-accent group-hover:text-bx-bg"
                        : "",
                    ].join(" ")}
                  >
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span
                    className={[
                      "text-[11px] uppercase tracking-widestest font-medium",
                      state === "current"
                        ? "text-bx-ink"
                        : state === "past"
                          ? "text-bx-ink2"
                          : "text-bx-muted",
                    ].join(" ")}
                  >
                    {s.label}
                  </span>
                </button>
                {!isLast && (
                  <span
                    aria-hidden
                    className={[
                      "flex-1 h-px mx-4 transition-colors",
                      i < currentIdx ? "bg-bx-ink" : "bg-bx-line",
                    ].join(" ")}
                  />
                )}
              </li>
            );
          })}
        </ol>
      </div>
    </nav>
  );
}
