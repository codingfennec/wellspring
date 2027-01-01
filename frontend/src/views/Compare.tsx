/** Compare view: the same ecology questions across two shards, one table. */

import { useEffect, useMemo, useState } from "react";
import {
  compareShards,
  listShards,
  type CompareMetricTriple,
  type CompareResourceRow,
  type ShardComparison,
  type ShardSummary,
} from "../api";
import { Button, Chip, EmptyState, Panel, PanelTitle } from "../components/ui";
import { IconCompare } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtSigned(n: number): string {
  return n > 0 ? `+${fmt(n)}` : fmt(n);
}

function deltaClass(delta: number | null): string {
  if (delta === null) return "text-muted";
  if (delta > 0) return "text-warn";
  if (delta < 0) return "text-accent";
  return "text-muted";
}

const METRIC_LABELS: Record<keyof ShardComparison["metrics"], string> = {
  faucet_total: "Faucet total",
  sink_total: "Sink total",
  net_total: "Net stock",
  inflation_index: "Inflation index",
  sink_to_faucet_ratio: "Sink → faucet ratio",
};

/** One world-metric card: left value, right value, signed delta. */
function MetricCard({ label, triple }: { label: string; triple: CompareMetricTriple }) {
  return (
    <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
      <div className="text-[11px] uppercase tracking-wide text-muted">{label}</div>
      <div className="mt-1 grid grid-cols-2 gap-x-2 font-mono text-sm">
        <span className="text-ink" title="left shard">{triple.left === null ? "—" : fmt(triple.left)}</span>
        <span className="text-ink" title="right shard">{triple.right === null ? "—" : fmt(triple.right)}</span>
      </div>
      <div className={`mt-1 font-mono text-xs ${deltaClass(triple.delta)}`} title="right − left">
        {triple.delta === null ? "Δ —" : `Δ ${fmtSigned(triple.delta)}`}
      </div>
    </div>
  );
}

type SortKey = "key" | "delta" | "left" | "right";

/** Union resource table: per-side net, signed delta, mismatch markers. */
function CompareTable({ rows, leftName, rightName }: { rows: CompareResourceRow[]; leftName: string; rightName: string }) {
  const [sortKey, setSortKey] = useState<SortKey>("delta");
  const [desc, setDesc] = useState(true);

  const sorted = useMemo(() => {
    const value = (row: CompareResourceRow): number | string => {
      if (sortKey === "key") return row.key;
      if (sortKey === "left") return row.left?.net ?? Number.NEGATIVE_INFINITY;
      if (sortKey === "right") return row.right?.net ?? Number.NEGATIVE_INFINITY;
      return row.delta ?? Number.NEGATIVE_INFINITY;
    };
    return [...rows].sort((a, b) => {
      const av = value(a);
      const bv = value(b);
      if (typeof av === "string" || typeof bv === "string") {
        return String(av).localeCompare(String(bv)) * (desc ? -1 : 1);
      }
      return (av - bv) * (desc ? -1 : 1);
    });
  }, [rows, sortKey, desc]);

  function header(key: SortKey, label: string, title: string) {
    const active = sortKey === key;
    return (
      <th className="px-3 py-2 text-left">
        <button
          type="button"
          className={`inline-flex h-7 items-center gap-1 rounded px-1 text-[11px] font-semibold uppercase tracking-wide ${active ? "text-accent" : "text-muted hover:text-ink"}`}
          onClick={() => {
            if (sortKey === key) setDesc((v) => !v);
            else {
              setSortKey(key);
              setDesc(true);
            }
          }}
          title={title}
        >
          {label}
          <span aria-hidden>{active ? (desc ? "▾" : "▴") : "↕"}</span>
        </button>
      </th>
    );
  }

  function netCell(side: CompareResourceRow["left"]) {
    if (!side) return <span className="text-muted">—</span>;
    return (
      <span className="font-mono text-sm text-ink">
        {side.net === null ? "—" : fmt(side.net)}
        {side.status ? <span className="ml-1.5 text-[11px] text-muted">{side.status}</span> : null}
      </span>
    );
  }

  return (
    <div className="overflow-x-auto rounded-md border border-edge">
      <table className="w-full min-w-[520px] text-sm">
        <thead className="border-b border-edge bg-panel-2">
          <tr>
            {header("key", "Resource", "Sort by resource key")}
            {header("left", `Δ left · ${leftName}`, `Net stock in ${leftName}`)}
            {header("right", `Δ right · ${rightName}`, `Net stock in ${rightName}`)}
            {header("delta", "Δ net", "Signed net-stock delta, right − left")}
            <th className="px-3 py-2 text-left text-[11px] font-semibold uppercase tracking-wide text-muted">Where</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((row) => (
            <tr key={row.key} className="border-b border-edge/60 last:border-0">
              <td className="px-3 py-2">
                <div className="font-mono text-xs text-ink">{row.key}</div>
                <div className="text-xs text-muted">{row.name}</div>
              </td>
              <td className="px-3 py-2">{netCell(row.left)}</td>
              <td className="px-3 py-2">{netCell(row.right)}</td>
              <td className={`px-3 py-2 font-mono text-sm ${deltaClass(row.delta)}`}>
                {row.delta === null ? "—" : fmtSigned(row.delta)}
              </td>
              <td className="px-3 py-2">
                {row.only_in === null ? (
                  <span className="text-xs text-muted">both</span>
                ) : (
                  <Chip tone={row.only_in === "left" ? "ok" : "warn"}>
                    {row.only_in === "left" ? leftName : rightName}
                  </Chip>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Compare() {
  const [shards, setShards] = useState<ShardSummary[] | null>(null);
  const [leftKey, setLeftKey] = useState("");
  const [rightKey, setRightKey] = useState("");
  const [comparison, setComparison] = useState<ShardComparison | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [runId, setRunId] = useState(0);

  useEffect(() => {
    listShards()
      .then((rows) => {
        setShards(rows);
        if (!leftKey && rows.length > 0) setLeftKey(rows[0].key);
        if (!rightKey && rows.length > 1) setRightKey(rows[1].key);
      })
      .catch((err: Error) => setError(err.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!leftKey || !rightKey || leftKey === rightKey) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    compareShards(leftKey, rightKey)
      .then((result) => {
        if (!cancelled) setComparison(result);
      })
      .catch((err: Error) => {
        if (!cancelled) setError(err.message);
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [leftKey, rightKey, runId]);

  const mismatch = comparison?.mismatch;
  const hasMismatch = Boolean(mismatch && (mismatch.only_left.length > 0 || mismatch.only_right.length > 0));

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold">Ecology comparison</h1>
        <span className="text-sm text-muted">Two shards, one table: divergent inflation, sink/faucet balance, and dead resources.</span>
      </div>

      <Panel>
        <div className="grid gap-3 sm:grid-cols-[1fr_auto_1fr]">
          <label className="flex flex-col gap-1">
            <span className="text-[11px] uppercase tracking-wide text-muted">Left shard</span>
            <select className={inputClass} value={leftKey} onChange={(e) => setLeftKey(e.target.value)} title="Pick the left-hand world">
              {!shards || shards.length === 0 ? <option value="">No shards</option> : null}
              {shards?.map((s) => (
                <option key={s.key} value={s.key} disabled={s.key === rightKey}>{s.name}</option>
              ))}
            </select>
          </label>
          <div className="flex items-end pb-0.5">
            <Button
              onClick={() => {
                setLeftKey(rightKey);
                setRightKey(leftKey);
              }}
              title="Swap the two shards"
              disabled={!leftKey || !rightKey || leftKey === rightKey}
            >
              ⇄ Swap
            </Button>
          </div>
          <label className="flex flex-col gap-1">
            <span className="text-[11px] uppercase tracking-wide text-muted">Right shard</span>
            <select className={inputClass} value={rightKey} onChange={(e) => setRightKey(e.target.value)} title="Pick the right-hand world">
              {!shards || shards.length === 0 ? <option value="">No shards</option> : null}
              {shards?.map((s) => (
                <option key={s.key} value={s.key} disabled={s.key === leftKey}>{s.name}</option>
              ))}
            </select>
          </label>
        </div>
        <p className="mt-2 text-xs text-muted">
          Deltas are signed <span className="font-mono">right − left</span>. Metrics come from each shard's dashboard accumulation.
        </p>
      </Panel>

      {error ? (
        <Panel>
          <div className="flex flex-col gap-2">
            <p className="text-sm text-bad">Comparison failed: {error}</p>
            <Button onClick={() => setRunId((v) => v + 1)}>Retry</Button>
          </div>
        </Panel>
      ) : null}

      {!shards || shards.length < 2 ? (
        <EmptyState
          icon={<IconCompare className="h-8 w-8" />}
          title="Need two shards"
          body={
            shards === null
              ? "Loading the shard list…"
              : "Comparison needs at least two seeded worlds. Ingest events into a second shard key (Ingest view) to create one."
          }
        />
      ) : null}

      {comparison && !error ? (
        <>
          {hasMismatch && mismatch ? (
            <div className="flex flex-wrap gap-2">
              {mismatch.only_left.length > 0 ? (
                <Chip tone="ok">
                  only in {comparison.left.name}: {mismatch.only_left.join(", ")}
                </Chip>
              ) : null}
              {mismatch.only_right.length > 0 ? (
                <Chip tone="warn">
                  only in {comparison.right.name}: {mismatch.only_right.join(", ")}
                </Chip>
              ) : null}
              <Chip tone="muted">{mismatch.shared} shared resources</Chip>
            </div>
          ) : null}

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            {(Object.keys(METRIC_LABELS) as Array<keyof ShardComparison["metrics"]>).map((field) => (
              <MetricCard key={field} label={METRIC_LABELS[field]} triple={comparison.metrics[field]} />
            ))}
          </div>

          <div className="grid gap-3 lg:grid-cols-2">
            <Panel>
              <PanelTitle>Dead resources</PanelTitle>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Chip tone="bad">gained in {comparison.right.name}: {comparison.dead.gained.length ? comparison.dead.gained.join(", ") : "none"}</Chip>
                <Chip tone="ok">lost in {comparison.right.name}: {comparison.dead.lost.length ? comparison.dead.lost.join(", ") : "none"}</Chip>
              </div>
              <p className="mt-2 text-xs text-muted">
                Dead = created but never destroyed. Left: {comparison.dead.left.join(", ") || "none"} · Right: {comparison.dead.right.join(", ") || "none"}
              </p>
            </Panel>
            <Panel>
              <PanelTitle>Verdict</PanelTitle>
              <p className="mt-2 text-sm text-ink">
                {comparison.metrics.inflation_index.delta === null
                  ? "One side has no creation — no inflation baseline to compare."
                  : comparison.metrics.inflation_index.delta > 0
                    ? `${comparison.right.name} inflates faster than ${comparison.left.name}.`
                    : comparison.metrics.inflation_index.delta < 0
                      ? `${comparison.left.name} inflates faster than ${comparison.right.name}.`
                      : "Both ecologies inflate at the same rate."}
              </p>
            </Panel>
          </div>

          <Panel>
            <PanelTitle>Resource comparison</PanelTitle>
            <div className="mt-2">
              {comparison.resources.length === 0 ? (
                <p className="text-sm text-muted">No resources on either shard.</p>
              ) : (
                <CompareTable rows={comparison.resources} leftName={comparison.left.name} rightName={comparison.right.name} />
              )}
            </div>
          </Panel>
        </>
      ) : null}

      {loading && !error ? <p className="text-sm text-muted">Comparing ecologies…</p> : null}
    </div>
  );
}