import { useState } from "react";

interface Props {
  onTranscript: (transcript: string) => void;
  onBack: () => void;
  error: string | null;
}

const SAMPLE = `Marcus Patel: Stanley, thanks for taking the call.
Stanley Hudson (Dunder Mifflin, VP Procurement): Of course.
Marcus: We're following up on the freight RFP. Where are we?
Stanley: Michael Scott in Scranton is pushing back. Says the new carrier is slower.
Marcus: Who can override Michael?
Stanley: Only David Wallace — he's our CEO now. He's not in your CRM yet.
...`;

export default function PasteNotes({ onTranscript, onBack, error }: Props) {
  const [text, setText] = useState("");
  const [touched, setTouched] = useState(false);

  const submit = () => {
    const trimmed = text.trim();
    if (trimmed.length < 30) {
      setTouched(true);
      return;
    }
    onTranscript(trimmed);
  };

  const tooShort = touched && text.trim().length < 30;
  const lines = text ? text.split("\n").length : 0;
  const chars = text.length;

  return (
    <div className="max-w-3xl">
      <button
        onClick={onBack}
        className="bx-eyebrow hover:text-bx-ink mb-8 inline-flex items-center gap-2 transition-colors"
      >
        ← Back
      </button>

      <div className="mb-10">
        <h2 className="font-serif text-[44px] leading-[1.05] tracking-tightest text-bx-ink">
          Paste your notes.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-2xl">
          OneNote, Word, a chat log, a typed memo — anything text. Same
          downstream flow as a recorded transcript.
        </p>
      </div>

      <div className="bx-card">
        <div className="flex items-center justify-between px-5 py-3 border-b border-bx-lineSoft bg-bx-mist">
          <span className="bx-eyebrow">Notes · plain text</span>
          <span className="bx-stamp tabular-nums">
            {lines.toString().padStart(3, "0")} lines · {chars.toString().padStart(4, "0")} chars
          </span>
        </div>
        <textarea
          value={text}
          onChange={(e) => {
            setText(e.target.value);
            if (touched) setTouched(false);
          }}
          rows={18}
          placeholder={SAMPLE}
          className="w-full bg-bx-surface px-5 py-4 text-[14.5px] leading-relaxed font-sans focus:outline-none placeholder:text-bx-muted placeholder:italic whitespace-pre-wrap resize-none"
        />
      </div>

      {tooShort && (
        <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          That looks too short. Paste at least a few sentences so the agent
          has something to reason about.
        </div>
      )}

      {error && (
        <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          {error}
        </div>
      )}

      <div className="mt-6 flex items-center justify-end gap-3">
        <button onClick={onBack} className="bx-btn-ghost">
          Cancel
        </button>
        <button
          onClick={submit}
          disabled={text.trim().length < 30}
          className="bx-btn-primary"
        >
          Begin →
        </button>
      </div>
    </div>
  );
}
