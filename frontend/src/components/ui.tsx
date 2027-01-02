import type { ReactNode } from "react";

/** Styled building blocks so no raw browser defaults leak into the UI. */

export function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`rounded-lg border border-edge bg-panel p-4 ${className}`}>
      {children}
    </section>
  );
}

export function PanelTitle({ children }: { children: ReactNode }) {
  return (
    <h2 className="text-sm font-semibold tracking-wide text-muted uppercase">
      {children}
    </h2>
  );
}

export function Button({
  children,
  onClick,
  variant = "ghost",
  title,
  disabled,
  type = "button",
}: {
  children: ReactNode;
  onClick?: () => void;
  variant?: "primary" | "ghost";
  title?: string;
  disabled?: boolean;
  type?: "button" | "submit";
}) {
  const base =
    "inline-flex h-9 items-center justify-center gap-2 rounded-md px-3 text-sm font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed";
  const styles =
    variant === "primary"
      ? "bg-accent text-canvas hover:bg-accent-dim"
      : "border border-edge bg-panel-2 text-ink hover:border-accent/60";
  return (
    <button type={type} className={`${base} ${styles}`} onClick={onClick} title={title} disabled={disabled}>
      {children}
    </button>
  );
}

export function Chip({
  children,
  tone = "muted",
}: {
  children: ReactNode;
  tone?: "muted" | "ok" | "warn" | "bad";
}) {
  const tones = {
    muted: "border-edge text-muted",
    ok: "border-accent/40 text-accent",
    warn: "border-warn/40 text-warn",
    bad: "border-bad/40 text-bad",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-xs ${tones[tone]}`}
    >
      {children}
    </span>
  );
}

export function Stat({ label, value, tone }: { label: string; value: string; tone?: "ok" | "warn" | "bad" }) {
  const color = tone === "ok" ? "text-accent" : tone === "warn" ? "text-warn" : tone === "bad" ? "text-bad" : "text-ink";
  return (
    <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
      <div className="text-[11px] uppercase tracking-wide text-muted">{label}</div>
      <div className={`font-mono text-sm ${color}`}>{value}</div>
    </div>
  );
}

/** Loading state: pulsing accent dot + terse label. `compact` = inline text. */
export function LoadingState({ label, compact = false }: { label: string; compact?: boolean }) {
  const dot = <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-accent" aria-hidden />;
  if (compact) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted" role="status">
        {dot}
        {label}
      </p>
    );
  }
  return (
    <section className="flex items-center gap-2 rounded-lg border border-edge bg-panel px-4 py-3 text-sm text-muted" role="status">
      {dot}
      {label}
    </section>
  );
}

/** Error state: exact message in `bad`, plus a retry when one is possible. */
export function ErrorState({
  message,
  onRetry,
  retryTitle,
}: {
  message: string;
  onRetry?: () => void;
  retryTitle?: string;
}) {
  return (
    <div
      role="alert"
      className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-bad/40 bg-panel px-4 py-3"
    >
      <span className="text-sm text-bad">{message}</span>
      {onRetry ? (
        <Button onClick={onRetry} title={retryTitle ?? "Retry the failed request"}>
          Retry
        </Button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  body,
  icon,
}: {
  title: string;
  body: string;
  icon?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-lg border border-dashed border-edge bg-panel/50 px-6 py-12 text-center">
      {icon ? <div className="text-accent">{icon}</div> : null}
      <h3 className="text-base font-semibold">{title}</h3>
      <p className="max-w-md text-sm text-muted">{body}</p>
    </div>
  );
}