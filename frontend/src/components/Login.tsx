import { useState } from "react";

interface Props {
  onAuthenticated: () => void;
}

/** Single-password gate. Renders centered on the page when /api/gate/status
 *  reports `enabled: true, authenticated: false`. On success the parent
 *  re-checks gate status and reveals the app. */
export default function Login({ onAuthenticated }: Props) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    if (!password) return;
    setBusy(true);
    setErr(null);
    try {
      const res = await fetch("/api/gate/login", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ password }),
        credentials: "include", // ensures the Set-Cookie sticks
      });
      if (!res.ok) {
        if (res.status === 401) {
          setErr("That's not the password.");
        } else {
          setErr(`Login failed (${res.status}).`);
        }
        setBusy(false);
        return;
      }
      onAuthenticated();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen flex flex-col bx-paper">
      <div className="h-[3px] bg-bx-accent" aria-hidden />

      <main className="flex-1 flex items-center justify-center px-6">
        <form
          onSubmit={submit}
          className="w-full max-w-md bx-card p-10"
          aria-label="Sign in to Relay"
        >
          <div className="flex items-center gap-3 mb-8">
            <span
              className="inline-flex items-center justify-center w-14 h-11 bg-bx-ink text-bx-bg font-serif text-[17px] leading-none font-medium"
              style={{ letterSpacing: "0.06em" }}
            >
              Relay
            </span>
            <span className="leading-tight">
              <span className="block font-serif text-[24px] tracking-tightest text-bx-ink font-medium">
                Relay
              </span>
              <span className="block bx-eyebrow mt-0.5">
                Procurement intelligence
              </span>
            </span>
          </div>

          <h1 className="font-serif text-[28px] tracking-tightest text-bx-ink leading-tight mb-2">
            Enter access password.
          </h1>
          <p className="text-[14px] text-bx-ink2 leading-relaxed mb-7">
            This is a private demo. The password was shared with your
            invitation.
          </p>

          <label className="block">
            <span className="bx-eyebrow block mb-2">Password</span>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoFocus
              required
              className="w-full border border-bx-line bg-bx-bg px-3 py-2.5 text-[15px] focus:outline-none focus:border-bx-accent transition-colors"
            />
          </label>

          {err && (
            <div className="mt-4 text-[13px] text-bx-alarm border border-bx-alarm/40 bg-bx-alarmSoft px-4 py-3">
              {err}
            </div>
          )}

          <button
            type="submit"
            disabled={busy || !password}
            className="bx-btn-primary w-full mt-6"
          >
            {busy ? "Checking…" : "Enter →"}
          </button>
        </form>
      </main>

      <footer className="border-t border-bx-line">
        <div className="max-w-shell mx-auto px-8 py-5 flex items-center justify-between">
          <div className="bx-eyebrow">
            Relay · procurement intelligence
          </div>
          <div className="bx-stamp">
            private demo · do not redistribute
          </div>
        </div>
      </footer>
    </div>
  );
}
