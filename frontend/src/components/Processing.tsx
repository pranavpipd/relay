import { useEffect, useRef } from "react";
import type { EntityMap } from "../types";

interface Props {
  reasoning: string;
  done: boolean;
  entityMap?: EntityMap | null;
}

export default function Processing({ reasoning, done, entityMap }: Props) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [reasoning]);

  return (
    <div>
      <div className="mb-10">
        <div className="bx-eyebrow mb-3 flex items-center gap-3">
          {!done ? (
            <span className="text-bx-accent inline-flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-bx-accent animate-pulse" />
              Working through the call
            </span>
          ) : (
            <span className="text-bx-accent">✓ Reasoning complete</span>
          )}
        </div>
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          {done ? "Reasoning complete." : "Reading the transcript."}
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          {done
            ? "Opening the review wizard…"
            : "Surfacing the action items that matter. You can read along."}
        </p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_280px] gap-8">
        <div className="border-l-2 border-bx-accent pl-8 max-h-[62vh] overflow-y-auto pr-2">
          <div className="bx-eyebrow mb-4">Reasoning</div>
          <div className="font-serif text-[17px] leading-[1.7] text-bx-ink whitespace-pre-wrap">
            {reasoning || (
              <span className="text-bx-muted italic">
                Waiting for first token…
              </span>
            )}
            {!done && reasoning && (
              <span className="inline-block w-[3px] h-5 ml-1 bg-bx-accent align-middle animate-caret" />
            )}
          </div>
          <div ref={bottomRef} />
        </div>

        {entityMap && (
          <aside className="bx-card p-5 self-start lg:sticky lg:top-6">
            <div className="bx-eyebrow mb-4">Analysis scope</div>

            <div className="mb-5 pb-5 border-b border-bx-lineSoft">
              <div className="bx-eyebrow mb-1">Portfolio company</div>
              <div className="font-serif text-[18px] tracking-tightest text-bx-ink leading-snug">
                {entityMap.account.sf_name}
              </div>
              <div className="bx-stamp mt-1.5 break-all">
                {entityMap.account.sf_id}
              </div>
            </div>

            {entityMap.primary_opportunity && (
              <div className="mb-5 pb-5 border-b border-bx-lineSoft">
                <div className="bx-eyebrow mb-1">Primary opportunity</div>
                <div className="text-[14px] text-bx-ink leading-snug">
                  {entityMap.primary_opportunity.sf_name}
                </div>
              </div>
            )}

            <div>
              <div className="bx-eyebrow mb-2">Confirmed participants</div>
              {entityMap.contacts.length === 0 ? (
                <div className="text-xs text-bx-muted italic">
                  None — agent will propose new contacts.
                </div>
              ) : (
                <ul className="space-y-2.5">
                  {entityMap.contacts.map((c) => (
                    <li key={c.sf_id} className="text-[13.5px] leading-tight">
                      <div className="font-medium text-bx-ink">{c.sf_name}</div>
                      {c.sf_title && (
                        <div className="bx-stamp mt-0.5">{c.sf_title}</div>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </aside>
        )}
      </div>
    </div>
  );
}
