/** Metrics dashboard: the five metric groups for one shard, from ingested events.
 *
 * Reads ``GET /api/shards/{key}/dashboard`` (balance metrics + top flow edges
 * + per-resource detail). Selecting a resource row opens the inspector drawer
 * with that resource's faucets, sinks, and recipe roles.
 */

import { useEffect, useState } from "react";
import {
  getShardDashboard,
  listShards,
  type ResourceDetail,
  type ShardDashboard,
} from "../api";
import { Button, Chip, EmptyState, Panel, PanelTitle, Stat } from "../components/ui";
import { IconChart, IconFlow } from "../components/icons";
import { ResourceTable } from "./metrics/ResourceTable";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtPrecise(n: number): string {
  return n.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

export function Metrics({
  onInspect,
  selectedKey,
}: {
  onInspect: (detail: ResourceDetail) => void;
  selectedKey: string | null;
}) {
  const [shards, setShards] = useState<string[]>([]);
  const [shardKey, setShardKey] = useState("");
  const [data, setData] = useState<ShardDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    let live = true;
    listShards()
      .then((rows) => {
        if (!live) return;
        setShards(rows.map((r) => r.key));
        // Default to the seeded shard that actually has events.
        setShardKey((current) => current || rows.find((r) => r.events > 0)?.key || rows[0]?.key || "");
      })
      .catch((err) => {
        if (live) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      live = false;
    };
  }, []);

  useEffect(() => {
    if (!shardKey) return;
    let live = true;
    setLoading(true);
    setError(null);
    getShardDashboard(shardKey)
      .then((d) => {
        if (live) setData(d);
      })
      .catch((err) => {
        if (live) setError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [shardKey, reloadNonce]);

  const metrics = data?.metrics ?? null;
  const ratio = metrics?.sink_to_faucet_ratio ?? null;

  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <PanelTitle>Balance metrics</PanelTitle>
            <p className="mt-1 text-sm text-muted">
              Inflation index, sink-to-faucet ratio, per-resource velocity, dead resources, and
              top flow edges — computed from {data ? `${data.events} ingested events` : "ingested events"}.
            </p>
          </div>
          <div className="flex w-full items-end gap-2 sm:w-auto">
            <label className="flex w-full flex-col gap-1 text-xs text-muted sm:w-56">
              Shard
              <select
                className={inputClass}
                value={shardKey}
                onChange={(e) => setShardKey(e.target.value)}
                disabled={shards.length === 0}
              >
                {shards.length === 0 ? <option value="">No shards</option> : null}
                {shards.map((key) => (
                  <option key={key} value={key}>
                    {key}
                  </option>
                ))}
              </select>
            </label>
            <Button
              onClick={() => setReloadNonce((n) => n + 1)}
              title="Recompute metrics from ingested events"
            >
              Recompute
            </Button>
          </div>
        </div>
        {data ? (
          <p className="mt-2 text-sm text-muted">
            <span className="font-medium text-ink">{data.shard.name}</span>
            <span className="font-mono text-xs"> · {data.shard.key}</span> — {data.shard.description}
          </p>
        ) : null}
      </Panel>

      {error ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-bad/40 bg-panel px-4 py-3" role="alert">
          <span className="text-sm text-bad">{error}</span>
          <Button onClick={() => setReloadNonce((n) => n + 1)} title="Retry the dashboard fetch">Retry</Button>
        </div>
      ) : null}

      {loading ? (
        <Panel>
          <p className="text-sm text-muted">Probing… computing metrics for {shardKey || "…"}</p>
        </Panel>
      ) : null}

      {!loading && !error && metrics && data ? (
        <>
          {ratio === null ? (
            <div className="rounded-md border border-edge bg-panel-2 px-4 py-3 text-sm text-muted">
              No faucet activity — inflation and sink ratios have no baseline and read as no-data.
            </div>
          ) : ratio > 1.001 ? (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Deflationary: sinks destroy {fmtPrecise(ratio)}× what faucets create — stock drains below
              replacement.
            </div>
          ) : ratio < 0.999 ? (
            <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="status">
              Inflationary: sinks destroy only {fmtPrecise(ratio)} of creation — stock grows without bound.
            </div>
          ) : (
            <div className="rounded-md border border-accent/40 bg-panel px-4 py-3 text-sm text-accent" role="status">
              Balanced: creation matches destruction (ratio {fmtPrecise(ratio)}).
            </div>
          )}

          {metrics.dead.length > 0 ? (
            <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
              {metrics.dead.length} dead resource{metrics.dead.length > 1 ? "s" : ""} — created but never
              consumed, so stock grows forever:{" "}
              <span className="font-mono">{metrics.dead.join(", ")}</span>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
            <Stat
              label="Inflation index"
              value={metrics.inflation_index === null ? "no data" : fmtPrecise(metrics.inflation_index)}
              tone={
                metrics.inflation_index === null
                  ? undefined
                  : metrics.inflation_index > 0.001
                    ? "warn"
                    : metrics.inflation_index < -0.001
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
              value={fmt(metrics.net_total)}
              tone={metrics.net_total > 0 ? "warn" : metrics.net_total < 0 ? "bad" : "ok"}
            />
            <Stat label="Window" value={metrics.duration === null ? "—" : `${fmt(metrics.duration)} s`} />
            <Stat label="Created" value={fmt(metrics.faucet_total)} tone="ok" />
            <Stat label="Destroyed" value={fmt(metrics.sink_total)} tone="warn" />
            <Stat label="Events" value={String(data.events)} />
            <Stat label="Resources" value={String(data.resources.length)} />
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <Panel className="lg:col-span-1">
              <PanelTitle>Top flow edges</PanelTitle>
              {data.top_edges.length === 0 ? (
                <p className="mt-2 text-sm text-muted">No flow edges yet — ingest events to draw throughput.</p>
              ) : (
                <ol className="mt-3 space-y-1.5">
                  {data.top_edges.map((edge, i) => (
                    <li
                      key={edge.id}
                      className="flex items-center justify-between gap-2 rounded-md border border-edge bg-panel-2 px-3 py-1.5"
                      title={`${edge.source} → ${edge.target}, ${edge.events} events`}
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="w-4 shrink-0 text-right font-mono text-xs text-muted">{i + 1}</span>
                        <Chip tone={edge.kind === "consume" ? "warn" : "ok"}>{edge.kind}</Chip>
                        <span className="min-w-0 truncate font-mono text-xs text-muted">
                          {edge.source.replace("resource:", "").replace("faucet:", "")} →{" "}
                          {edge.target.replace("resource:", "").replace("sink:", "")}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono text-sm text-accent">{fmt(edge.throughput)}</span>
                    </li>
                  ))}
                </ol>
              )}
            </Panel>

            <Panel className="lg:col-span-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <PanelTitle>Per resource</PanelTitle>
                <span className="text-xs text-muted">Click a row to inspect faucets, sinks & recipes</span>
              </div>
              <div className="mt-3">
                <ResourceTable
                  resources={data.resources}
                  selectedKey={selectedKey}
                  onInspect={onInspect}
                />
              </div>
            </Panel>
          </div>
        </>
      ) : null}

      {!loading && !error && data && data.events === 0 ? (
        <EmptyState
          icon={<IconChart className="h-8 w-8" />}
          title="No events recorded"
          body={`${data.shard.name} has a model but nothing has flowed through it. Ingest events (CSV or JSON) to compute balance metrics.`}
        />
      ) : null}

      {!loading && !error && !data && shards.length === 0 ? (
        <EmptyState
          icon={<IconFlow className="h-8 w-8" />}
          title="No shards"
          body="No worlds exist yet. Seed the demo world or create a shard via the API, then metrics land here."
        />
      ) : null}
    </div>
  );
}