import { useEffect, useState } from "react";

/** Three-beat progress indicator shown while /api/identify-entities runs. */
export default function Identifying() {
  const steps = [
    {
      label: "Reading the transcript",
      detail: "Parsing speakers, agenda, and context.",
    },
    {
      label: "Identifying the portfolio company and named people",
      detail: "Resolving who's in the room.",
    },
    {
      label: "Looking up records in Salesforce",
      detail: "Matching against the live org.",
    },
  ];

  const [currentStep, setCurrentStep] = useState(0);

  useEffect(() => {
    const t1 = window.setTimeout(() => setCurrentStep(1), 700);
    const t2 = window.setTimeout(() => setCurrentStep(2), 5000);
    return () => {
      window.clearTimeout(t1);
      window.clearTimeout(t2);
    };
  }, []);

  return (
    <div className="max-w-2xl mx-auto py-12">
      <div className="mb-10">
        <h2 className="font-serif text-[40px] leading-[1.05] tracking-tightest text-bx-ink">
          Reading the room.
        </h2>
        <p className="text-bx-ink2 text-[15px] mt-3 max-w-lg">
          Resolving who's on the call and finding the right Salesforce
          records before we surface action items.
        </p>
      </div>

      <ol className="border-t border-bx-line">
        {steps.map((s, i) => {
          const state =
            i < currentStep ? "done" : i === currentStep ? "active" : "pending";
          return (
            <li
              key={s.label}
              className="border-b border-bx-line py-5 flex items-start gap-5"
            >
              <span className="bx-plate text-bx-muted">
                {String(i + 1).padStart(2, "0")}
              </span>
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-3">
                  <span
                    className={[
                      "font-serif text-[18px] tracking-tightest",
                      state === "pending"
                        ? "text-bx-muted"
                        : "text-bx-ink",
                    ].join(" ")}
                  >
                    {s.label}
                  </span>
                  {state === "active" && <Dots />}
                </div>
                <div className="bx-stamp mt-1">{s.detail}</div>
              </div>
              <StateIcon state={state} />
            </li>
          );
        })}
      </ol>

    </div>
  );
}

function StateIcon({ state }: { state: "done" | "active" | "pending" }) {
  if (state === "done") {
    return (
      <span className="bx-eyebrow text-bx-accent mt-1.5">complete</span>
    );
  }
  if (state === "active") {
    return (
      <span className="bx-eyebrow text-bx-accent mt-1.5 inline-flex items-center gap-2">
        <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
        in progress
      </span>
    );
  }
  return <span className="bx-eyebrow mt-1.5">queued</span>;
}

function Dots() {
  return (
    <span className="inline-flex gap-1 items-center text-bx-accent">
      <span
        className="w-1 h-1 bg-bx-accent rounded-full animate-pulse"
        style={{ animationDelay: "0ms" }}
      />
      <span
        className="w-1 h-1 bg-bx-accent rounded-full animate-pulse"
        style={{ animationDelay: "200ms" }}
      />
      <span
        className="w-1 h-1 bg-bx-accent rounded-full animate-pulse"
        style={{ animationDelay: "400ms" }}
      />
    </span>
  );
}
