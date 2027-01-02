import { useEffect, useRef, useState } from "react";
import {
  getSimulation,
  listShards,
  listSimulations,
  runSimulation,
  type ResourceMetric,
  type ShardSummary,
  type Simulation,
  type SimStatus,
} from "../api";
import { Button, Chip, EmptyState, ErrorState, LoadingState, Panel, PanelTitle, Stat } from "../components/ui";
import { IconSim } from "../components/icons";
import { Counterfactual } from "./Counterfactual";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

const STATUS_TONE: Record<string, "muted" | "ok" | "warn" | "bad"> = {
  dead: "bad",
  growing: "warn",
  shrinking: "warn",
  stable: "ok",
  idle: "muted",
};

const RUN_TONE: Record<SimStatus, "muted" | "ok" | "warn" | "bad"> = {
  running: "warn",
  done: "ok",
  failed: "bad",
};

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtPrecise(n: number): string {
  return n.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

export function Simulations({ canWrite }: { canWrite: boolean }) {
  const [shards, setShards] = useState<ShardSummary[] | null>(null);
  const [shardKey, setShardKey] = useState("");
  const [name, setName] = useState("");
  const [start, setStart] = useState(() => String(Math.floor(Date.now() / 1000) - 3600));
  const [end, setEnd] = useState(() => String(Math.floor(Date.now() / 1000)));
  const [bucket, setBucket] = useState("60");
  const [busy, setBusy] = useState(false);
  const [polling, setPolling] = useState(false);
  const [snapshot, setSnapshot] = useState<Simulation | null>(null);
  const [history, setHistory] = useState<Simulation[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function refreshHistory(key: string) {
    try {
      const rows = await listSimulations(key);
      if (mounted.current) setHistory(rows);
    } catch {
      if (mounted.current) setHistory([]);
    }
  }

  useEffect(() => {
    void (async () => {
      try {
        const rows = await listShards();
        if (!mounted.current) return;
        setShards(rows);
        if (rows.length && !shardKey) {
          setShardKey(rows[0].key);
          void refreshHistory(rows[0].key);
        }
      } catch (err) {
        if (mounted.current) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function pickShard(key: string) {
    setShardKey(key);
    setSnapshot(null);
    setError(null);
    void refreshHistory(key);
  }

  async function run() {
    const parsedStart = Number(start);
    const parsedEnd = Number(end);
    const parsedBucket = Number(bucket);
    if (!shardKey) {
      setError("Pick a shard first.");
      return;
    }
    if (!Number.isFinite(parsedStart) || !Number.isFinite(parsedEnd) || parsedEnd <= parsedStart) {
      setError("Range must be valid epoch seconds with end after start.");
      return;
    }
    if (!Number.isFinite(parsedBucket) || parsedBucket <= 0) {
      setError("Bucket size must be a number > 0 seconds.");
      return;
    }
    setBusy(true);
    setPolling(true);
    setError(null);
    try {
      const queued = await runSimulation({ shard: shardKey, name, start: parsedStart, end: parsedEnd, bucketSize: parsedBucket });
      // Poll until the run settles (fast worlds settle in one or two polls).
      for (let i = 0; i < 40; i++) {
        await new Promise((r) => setTimeout(r, 500));
        const snap = await getSimulation(queued.id);
        if (!mounted.current) return;
        setSnapshot(snap);
        if (snap.status !== "running") {
          void refreshHistory(shardKey);
          return;
        }
      }
      setError("Simulation did not settle within 20 seconds — check snapshot history.");
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (mounted.current) {
        setBusy(false);
        setPolling(false);
      }
    }
  }

  async function openSnapshot(id: number) {
    try {
      const snap = await getSimulation(id);
      if (mounted.current) {
        setSnapshot(snap);
        setError(null);
      }
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    }
  }

  const result = snapshot?.result ?? null;
  const ratio = result?.sink_to_faucet_ratio ?? null;
  const maxVolume = Math.max(1, ...(result?.resources ?? []).flatMap((r) => [r.inflow, r.outflow]));

  return (
    <div className="space-y-4">
      <Panel>
        <PanelTitle>Run a simulation</PanelTitle>
        <p className="mt-2 text-sm text-muted">
          Execute the engine over a shard's faucets, sinks, and timestamped events in a time range,
          and persist the outcome as a named snapshot.
        </p>
        {shards === null ? (
          <LoadingState label="Loading shards…" compact />
        ) : !canWrite ? (
          <div className="mt-4 flex items-center gap-3 rounded-md border border-edge bg-panel-2 px-3 py-3 text-sm text-muted">
            <IconSim className="h-5 w-5 shrink-0 text-muted" />
            Viewer role — running simulations and counterfactuals is editor-only.
            Snapshot history below stays readable.
          </div>
        ) : shards.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              title="No shards yet"
              body="Seed the demo world (.venv/bin/python -m backend.seed) or ingest events to create a shard, then run a simulation."
              icon={<IconSim className="h-6 w-6" />}
            />
          </div>
        ) : (
          <>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              <label className="flex flex-col gap-1 text-xs text-muted">
                Shard
                <select className={inputClass} value={shardKey} onChange={(e) => pickShard(e.target.value)}>
                  {shards.map((s) => (
                    <option key={s.key} value={s.key}>
                      {s.name} ({s.resources} resources, {s.events} events)
                    </option>
                  ))}
                </select>
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted">
                Snapshot name (optional)
                <input
                  className={inputClass}
                  type="text"
                  value={name}
                  maxLength={120}
                  placeholder="auto-generated"
                  onChange={(e) => setName(e.target.value)}
                  title="Name for the persisted snapshot"
                />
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
              <label className="flex flex-col gap-1 text-xs text-muted">
                Start (epoch s)
                <input className={inputClass} type="number" step="any" value={start} onChange={(e) => setStart(e.target.value)} />
              </label>
              <label className="flex flex-col gap-1 text-xs text-muted">
                End (epoch s)
                <input className={inputClass} type="number" step="any" value={end} onChange={(e) => setEnd(e.target.value)} />
              </label>
              <div className="flex items-end">
                <Button variant="primary" onClick={() => void run()} disabled={busy || polling} title="Queue a simulation run">
                  <IconSim className="h-4 w-4" />
                  {polling ? "Running…" : "Run simulation"}
                </Button>
              </div>
            </div>
          </>
        )}
      </Panel>

      {error ? (
        <ErrorState
          message={error}
          onRetry={canWrite ? () => void run() : undefined}
          retryTitle="Retry the simulation run"
        />
      ) : null}

      {snapshot ? (
        <SnapshotCard snapshot={snapshot} maxVolume={maxVolume} ratio={ratio} />
      ) : history && history.length > 0 ? (
        <Panel>
          <PanelTitle>Snapshot history</PanelTitle>
          <ul className="mt-3 divide-y divide-edge">
            {history.map((row) => (
              <li key={row.id} className="flex items-center justify-between gap-2 py-2">
                <button
                  type="button"
                  className="min-w-0 flex-1 truncate text-left text-sm text-ink hover:text-accent"
                  onClick={() => void openSnapshot(row.id)}
                  title="Open snapshot"
                >
                  {row.name}
                </button>
                <span className="hidden shrink-0 font-mono text-xs text-muted sm:block">{row.created_at}</span>
                <Chip tone={RUN_TONE[row.status]}>{row.status}</Chip>
              </li>
            ))}
          </ul>
        </Panel>
      ) : null}

      {!snapshot && !error && canWrite && history !== null && history.length === 0 && shards && shards.length > 0 ? (
        <Panel>
          <div className="flex items-center gap-3 text-sm text-muted">
            <IconSim className="h-5 w-5 text-accent" />
            Pick a range and press <span className="text-ink">Run simulation</span> to persist the
            first snapshot for this shard.
          </div>
        </Panel>
      ) : null}

      {canWrite ? <Counterfactual /> : null}
    </div>
  );
}

function SnapshotCard({
  snapshot,
  maxVolume,
  ratio,
}: {
  snapshot: Simulation;
  maxVolume: number;
  ratio: number | null;
}) {
  const result = snapshot.result;
  if (snapshot.status === "failed") {
    return (
      <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
        Simulation failed: {snapshot.error ?? "unknown error"}
      </div>
    );
  }
  if (snapshot.status === "running" || !result) {
    return (
      <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
        Run #{snapshot.id} is executing the engine…
      </div>
    );
  }
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">{snapshot.name}</span>
        <Chip tone="muted">run #{snapshot.id}</Chip>
        <Chip tone="ok">done</Chip>
      </div>
      {result.conservation ? (
        <div className="rounded-md border border-accent/40 bg-panel px-4 py-3 text-sm text-accent" role="status">
          Conservation holds: created − destroyed = net stock for every resource bucket.
        </div>
      ) : (
        <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
          Conservation check failed — bucket nets do not sum to totals.
        </div>
      )}
      {result.dead.length > 0 ? (
        <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
          {result.dead.length} dead resource{result.dead.length > 1 ? "s" : ""}:{" "}
          <span className="font-mono">{result.dead.join(", ")}</span>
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
        <Stat label="Sink → faucet ratio" value={ratio === null ? "no data" : fmtPrecise(ratio)} />
        <Stat label="Net stock change" value={fmt(result.net_total)} tone={result.net_total > 0 ? "warn" : result.net_total < 0 ? "bad" : "ok"} />
        <Stat label="Created" value={fmt(result.faucet_total)} />
        <Stat label="Destroyed" value={fmt(result.sink_total)} />
        <Stat label="Events" value={`${result.events_applied} applied / ${result.events_skipped} skipped`} />
      </div>
      <Panel>
        <PanelTitle>Per resource</PanelTitle>
        <div className="mt-3 grid gap-3 md:grid-cols-2">
          {result.resources.map((row) => (
            <ResourceCard key={row.resource} row={row} maxVolume={maxVolume} />
          ))}
        </div>
      </Panel>
    </>
  );
}

function ResourceCard({ row, maxVolume }: { row: ResourceMetric; maxVolume: number }) {
  return (
    <div className="min-w-0 rounded-md border border-edge bg-panel-2 px-3 py-3">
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
      <div className="mt-3 grid grid-cols-2 gap-2 text-xs">
        <div>
          <div className="text-muted">net</div>
          <div className="font-mono text-ink">{fmt(row.net)}</div>
        </div>
        <div>
          <div className="text-muted">velocity</div>
          <div className="font-mono text-ink">{row.velocity === null ? "—" : `${fmt(row.velocity)} /s`}</div>
        </div>
      </div>
    </div>
  );
}

function Bar({ label, value, max, className }: { label: string; value: number; max: number; className: string }) {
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