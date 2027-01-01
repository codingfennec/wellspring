import { useState } from "react";
import { computeBalanceMetrics, type BalanceMetrics, type FlowSpec, type ResourceStatus } from "../api";
import { Button, Chip, Panel, PanelTitle, Stat } from "../components/ui";
import { IconChart } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

type Scenario = {
  id: string;
  label: string;
  hint: string;
  flows: FlowSpec[];
  resources: string[];
};

// Rates are per second; spans are in seconds. Emberfall mirrors the demo
// seed: a mining economy where refined metals pile up unconsumed (dead).
const SCENARIOS: Scenario[] = [
  {
    id: "emberfall",
    label: "Emberfall Reach",
    hint: "mining economy — refined metals pile up",
    resources: ["iron_ore", "copper_ore", "coal", "wheat", "iron_ingot", "copper_ingot", "steel_ingot", "bread"],
    flows: [
      { resource: "iron_ore", rate: 12, start: 0, end: 600 },
      { resource: "iron_ore", rate: -1.5, start: 0, end: 600 },
      { resource: "iron_ore", rate: -2, start: 0, end: 600 },
      { resource: "copper_ore", rate: 6, start: 0, end: 600 },
      { resource: "copper_ore", rate: -2, start: 0, end: 600 },
      { resource: "coal", rate: 9, start: 0, end: 600 },
      { resource: "coal", rate: -1, start: 0, end: 600 },
      { resource: "coal", rate: -2, start: 0, end: 600 },
      { resource: "wheat", rate: 15, start: 0, end: 600 },
      { resource: "wheat", rate: -2, start: 0, end: 600 },
      { resource: "wheat", rate: -3, start: 0, end: 600 },
      { resource: "iron_ingot", rate: 1, start: 0, end: 600 },
      { resource: "iron_ingot", rate: -1, start: 0, end: 600 },
      { resource: "copper_ingot", rate: 1, start: 0, end: 600 },
      { resource: "steel_ingot", rate: 1, start: 0, end: 600 },
      { resource: "bread", rate: 1, start: 0, end: 600 },
      { resource: "bread", rate: -8, start: 0, end: 600 },
    ],
  },
  {
    id: "balanced",
    label: "Balanced village",
    hint: "creation matches destruction exactly",
    resources: ["wheat", "bread"],
    flows: [
      { resource: "wheat", rate: 6, start: 0, end: 300 },
      { resource: "wheat", rate: -6, start: 0, end: 300 },
      { resource: "bread", rate: 3, start: 0, end: 300 },
      { resource: "bread", rate: -3, start: 0, end: 300 },
    ],
  },
  {
    id: "deflation",
    label: "Silver panic",
    hint: "sinks outpace faucets — stock drains",
    resources: ["silver", "gold"],
    flows: [
      { resource: "silver", rate: 2, start: 0, end: 120 },
      { resource: "silver", rate: -5, start: 0, end: 120 },
      { resource: "gold", rate: 4, start: 0, end: 120 },
      { resource: "gold", rate: -4, start: 0, end: 120 },
    ],
  },
];

const STATUS_TONE: Record<ResourceStatus, "muted" | "ok" | "warn" | "bad"> = {
  dead: "bad",
  growing: "warn",
  shrinking: "warn",
  stable: "ok",
  idle: "muted",
};

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtPrecise(n: number): string {
  return n.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

export function Metrics() {
  const [scenarioId, setScenarioId] = useState(SCENARIOS[0].id);
  const [bucket, setBucket] = useState("60");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<BalanceMetrics | null>(null);
  const [error, setError] = useState<string | null>(null);

  const scenario = SCENARIOS.find((s) => s.id === scenarioId) ?? SCENARIOS[0];

  function pickScenario(id: string) {
    const next = SCENARIOS.find((s) => s.id === id);
    if (!next) return;
    setScenarioId(id);
    setResult(null);
    setError(null);
  }

  async function run() {
    const parsedBucket = Number(bucket);
    if (!Number.isFinite(parsedBucket) || parsedBucket <= 0) {
      setError("Bucket size must be a number > 0 seconds.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setResult(await computeBalanceMetrics(scenario.flows, scenario.resources, parsedBucket));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const ratio = result?.sink_to_faucet_ratio ?? null;
  const maxVolume = Math.max(1, ...(result?.resources ?? []).flatMap((r) => [r.inflow, r.outflow]));

  return (
    <div className="space-y-4">
      <Panel>
        <PanelTitle>Balance metrics</PanelTitle>
        <p className="mt-2 text-sm text-muted">
          Compute world balance from accumulated flows: inflation index, sink-to-faucet ratio,
          per-resource velocity, and dead resources (created but never consumed).
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <label className="flex flex-col gap-1 text-xs text-muted">
            Scenario
            <select className={inputClass} value={scenarioId} onChange={(e) => pickScenario(e.target.value)}>
              {SCENARIOS.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label} — {s.hint}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">
            Bucket size (s)
            <input
              className={inputClass}
              type="number"
              min={1}
              step="any"
              value={bucket}
              onChange={(e) => setBucket(e.target.value)}
              title="Time bucket width used to align flows"
            />
          </label>
          <div className="flex items-end">
            <Button variant="primary" onClick={() => void run()} disabled={busy} title="Compute balance metrics from scenario flows">
              <IconChart className="h-4 w-4" />
              {busy ? "Computing…" : "Compute metrics"}
            </Button>
          </div>
        </div>
      </Panel>

      {error ? (
        <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
          {error}
        </div>
      ) : null}

      {result ? (
        <>
          {ratio === null ? (
            <div className="rounded-md border border-edge bg-panel-2 px-4 py-3 text-sm text-muted">
              No faucet activity — inflation and sink ratios have no baseline and read as
              no-data. Velocity is zero until flows exist.
            </div>
          ) : ratio > 1.001 ? (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Deflationary: sinks destroy {fmtPrecise(ratio)}× what faucets create — stock drains
              below replacement.
            </div>
          ) : ratio < 0.999 ? (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Inflationary: sinks destroy only {fmtPrecise(ratio)} of creation — stock grows without
              bound.
            </div>
          ) : (
            <div className="rounded-md border border-accent/40 bg-panel px-4 py-3 text-sm text-accent" role="status">
              Balanced: creation matches destruction (ratio {fmtPrecise(ratio)}).
            </div>
          )}

          {result.dead.length > 0 ? (
            <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
              {result.dead.length} dead resource{result.dead.length > 1 ? "s" : ""} — created but never
              consumed, so stock grows forever: <span className="font-mono">{result.dead.join(", ")}</span>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
            <Stat
              label="Inflation index"
              value={result.inflation_index === null ? "no data" : fmtPrecise(result.inflation_index)}
              tone={
                result.inflation_index === null
                  ? undefined
                  : result.inflation_index > 0.001
                    ? "warn"
                    : result.inflation_index < -0.001
                      ? "bad"
                      : "ok"
              }
            />
            <Stat
              label="Sink → faucet ratio"
              value={ratio === null ? "no data" : fmtPrecise(ratio)}
              tone={ratio === null ? undefined : Math.abs(ratio - 1) < 0.001 ? "ok" : "warn"}
            />
            <Stat
              label="Net stock change"
              value={fmt(result.net_total)}
              tone={result.net_total > 0 ? "warn" : result.net_total < 0 ? "bad" : "ok"}
            />
            <Stat label="Created" value={fmt(result.faucet_total)} />
            <Stat label="Destroyed" value={fmt(result.sink_total)} />
            <Stat label="Window" value={result.duration === null ? "—" : `${fmt(result.duration)} s`} />
          </div>

          <Panel>
            <PanelTitle>Per resource</PanelTitle>
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              {result.resources.map((row) => (
                <div key={row.resource} className="min-w-0 rounded-md border border-edge bg-panel-2 px-3 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 truncate font-mono text-sm" title={row.resource}>
                      {row.resource}
                    </span>
                    <Chip tone={STATUS_TONE[row.status]}>{row.status}</Chip>
                  </div>
                  <div className="mt-3 space-y-1.5">
                    <Bar label="inflow" value={row.inflow} max={maxVolume} className="bg-accent/70" />
                    <Bar label="outflow" value={row.outflow} max={maxVolume} className="bg-warn/70" />
                  </div>
                  <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
                    <div>
                      <div className="text-muted">net</div>
                      <div className="font-mono text-ink">{fmt(row.net)}</div>
                    </div>
                    <div>
                      <div className="text-muted">velocity</div>
                      <div className="font-mono text-ink">
                        {row.velocity === null ? "—" : `${fmt(row.velocity)} /s`}
                      </div>
                    </div>
                    <div>
                      <div className="text-muted">ratio</div>
                      <div className="font-mono text-ink">
                        {row.inflow > 0 ? fmtPrecise(row.outflow / row.inflow) : "—"}
                      </div>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </Panel>
        </>
      ) : (
        !error ? (
          <Panel>
            <div className="flex items-center gap-3 text-sm text-muted">
              <IconChart className="h-5 w-5 text-accent" />
              Pick a scenario and press <span className="text-ink">Compute metrics</span> to read
              inflation, sink balance, velocity, and dead resources.
            </div>
          </Panel>
        ) : null
      )}
    </div>
  );
}

function Bar({
  label,
  value,
  max,
  className,
}: {
  label: string;
  value: number;
  max: number;
  className: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="flex items-center gap-2">
      <span className="w-12 shrink-0 text-[11px] text-muted">{label}</span>
      <div className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-panel">
        <div className={`h-full rounded-full ${className}`} style={{ width: `${pct}%` }} />
      </div>
      <span className="w-16 shrink-0 text-right font-mono text-[11px] text-muted">{fmt(value)}</span>
    </div>
  );
}