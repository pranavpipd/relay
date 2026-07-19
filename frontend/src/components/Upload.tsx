import { useRef, useState } from "react";

interface Props {
  onTranscript: (transcript: string) => void;
  onBack: () => void;
  error: string | null;
}

export default function Upload({ onTranscript, onBack, error }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragOver, setDragOver] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);

  const handleFile = async (file: File) => {
    setFileName(file.name);
    const text = await file.text();
    onTranscript(text);
  };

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
          Drop the transcript.
        </h2>
        <p className="text-[16px] text-bx-ink2 mt-3 max-w-xl">
          .txt or .vtt from Read.ai, Otter, Zoom, or Teams. The file stays
          local — only the text is sent to the agent.
        </p>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={async (e) => {
          e.preventDefault();
          setDragOver(false);
          const file = e.dataTransfer.files?.[0];
          if (file) await handleFile(file);
        }}
        onClick={() => inputRef.current?.click()}
        className={[
          "border-2 border-dashed p-16 text-center cursor-pointer transition-all duration-200",
          dragOver
            ? "border-bx-accent bg-bx-accentSoft"
            : "border-bx-line hover:border-bx-ink bg-bx-surface",
        ].join(" ")}
      >
        <div className="font-serif text-[26px] tracking-tightest text-bx-ink mb-2">
          Drag a transcript here
        </div>
        <div className="text-[14px] text-bx-ink2 mb-4">
          or click to choose a file
        </div>
        <div className="bx-stamp">.txt · .vtt · .md</div>
        {fileName && (
          <div className="bx-eyebrow text-bx-accent mt-5">{fileName}</div>
        )}
        <input
          ref={inputRef}
          type="file"
          accept=".txt,.vtt,.md,text/plain"
          className="hidden"
          onChange={async (e) => {
            const file = e.target.files?.[0];
            if (file) await handleFile(file);
          }}
        />
      </div>

      {error && (
        <div className="mt-6 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
          {error}
        </div>
      )}
    </div>
  );
}
