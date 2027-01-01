import { useState, type FormEvent } from "react";
import { Button } from "../components/ui";
import { IconDrop } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

/**
 * Pre-auth gate: the studio only mounts once a session cookie resolves.
 * Demo credentials are shown because the seed ships two fixed demo accounts
 * (worldsmith/editor, scout/viewer) with a shared demo password.
 */
export function Login({ onSignIn }: { onSignIn: (username: string, password: string) => Promise<void> }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await onSignIn(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-full items-center justify-center p-4 sm:p-6">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center gap-2">
          <span className="h-2.5 w-2.5 rounded-full bg-accent" aria-hidden />
          <h1 className="text-lg font-semibold tracking-tight">Wellspring</h1>
        </div>

        <form onSubmit={(e) => void submit(e)} className="flex flex-col gap-4 rounded-lg border border-edge bg-panel p-5">
          <div className="flex items-start gap-3">
            <IconDrop className="mt-0.5 h-6 w-6 shrink-0 text-accent" />
            <p className="text-sm text-muted">
              Resource-flow balance studio. Sign in to read the worlds — editors can also
              ingest events and run simulations.
            </p>
          </div>

          <label className="flex flex-col gap-1 text-xs uppercase tracking-wide text-muted">
            Username
            <input
              className={inputClass}
              name="username"
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="worldsmith"
              spellCheck={false}
              required
            />
          </label>
          <label className="flex flex-col gap-1 text-xs uppercase tracking-wide text-muted">
            Password
            <input
              className={inputClass}
              type="password"
              name="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
              required
            />
          </label>

          {error && (
            <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
              {error}
            </div>
          )}

          <Button variant="primary" type="submit" disabled={busy} title="Sign in with your username and password">
            {busy ? "Signing in…" : "Sign in"}
          </Button>

          <div className="rounded-md border border-edge bg-panel-2 px-3 py-2 text-xs text-muted">
            <span className="uppercase tracking-wide">Demo accounts</span>
            <span className="mt-1 block font-mono">worldsmith · editor</span>
            <span className="font-mono">scout · viewer</span>
            <span className="font-mono">password: wellspring-demo</span>
          </div>
        </form>
      </div>
    </div>
  );
}