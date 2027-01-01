import { Chip } from "../components/ui";
import type { CounterfactualDiff, MetricDelta, Perturbations } from "../api";

/** Signed delta rendering: positive = amber (stock grows), negative = teal. */

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtSigned(n: number): string {
  return n > 0 ? `+${fmt(n)}` : fmt(n); // fmt keeps the "-" for negatives
}

function deltaClass(delta: number | null): string {
  if (delta === null) return "text-muted";
  if (delta > 0) return "text-warn";
  if (delta < 0) return "text-accent";
  return "text-muted";
}

function fmtMetric(value: number | null): string {
  return value === null ? "no data" : fmt(value);
}

const METRIC_ROWS: { key: keyof CounterfactualDiff["metrics"]; label: string }[] = [
  { key: "faucet_total", label: "Created" },
  { key: "sink_total", label: "Destroyed" },
  { key: "net_total", label: "Net stock" },
  { key: "inflation_index", label: "Inflation index" },
  { key: "sink_to_faucet_ratio", label: "Sink → faucet" },
];

/** One comparison row: label, baseline, counterfactual, signed delta. */
function CompareRow({ label, delta }: { label: string; delta: MetricDelta }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-3 gap-y-0.5 py-1.5">
      <span className="min-w-0 truncate text-xs text-muted" title={label}>{label}</span>
      <span className="w-20 text-right font-mono text-xs text-muted">{fmtMetric(delta.baseline)}</span>
      <span className="w-20 text-right font-mono text-xs text-ink">{fmtMetric(delta.counterfactual)}</span>
      <span className={`w-24 text-right font-mono text-xs ${deltaClass(delta.delta)}`}>
        {delta.delta === null ? "—" : fmtSigned(delta.delta)}
      </span>
    </div>
  );
}

export function DiffCard({ diff, perturbations }: { diff: CounterfactualDiff; perturbations?: Perturbations | null }) {
  const chips: string[] = [];
  for (const [, map] of [
    ["faucets", perturbations?.faucets],
    ["sinks", perturbations?.sinks],
    ["recipes", perturbations?.recipes],
  ] as const) {
    if (!map) continue;
    for (const [key, mult] of Object.entries(map)) chips.push(`${key} ×${mult}`);
  }
  const rows = [...diff.resources].sort(
    (a, b) => Math.abs(b.delta?.net ?? 0) - Math.abs(a.delta?.net ?? 0),
  );

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">Counterfactual diff</span>
        {chips.map((chip) => (
          <Chip key={chip} tone="warn">{chip}</Chip>
        ))}
        {diff.conservation ? (
          <Chip tone="ok">conservation holds</Chip>
        ) : (
          <Chip tone="bad">conservation broken</Chip>
        )}
      </div>

      <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
        <div className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-3 border-b border-edge pb-1.5">
          <span className="text-[11px] uppercase tracking-wide text-muted">Metric</span>
          <span className="w-20 text-right text-[11px] uppercase tracking-wide text-muted">Baseline</span>
          <span className="w-20 text-right text-[11px] uppercase tracking-wide text-muted">Counter</span>
          <span className="w-24 text-right text-[11px] uppercase tracking-wide text-muted">Δ</span>
        </div>
        <div className="divide-y divide-edge/60">
          {METRIC_ROWS.map(({ key, label }) => (
            <CompareRow key={key} label={label} delta={diff.metrics[key]} />
          ))}
        </div>
      </div>

      <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
        <div className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-3 border-b border-edge pb-1.5">
          <span className="text-[11px] uppercase tracking-wide text-muted">Resource</span>
          <span className="w-20 text-right text-[11px] uppercase tracking-wide text-muted">Base net</span>
          <span className="w-20 text-right text-[11px] uppercase tracking-wide text-muted">Counter net</span>
          <span className="w-24 text-right text-[11px] uppercase tracking-wide text-muted">Δ net</span>
        </div>
        <div className="divide-y divide-edge/60">
          {rows.map((row) => (
            <div
              key={row.resource}
              className="grid grid-cols-[minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-3 py-1.5"
            >
              <span className="min-w-0 truncate font-mono text-xs text-ink" title={row.resource}>
                {row.resource}
                {row.status_changed ? <span className="ml-2 text-warn" title="status changed">⇄</span> : null}
              </span>
              <span className="w-20 text-right font-mono text-xs text-muted">
                {row.baseline ? fmt(row.baseline.net) : "—"}
              </span>
              <span className="w-20 text-right font-mono text-xs text-ink">
                {row.counterfactual ? fmt(row.counterfactual.net) : "—"}
              </span>
              <span className={`w-24 text-right font-mono text-xs ${deltaClass(row.delta?.net ?? null)}`}>
                {row.delta ? fmtSigned(row.delta.net) : "—"}
              </span>
            </div>
          ))}
        </div>
      </div>

      {(diff.dead.gained.length > 0 || diff.dead.lost.length > 0) && (
        <div className="flex flex-wrap items-center gap-2">
          {diff.dead.gained.map((key) => (
            <Chip key={`g-${key}`} tone="bad">newly dead: {key}</Chip>
          ))}
          {diff.dead.lost.map((key) => (
            <Chip key={`l-${key}`} tone="ok">no longer dead: {key}</Chip>
          ))}
        </div>
      )}
    </div>
  );
}