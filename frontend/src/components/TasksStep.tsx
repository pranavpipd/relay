import type { SalesforceWrite } from "../types";

interface Props {
  writes: SalesforceWrite[];
  approvedWriteIds: Set<string>;
  setApprovedWriteIds: (s: Set<string>) => void;
}

function writeTitle(w: SalesforceWrite): string {
  switch (w.type) {
    case "task":
      return w.subject;
    case "opportunity_update":
      return `Update: ${w.opportunity_name}`;
    case "opportunity_create":
      return `Create initiative: ${w.name}`;
    case "contact_create":
      return `New contact: ${w.first_name} ${w.last_name} (${w.role_hint})`;
  }
}

function writeKind(w: SalesforceWrite): string {
  switch (w.type) {
    case "task":
      return "Task";
    case "opportunity_update":
      return "Opportunity update";
    case "opportunity_create":
      return "New opportunity";
    case "contact_create":
      return "New contact";
  }
}

function writeDetail(w: SalesforceWrite): React.ReactNode {
  switch (w.type) {
    case "task":
      return (
        <>
          <div className="text-[14px] text-bx-ink2 leading-snug">{w.description}</div>
          <div className="bx-stamp mt-1.5 uppercase">
            priority {w.priority}
            {w.due_date ? ` · due ${w.due_date}` : ""} · owner {w.owner_role}
            {w.opportunity_match ? ` · linked to ${w.opportunity_match}` : ""}
          </div>
        </>
      );
    case "opportunity_update":
      return (
        <>
          <div className="text-[14px] text-bx-ink2 leading-snug">{w.reason}</div>
          <div className="bx-stamp mt-1.5 font-mono break-all">
            {Object.entries(w.fields_to_update)
              .map(([k, v]) => `${k} = ${v}`)
              .join(" · ")}
          </div>
        </>
      );
    case "opportunity_create":
      return (
        <>
          <div className="text-[14px] text-bx-ink2 leading-snug">{w.reason}</div>
          <div className="bx-stamp mt-1.5 uppercase">
            {w.account_name} · {w.category} · {w.initiative_type} · stage {w.stage}
          </div>
        </>
      );
    case "contact_create":
      return (
        <>
          <div className="text-[14px] text-bx-ink2 leading-snug">{w.reason}</div>
          <div className="bx-stamp mt-1.5 uppercase">Account: {w.account_name}</div>
        </>
      );
  }
}

export default function TasksStep({ writes, approvedWriteIds, setApprovedWriteIds }: Props) {
  const toggle = (id: string) => {
    const next = new Set(approvedWriteIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setApprovedWriteIds(next);
  };

  return (
    <div>
      <div className="border-l-2 border-bx-accent pl-6 mb-10">
        <div className="bx-eyebrow mb-3">Salesforce writes proposed</div>
        <h3 className="font-serif text-[28px] leading-[1.1] tracking-tightest text-bx-ink">
          Each row is a real write to the org.
        </h3>
        <p className="text-[14.5px] text-bx-ink2 mt-3 max-w-2xl">
          Approve what should ship. Anything rejected won't reach Salesforce.
        </p>
      </div>

      <div className="flex items-baseline justify-between mb-5">
        <h4 className="bx-eyebrow">
          {writes.length} proposed
        </h4>
        <div className="bx-eyebrow">
          {approvedWriteIds.size}/{writes.length} approved
        </div>
      </div>

      <ul className="space-y-3">
        {writes.map((w) => {
          const approved = approvedWriteIds.has(w.id);
          return (
            <li
              key={w.id}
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
                    <span className="inline-block text-[10px] uppercase tracking-widestest font-medium px-2 py-1 border border-bx-ink text-bx-ink">
                      {writeKind(w)}
                    </span>
                    {approved && (
                      <span className="text-[10px] uppercase tracking-widestest text-bx-accent font-medium">
                        ● Will commit
                      </span>
                    )}
                  </div>
                  <div className="text-[15px] text-bx-ink leading-relaxed mb-2 font-medium">
                    {writeTitle(w)}
                  </div>
                  {writeDetail(w)}
                </div>
                <button
                  onClick={() => toggle(w.id)}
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
