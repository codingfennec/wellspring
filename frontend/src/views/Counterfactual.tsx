import { useEffect, useRef, useState } from "react";
import {
  getSimulation,
  getShardDashboard,
  listShards,
  listSimulations,
  runSimulation,
  type ModelFaucet,
  type ModelRecipe,
  type ModelSink,
  type Perturbations,
  type ShardDashboard,
  type ShardSummary,
  type Simulation,
} from "../api";
import { Button, ErrorState, EmptyState, Panel, PanelTitle } from "../components/ui";
import { IconSim } from "../components/icons";
import { DiffCard } from "./DiffCard";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

type Row = { key: string; mult: string };

const SECTIONS: { id: "faucets" | "sinks" | "recipes"; label: string; hint: string }[] = [
  { id: "faucets", label: "Faucets", hint: "Scale a faucet's output rate for the whole range" },
  { id: "sinks", label: "Sinks", hint: "Scale a sink's drain rate" },
  { id: "recipes", label: "Recipes", hint: "Scale every event attributed to a recipe (yield ×)" },
];

export function Counterfactual() {
  const [shards, setShards] = useState<ShardSummary[] | null>(null);
  const [shardKey, setShardKey] = useState("");
  const [model, setModel] = useState<ShardDashboard | null>(null);
  const [baselines, setBaselines] = useState<Simulation[]>([]);
  const [baselineId, setBaselineId] = useState<number | null>(null);
  const [rows, setRows] = useState<Record<string, Row[]>>({ faucets: [], sinks: [], recipes: [] });
  const [start, setStart] = useState(() => String(Math.floor(Date.now() / 1000) - 3600));
  const [end, setEnd] = useState(() => String(Math.floor(Date.now() / 1000)));
  const [bucket, setBucket] = useState("60");
  const [busy, setBusy] = useState(false);
  const [snapshot, setSnapshot] = useState<Simulation | null>(null);
  const [error, setError] = useState<string | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function loadShardData(key: string) {
    try {
      const [dashboard, history] = await Promise.all([
        getShardDashboard(key),
        listSimulations(key),
      ]);
      if (!mounted.current) return;
      setModel(dashboard);
      const done = history.filter((row) => row.status === "done");
      setBaselines(done);
      // Prefer an unperturbed baseline so the diff shows real deltas; fall
      // back to the newest completed snapshot when every baseline is a what-if.
      const preferred = done.find((row) => !row.perturbations) ?? done[0];
      setBaselineId(preferred ? preferred.id : null);
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    }
  }

  useEffect(() => {
    void (async () => {
      try {
        const list = await listShards();
        if (!mounted.current) return;
        setShards(list);
        if (list.length) {
          setShardKey(list[0].key);
          void loadShardData(list[0].key);
        }
      } catch (err) {
        if (mounted.current) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function pickShard(key: string) {
    setShardKey(key);
    setModel(null);
    setBaselines([]);
    setBaselineId(null);
    setRows({ faucets: [], sinks: [], recipes: [] });
    setSnapshot(null);
    setError(null);
    void loadShardData(key);
  }

  function addRow(section: string) {
    setRows((prev) => ({ ...prev, [section]: [...prev[section], { key: "", mult: "0.8" }] }));
  }

  function updateRow(section: string, index: number, patch: Partial<Row>) {
    setRows((prev) => ({
      ...prev,
      [section]: prev[section].map((row, i) => (i === index ? { ...row, ...patch } : row)),
    }));
  }

  function removeRow(section: string, index: number) {
    setRows((prev) => ({ ...prev, [section]: prev[section].filter((_, i) => i !== index) }));
  }

  function collectPerturbations(): Perturbations | null {
    const out: Perturbations = {};
    let count = 0;
    for (const section of SECTIONS) {
      const map: Record<string, number> = {};
      for (const row of rows[section.id]) {
        if (!row.key) continue;
        const mult = Number(row.mult);
        if (!Number.isFinite(mult) || mult <= 0) {
          setError(`${section.label} multipliers must be numbers > 0.`);
          return null;
        }
        map[row.key] = mult;
        count += 1;
      }
      if (Object.keys(map).length) out[section.id] = map;
    }
    if (!count) {
      setError("Add at least one perturbation row first.");
      return null;
    }
    return out;
  }

  async function run() {
    if (!shardKey) return;
    const parsedStart = Number(start);
    const parsedEnd = Number(end);
    const parsedBucket = Number(bucket);
    if (!Number.isFinite(parsedStart) || !Number.isFinite(parsedEnd) || parsedEnd <= parsedStart) {
      setError("Range must be valid epoch seconds with end after start.");
      return;
    }
    if (!Number.isFinite(parsedBucket) || parsedBucket <= 0) {
      setError("Bucket size must be a number > 0 seconds.");
      return;
    }
    if (baselineId === null) {
      setError("Pick a completed baseline snapshot to diff against.");
      return;
    }
    const perturbations = collectPerturbations();
    if (!perturbations) return;
    setBusy(true);
    setError(null);
    setSnapshot(null);
    try {
      const queued = await runSimulation({
        shard: shardKey,
        name: `what-if ${shardKey}`,
        start: parsedStart,
        end: parsedEnd,
        bucketSize: parsedBucket,
        perturbations,
        baseline: baselineId,
      });
      for (let i = 0; i < 40; i++) {
        await new Promise((r) => setTimeout(r, 500));
        const snap = await getSimulation(queued.id);
        if (!mounted.current) return;
        setSnapshot(snap);
        if (snap.status !== "running") {
          void loadShardData(shardKey);
          return;
        }
      }
      setError("Counterfactual run did not settle within 20 seconds — check snapshot history.");
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  function options(section: string): { key: string; label: string }[] {
    if (!model) return [];
    if (section === "faucets") {
      return (model.faucets as ModelFaucet[]).map((f) => ({ key: f.key, label: `${f.name} (${f.resource}, ${f.rate}/s)` }));
    }
    if (section === "sinks") {
      return (model.sinks as ModelSink[]).map((s) => ({ key: s.key, label: `${s.name} (${s.resource}, −${s.rate}/s)` }));
    }
    return (model.recipes as ModelRecipe[]).map((r) => ({
      key: r.key,
      label: `${r.name} → ${r.outputs.map((o) => o.resource).join(", ")}`,
    }));
  }

  return (
    <Panel>
      <PanelTitle>Counterfactual what-if</PanelTitle>
      <p className="mt-2 text-sm text-muted">
        Scale a faucet, sink, or recipe yield, re-run the engine over the same range, and diff
        the result against a stored baseline snapshot.
      </p>
      {shards === null ? (
        <div className="mt-4 text-sm text-muted">Loading shards…</div>
      ) : shards.length === 0 ? (
        <div className="mt-4">
          <EmptyState
            title="No shards yet"
            body="Seed the demo world (.venv/bin/python -m backend.seed) or ingest events, then run a baseline snapshot to diff against."
            icon={<IconSim className="h-6 w-6" />}
          />
        </div>
      ) : (
        <div className="mt-4 space-y-4">
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <label className="flex flex-col gap-1 text-xs text-muted">
              Shard
              <select className={inputClass} value={shardKey} onChange={(e) => pickShard(e.target.value)}>
                {shards.map((s) => (
                  <option key={s.key} value={s.key}>{s.name}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">
              Baseline snapshot
              <select
                className={inputClass}
                value={baselineId === null ? "" : String(baselineId)}
                onChange={(e) => setBaselineId(e.target.value ? Number(e.target.value) : null)}
                title="Completed snapshot to diff against"
              >
                <option value="" disabled>
                  {baselines.length ? "pick a baseline" : "no completed snapshots"}
                </option>
                {baselines.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.name} (#{row.id}){row.perturbations ? " · perturbed" : ""}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">
              Start / End (epoch s)
              <div className="flex gap-2">
                <input className={inputClass} type="number" step="any" value={start} onChange={(e) => setStart(e.target.value)} />
                <input className={inputClass} type="number" step="any" value={end} onChange={(e) => setEnd(e.target.value)} />
              </div>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">
              Bucket size (s)
              <input className={inputClass} type="number" min={1} step="any" value={bucket} onChange={(e) => setBucket(e.target.value)} />
            </label>
          </div>

          {model === null ? (
            <div className="text-sm text-muted">Loading model…</div>
          ) : (
            <div className="space-y-3">
              {SECTIONS.map((section) => (
                <div key={section.id}>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs uppercase tracking-wide text-muted" title={section.hint}>
                      {section.label}
                    </span>
                    <Button onClick={() => addRow(section.id)} title={`Add a ${section.label.toLowerCase()} perturbation`}>
                      + Add {section.label.toLowerCase()}
                    </Button>
                  </div>
                  <div className="mt-2 space-y-2">
                    {rows[section.id].length === 0 ? (
                      <p className="text-xs text-muted">{section.hint}</p>
                    ) : (
                      rows[section.id].map((row, index) => (
                        <div key={index} className="flex items-center gap-2">
                          <select
                            className={`${inputClass} min-w-0 flex-1`}
                            value={row.key}
                            onChange={(e) => updateRow(section.id, index, { key: e.target.value })}
                          >
                            <option value="" disabled>pick {section.label.toLowerCase()}</option>
                            {options(section.id).map((opt) => (
                              <option key={opt.key} value={opt.key}>{opt.label}</option>
                            ))}
                          </select>
                          <input
                            className={`${inputClass} w-20 shrink-0 font-mono`}
                            type="number"
                            step="0.05"
                            min="0.01"
                            value={row.mult}
                            onChange={(e) => updateRow(section.id, index, { mult: e.target.value })}
                            title="Multiplier, e.g. 0.8 = −20%"
                          />
                          <button
                            type="button"
                            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md border border-edge bg-panel-2 text-muted hover:border-bad/60 hover:text-bad focus:outline-none focus:ring-2 focus:ring-accent/50"
                            onClick={() => removeRow(section.id, index)}
                            title="Remove this perturbation"
                            aria-label={`Remove ${section.label.toLowerCase()} perturbation ${index + 1}`}
                          >
                            ×
                          </button>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <Button variant="primary" onClick={() => void run()} disabled={busy} title="Run the perturbed simulation and diff it">
              <IconSim className="h-4 w-4" />
              {busy ? "Running…" : "Run counterfactual"}
            </Button>
            {baselines.length === 0 && model ? (
              <span className="text-xs text-muted">Run a baseline snapshot first — the diff needs one to compare against.</span>
            ) : null}
          </div>
        </div>
      )}

      {error ? (
        <div className="mt-3">
          <ErrorState message={error} onRetry={() => void run()} retryTitle="Retry the counterfactual run" />
        </div>
      ) : null}

      {snapshot ? (
        <div className="mt-4 space-y-3">
          {snapshot.status === "failed" ? (
            <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
              Counterfactual run failed: {snapshot.error ?? "unknown error"}
            </div>
          ) : snapshot.status === "running" || !snapshot.result ? (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Run #{snapshot.id} is executing the engine…
            </div>
          ) : snapshot.result.diff ? (
            <DiffCard diff={snapshot.result.diff} perturbations={snapshot.perturbations} />
          ) : (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Run #{snapshot.id} finished but produced no diff (baseline unavailable).
            </div>
          )}
        </div>
      ) : null}
    </Panel>
  );
}