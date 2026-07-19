import { useState } from "react";

/** "How it works" — top-down vertical flow + catalog + deep-dive.
 *
 *  The flowchart at the top tells the story with a single ball that:
 *    1. Travels down the trunk from the input source
 *    2. Splits at T=0 into two parallel balls (one per agent)
 *    3. Pauses at each agent box (representing the LLM reasoning time)
 *    4. Reconverges at the human Review step
 *    5. Continues as a single ball down to the Salesforce commit
 *
 *  Box color carries the role (no left/right swim-lane bands needed):
 *    - Agents: deep evergreen accent
 *    - Integrations: cream / hairline neutral
 *    - Human-in-the-loop: dark ink with mist fill
 *
 *  Every box is hoverable — a tooltip card slides in beside the cursor
 *  with what the box does + when it runs.
 */
export default function AgentMap() {
  return (
    <div>
      <header className="mb-12 max-w-3xl">
        <div className="bx-eyebrow mb-3">Architecture · for the curious</div>
        <h1 className="font-serif text-[56px] leading-[1.02] tracking-tightest text-bx-ink">
          How Relay <span className="italic font-normal">works.</span>
        </h1>
        <p className="text-[17px] text-bx-ink2 leading-relaxed mt-6 max-w-2xl">
          Three LLM agents, three external systems, and you. Designed so
          the wait between screens is doing real work — not a spinner.
        </p>
      </header>

      <FlowDiagram />

      <Legend />

      <Catalog />
    </div>
  );
}

// =========================================================================
// FLOW DIAGRAM — vertical top-down with a single ball that splits + merges
// =========================================================================

interface NodeDef {
  id: string;
  /** Center coordinates in viewBox space (700 × 800) — also used as
   *  position for the absolutely-positioned HTML overlay. */
  cx: number;
  cy: number;
  /** Box label */
  label: string;
  /** Smaller stamp under label */
  stamp: string;
  /** Role determines color */
  role: "input" | "agent" | "integration" | "human" | "output";
  /** Tooltip body shown on hover */
  tooltip: string;
  /** Optional: render smaller box */
  small?: boolean;
}

const NODES: NodeDef[] = [
  {
    id: "source",
    cx: 350, cy: 60,
    label: "Transcript",
    stamp: "any source",
    role: "input",
    tooltip:
      "The pipeline starts with any text. Read.ai recording, Outlook event notes, uploaded .txt/.vtt, pasted memo, or — via the OCR agent — a photo of handwritten notes. All five sources converge into the same downstream flow.",
  },
  {
    id: "identify",
    cx: 200, cy: 215,
    label: "Cipher",
    stamp: "identify · ~8s",
    role: "agent",
    tooltip:
      "Decodes the call. Reads the transcript and resolves the portfolio company plus every named participant. Fast and cheap so the Confirm screen can render before Codex finishes the deep analysis.",
  },
  {
    id: "extract",
    cx: 500, cy: 215,
    label: "Codex",
    stamp: "extract · ~45s",
    role: "agent",
    tooltip:
      "Compiles the record. Reads the same transcript against a procurement-flavored significance rubric, streams 8–10 sentences of plain-text reasoning live, then commits to a structured output: meeting summary, action items, Salesforce writes, and follow-up email drafts.",
  },
  {
    id: "sf-lookup",
    cx: 200, cy: 360,
    label: "Salesforce · lookup",
    stamp: "SOSL · always runs",
    role: "integration",
    tooltip:
      "The Identify agent calls into your live Salesforce org via the Hosted MCP server. Tokenized, relevance-ranked search (SOSL — the same engine the Lightning UI uses) resolves the portfolio company name to a real Account, and the named participants to real Contacts. Pure deterministic search — not an agent.",
  },
  {
    id: "confirm",
    cx: 200, cy: 490,
    label: "Confirm entities",
    stamp: "you",
    role: "human",
    tooltip:
      "You bind the transcript to real Salesforce records: pick the portfolio company, the optional primary opportunity, and the right contact for each named person. Override anything the agent guessed. The Extract agent is still running in the background.",
  },
  {
    id: "review",
    cx: 350, cy: 620,
    label: "Review wizard",
    stamp: "you · approve",
    role: "human",
    tooltip:
      "Three steps — meeting summary, Salesforce writes, follow-up emails. Approve, edit, or reject each item. Nothing reaches Salesforce until you click Commit. View the full agent reasoning trace from this screen.",
  },
  {
    id: "sf-write",
    cx: 350, cy: 750,
    label: "Salesforce · commit",
    stamp: "MCP create / update",
    role: "integration",
    tooltip:
      "Every approved item lands in your Salesforce org via the Hosted MCP server: Tasks attached to Opportunities, new Contacts under the right Account, opportunity field updates. Idempotent — re-running the same wizard reuses existing records, never duplicates.",
  },
];

function FlowDiagram() {
  const [hoveredId, setHoveredId] = useState<string | null>(null);

  return (
    <section className="mb-12">
      <h2 className="font-serif text-[28px] tracking-tightest text-bx-ink mb-2">
        The flow.
      </h2>
      <p className="text-[14px] text-bx-ink2 mb-6 max-w-2xl">
        One ball enters at the top. It splits at T=0 to run both agents in
        parallel, reconverges at your Review step, and lands a single
        commit in Salesforce. Hover any box for what it does.
      </p>

      <div
        className="relative w-full bx-card mx-auto"
        style={{ aspectRatio: "700 / 800", maxWidth: 700 }}
        onMouseLeave={() => setHoveredId(null)}
      >
        {/* SVG underlay: connector lines + animated ball */}
        <svg
          viewBox="0 0 700 800"
          preserveAspectRatio="none"
          className="absolute inset-0 w-full h-full pointer-events-none"
          aria-hidden
        >
          <defs>
            {/* Visible connector segments. Subtle hairlines — the only
                bright accent in the diagram is the moving ball itself. */}
            <path id="c-trunk" d="M 350 100 L 350 152" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-split-l" d="M 350 162 C 350 188, 220 192, 200 192" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-split-r" d="M 350 162 C 350 188, 480 192, 500 192" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-id-sf" d="M 200 245 L 200 333" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-sf-confirm" d="M 200 388 L 200 463" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-confirm-merge" d="M 200 520 C 250 555, 320 575, 350 580" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-extract-merge" d="M 500 245 C 500 380, 460 530, 350 580" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-merge-review" d="M 350 590 L 350 593" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />
            <path id="c-review-sf" d="M 350 650 L 350 723" stroke="#D7D0BC" strokeWidth="1.5" fill="none" />

            {/* COMBINED journey paths that the animated balls trace.
                Built by concatenating the connector segment d-strings so
                each ball flows continuously across multiple nodes. */}

            {/* Left journey: fork → identify → SF lookup → confirm → merge */}
            <path
              id="journey-left"
              d="M 350 162 C 350 188, 220 192, 200 215 L 200 360 L 200 490 C 250 555, 320 575, 350 580"
              fill="none"
            />
            {/* Right journey: fork → extract → merge (long sweeping arc) */}
            <path
              id="journey-right"
              d="M 350 162 C 350 188, 480 192, 500 215 C 500 380, 460 530, 350 580"
              fill="none"
            />
            {/* Final journey: merge → review → SF commit */}
            <path
              id="journey-final"
              d="M 350 580 L 350 620 L 350 750"
              fill="none"
            />
            {/* Trunk: source → fork */}
            <path
              id="journey-trunk"
              d="M 350 75 L 350 162"
              fill="none"
            />
          </defs>

          {/* Render visible connectors */}
          <use href="#c-trunk" />
          <use href="#c-split-l" />
          <use href="#c-split-r" />
          <use href="#c-id-sf" />
          <use href="#c-sf-confirm" />
          <use href="#c-confirm-merge" />
          <use href="#c-extract-merge" />
          <use href="#c-merge-review" />
          <use href="#c-review-sf" />

          {/* Fork marker at T=0 */}
          <circle cx="350" cy="162" r="3" fill="#1E3A2E" />
          <text x="368" y="167" fontFamily="Inter Tight, sans-serif" fontSize="10" fontWeight="500" letterSpacing="2.5" fill="#7A766C">
            T = 0
          </text>

          {/* Merge marker where branches reconverge */}
          <circle cx="350" cy="580" r="3" fill="#1E3A2E" />
          <text x="368" y="585" fontFamily="Inter Tight, sans-serif" fontSize="10" fontWeight="500" letterSpacing="2.5" fill="#7A766C">
            MERGE
          </text>

          {/* ===== THE BALLS =====
              Total cycle = 12s, repeats indefinitely. Every ball moves
              continuously across its full path — NO pauses inside the
              motion (keyPoints are strictly monotonic). The "slowness"
              of the Extract branch comes from its longer arc, not from
              the ball stopping.

              Phase timing within the 12-second cycle:
                t = 0.0 – 1.5s   trunk ball: source → fork
                t = 1.5 – 9.0s   two branch balls flow simultaneously
                                 across their full journeys (left covers
                                 4 nodes, right covers 1 long arc).
                                 They arrive at MERGE together.
                t = 9.0 – 12.0s  final ball: merge → review → commit.
          */}

          {/* Trunk ball — visible 0.0–1.5s (12.5% of cycle) */}
          <circle r="6" fill="#1E3A2E">
            <animate
              attributeName="opacity"
              dur="12s"
              repeatCount="indefinite"
              values="1;1;0;0"
              keyTimes="0;0.124;0.125;1"
            />
            <animateMotion
              dur="12s"
              repeatCount="indefinite"
              keyTimes="0;0.125;1"
              keyPoints="0;1;1"
              calcMode="linear"
            >
              <mpath href="#journey-trunk" />
            </animateMotion>
          </circle>

          {/* Left branch ball — visible 1.5–9.0s, continuous motion */}
          <circle r="6" fill="#1E3A2E">
            <animate
              attributeName="opacity"
              dur="12s"
              repeatCount="indefinite"
              values="0;0;1;1;0;0"
              keyTimes="0;0.124;0.125;0.749;0.75;1"
            />
            <animateMotion
              dur="12s"
              repeatCount="indefinite"
              keyTimes="0;0.125;0.75;1"
              keyPoints="0;0;1;1"
              calcMode="linear"
            >
              <mpath href="#journey-left" />
            </animateMotion>
          </circle>

          {/* Right branch ball — visible 1.5–9.0s, continuous motion */}
          <circle r="6" fill="#1E3A2E">
            <animate
              attributeName="opacity"
              dur="12s"
              repeatCount="indefinite"
              values="0;0;1;1;0;0"
              keyTimes="0;0.124;0.125;0.749;0.75;1"
            />
            <animateMotion
              dur="12s"
              repeatCount="indefinite"
              keyTimes="0;0.125;0.75;1"
              keyPoints="0;0;1;1"
              calcMode="linear"
            >
              <mpath href="#journey-right" />
            </animateMotion>
          </circle>

          {/* Final ball — visible 9.0–12.0s, continuous merge→review→commit */}
          <circle r="7" fill="#1E3A2E">
            <animate
              attributeName="opacity"
              dur="12s"
              repeatCount="indefinite"
              values="0;0;1;1;0;0"
              keyTimes="0;0.749;0.75;0.99;1;1"
            />
            <animateMotion
              dur="12s"
              repeatCount="indefinite"
              keyTimes="0;0.75;1;1"
              keyPoints="0;0;1;1"
              calcMode="linear"
            >
              <mpath href="#journey-final" />
            </animateMotion>
          </circle>
        </svg>

        {/* HTML overlay: hover-aware boxes */}
        {NODES.map((n) => (
          <FlowBox
            key={n.id}
            node={n}
            hovered={hoveredId === n.id}
            onEnter={() => setHoveredId(n.id)}
            onLeave={() => setHoveredId(null)}
          />
        ))}

        {/* Floating tooltip — anchored to the hovered node */}
        {hoveredId && (
          <Tooltip node={NODES.find((n) => n.id === hoveredId)!} />
        )}
      </div>
    </section>
  );
}

const ROLE_CLASSES: Record<NodeDef["role"], string> = {
  // Cream hairline — quiet, plain "thing you have"
  input: "bg-bx-surface border-bx-line text-bx-ink",
  integration: "bg-bx-surface border-bx-line text-bx-ink",
  // Evergreen accent — the LLM agents
  agent:
    "bg-bx-accentSoft border-bx-accent text-bx-ink shadow-[0_0_0_3px_rgba(30,58,46,0.06)]",
  // Inverted dark ink with cream text — the human steps POP as the focal
  // points of the diagram. This is the most visually heavy treatment.
  human:
    "bg-bx-ink border-bx-ink text-bx-bg shadow-[0_4px_18px_-6px_rgba(21,20,15,0.45)]",
  // Output (Salesforce commit) is just another integration; the position
  // at the bottom is what tells you it's the end.
  output: "bg-bx-surface border-bx-line text-bx-ink",
};

function FlowBox({
  node,
  hovered,
  onEnter,
  onLeave,
}: {
  node: NodeDef;
  hovered: boolean;
  onEnter: () => void;
  onLeave: () => void;
}) {
  // viewBox is 700×800. Convert center coords to %.
  const leftPct = (node.cx / 700) * 100;
  const topPct = (node.cy / 800) * 100;
  return (
    <button
      type="button"
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      onFocus={onEnter}
      onBlur={onLeave}
      className={[
        "absolute -translate-x-1/2 -translate-y-1/2 text-center border transition-all duration-150",
        node.small ? "px-3 py-1.5 min-w-[110px]" : "px-4 py-2.5 min-w-[140px]",
        ROLE_CLASSES[node.role],
        hovered ? "scale-[1.04] z-20" : "z-10",
        "cursor-help",
      ].join(" ")}
      style={{ left: `${leftPct}%`, top: `${topPct}%` }}
      aria-label={node.label}
      aria-describedby={`tip-${node.id}`}
    >
      <div
        className={[
          "font-serif tracking-tightest leading-tight",
          node.small ? "text-[13px]" : "text-[15px]",
        ].join(" ")}
      >
        {node.label}
      </div>
      <div
        className={[
          "bx-stamp uppercase mt-0.5",
          node.role === "agent" ? "text-bx-accent" : "",
          // Human nodes have a dark fill, so the stamp needs a cream tint
          // to stay legible. Keep it slightly subdued (70% opacity) so
          // the label is still the dominant element.
          node.role === "human" ? "text-bx-bg/70" : "",
        ].join(" ")}
      >
        {node.stamp}
      </div>
    </button>
  );
}

function Tooltip({ node }: { node: NodeDef }) {
  // Pick a side so the tooltip doesn't get clipped — left half of the
  // diagram → tooltip on the right; right half → on the left.
  const onLeft = node.cx >= 350;
  const leftPct = (node.cx / 700) * 100;
  const topPct = (node.cy / 800) * 100;
  return (
    <div
      id={`tip-${node.id}`}
      role="tooltip"
      className={[
        "absolute z-30 max-w-[280px] p-4 bg-bx-bg border border-bx-ink shadow-[0_12px_24px_-12px_rgba(21,20,15,0.25)] pointer-events-none",
        "animate-[fadeInUp_180ms_ease-out]",
      ].join(" ")}
      style={{
        left: `${leftPct}%`,
        top: `${topPct}%`,
        transform: onLeft
          ? "translate(-110%, -50%)"
          : "translate(10%, -50%)",
      }}
    >
      <div className="bx-eyebrow mb-1 text-bx-accent uppercase">
        {node.role}
      </div>
      <div className="font-serif text-[16px] tracking-tightest text-bx-ink leading-tight mb-2">
        {node.label}
      </div>
      <div className="text-[12.5px] text-bx-ink2 leading-relaxed">
        {node.tooltip}
      </div>
    </div>
  );
}

// =========================================================================
// LEGEND — color-coding key
// =========================================================================

function Legend() {
  return (
    <div className="mb-20 mx-auto max-w-2xl bx-card p-4 flex flex-wrap items-center justify-center gap-x-8 gap-y-2">
      <LegendItem swatchClass="bg-bx-accentSoft border-bx-accent" label="Agent" />
      <LegendItem swatchClass="bg-bx-surface border-bx-line" label="Integration" />
      <LegendItem swatchClass="bg-bx-ink border-bx-ink" label="You · human in the loop" />
    </div>
  );
}

function LegendItem({
  swatchClass,
  label,
}: {
  swatchClass: string;
  label: string;
}) {
  return (
    <div className="inline-flex items-center gap-2">
      <span className={["inline-block w-4 h-4 border", swatchClass].join(" ")} />
      <span className="bx-eyebrow text-bx-ink">{label}</span>
    </div>
  );
}

// =========================================================================
// CATALOG — what's in the system
// =========================================================================

function Catalog() {
  return (
    <section className="mb-12">
      <h2 className="font-serif text-[28px] tracking-tightest text-bx-ink mb-6">
        What's in the system.
      </h2>
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <LaneCol
          title="Agents"
          subtitle="3 · LLM calls with structured output"
          accent
        >
          <CatalogItem
            num="01"
            name="Iris"
            sub="OCR · vision · ~20s · photo input"
            blurb="The eye. Reads handwriting from a phone photo or whiteboard image and turns it into a clean transcript. Only fires on the photo-of-notes input path."
          />
          <CatalogItem
            num="02"
            name="Cipher"
            sub="identify · text · ~8s · runs first"
            blurb="Decodes the call. Reads a transcript and resolves who's the portfolio company, who are the named people on the call."
          />
          <CatalogItem
            num="03"
            name="Codex"
            sub="extract · text · ~45s · runs in parallel"
            blurb="Compiles the record. Reads the same transcript against a procurement-flavored significance rubric and produces the meeting summary, action items, Salesforce writes, and follow-up email drafts."
          />
        </LaneCol>

        <LaneCol
          title="Integrations"
          subtitle="3 · deterministic services"
        >
          <CatalogItem
            num="A"
            name="Read.ai"
            sub="MCP · transcript source"
            blurb="Pull a meeting transcript from your Read.ai workspace. OAuth 2.1 with PKCE; live MCP tool calls for listing meetings and fetching the transcript text."
          />
          <CatalogItem
            num="B"
            name="Microsoft Graph"
            sub="REST · calendar + drafts"
            blurb="List Outlook calendar events and push email drafts to your Drafts folder. OAuth 2.0 with PKCE; never sends mail on your behalf."
          />
          <CatalogItem
            num="C"
            name="Salesforce"
            sub="MCP · lookup + writes"
            blurb="Search Accounts and Contacts (SOSL via the Lightning find engine); create and update Tasks, Contacts, Opportunities via Hosted MCP."
          />
        </LaneCol>

        <LaneCol
          title="You"
          subtitle="2 · human-in-the-loop"
          human
        >
          <CatalogItem
            num="i"
            name="Confirm entities"
            sub="bind transcript → Salesforce"
            blurb="Pick the portfolio company, optional primary opportunity, and the right contact for each named person. Override anything the agent guessed."
            human
          />
          <CatalogItem
            num="ii"
            name="Review wizard"
            sub="approve / edit / reject"
            blurb="Three steps — meeting summary, Salesforce writes, follow-up emails. Approve what should commit. Nothing reaches Salesforce until you do."
            human
          />
        </LaneCol>
      </div>
    </section>
  );
}

function LaneCol({
  title,
  subtitle,
  accent,
  human,
  children,
}: {
  title: string;
  subtitle: string;
  accent?: boolean;
  human?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={[
        "border p-5 flex flex-col",
        accent
          ? "border-bx-accent bg-bx-accentSoft"
          : human
            ? "border-bx-ink bg-bx-mist"
            : "border-bx-line bg-bx-surface",
      ].join(" ")}
    >
      <div className="flex items-baseline justify-between mb-4 pb-3 border-b border-bx-lineSoft">
        <h3 className="font-serif text-[22px] tracking-tightest text-bx-ink leading-none">
          {title}
        </h3>
        <span className="bx-stamp uppercase">{subtitle}</span>
      </div>
      <div className="space-y-3 flex-1">{children}</div>
    </div>
  );
}

function CatalogItem({
  num,
  name,
  sub,
  blurb,
  human,
}: {
  num: string;
  name: string;
  sub: string;
  blurb: string;
  human?: boolean;
}) {
  return (
    <div className="border border-bx-line bg-bx-surface p-4">
      <div className="flex items-center gap-3 mb-2">
        <span
          className={[
            "bx-plate",
            human ? "border border-bx-ink text-bx-ink" : "text-bx-muted",
          ].join(" ")}
        >
          {num}
        </span>
        <div className="min-w-0">
          <div className="font-serif text-[16px] tracking-tightest text-bx-ink leading-tight">
            {name}
          </div>
          <div className="bx-stamp mt-0.5 uppercase">{sub}</div>
        </div>
      </div>
      <p className="text-[13px] text-bx-ink2 leading-snug">{blurb}</p>
    </div>
  );
}

