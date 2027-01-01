/** Canvas view: the shard's live flow graph — gather → craft → consume.
 *
 * Renders the model as an SVG network with per-edge throughput labels.
 * Hovering focuses a node or edge (and its neighbours); clicking pins the
 * selection into the inspect strip. Shards with no events get the explicit
 * empty state; the graph itself scrolls horizontally inside its panel on
 * narrow screens so the page never overflows.
 */

import { useEffect, useMemo, useState } from "react";
import {
  getShardGraph,
  listShards,
  type GraphEdge,
  type ShardGraph,
} from "../api";
import { Button, Chip, EmptyState, Panel, PanelTitle, Stat } from "../components/ui";
import { IconFlow } from "../components/icons";
import { layoutGraph } from "./canvas/layout";
import { FlowGraph } from "./canvas/FlowGraph";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

const KIND_LABEL: Record<GraphEdge["kind"], string> = {
  gather: "gather",
  craft: "craft",
  consume: "consume",
};

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

export function Canvas() {
  const [shards, setShards] = useState<string[]>([]);
  const [shardKey, setShardKey] = useState<string>("");
  const [graph, setGraph] = useState<ShardGraph | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [hoveredId, setHoveredId] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  useEffect(() => {
    let live = true;
    listShards()
      .then((rows) => {
        if (!live) return;
        setShards(rows.map((r) => r.key));
        // Default to the first shard that actually has events; fall back to
        // the first shard (its empty state renders explicitly).
        setShardKey((current) => current || rows.find((r) => r.events > 0)?.key || rows[0]?.key || "");
      })
      .catch((err) => {
        if (live) setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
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
    getShardGraph(shardKey)
      .then((g) => {
        if (!live) return;
        setGraph(g);
        setHoveredId(null);
        setSelectedId(null);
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

  const layout = useMemo(() => (graph ? layoutGraph(graph) : null), [graph]);

  const activeId = hoveredId ?? selectedId;
  const highlight = useMemo(() => {
    const nodeIds = new Set<string>();
    const edgeIds = new Set<string>();
    if (!graph || !activeId) return { nodeIds, edgeIds };
    if (activeId.startsWith("edge:") || graph.edges.some((e) => e.id === activeId)) {
      const edge = graph.edges.find((e) => e.id === activeId);
      if (edge) {
        edgeIds.add(edge.id);
        nodeIds.add(edge.source);
        nodeIds.add(edge.target);
      }
    } else {
      nodeIds.add(activeId);
      for (const edge of graph.edges) {
        if (edge.source === activeId || edge.target === activeId) {
          edgeIds.add(edge.id);
          nodeIds.add(edge.source);
          nodeIds.add(edge.target);
        }
      }
    }
    return { nodeIds, edgeIds };
  }, [graph, activeId]);

  const inspected = useMemo(() => {
    if (!graph || !activeId) return null;
    const edge = graph.edges.find((e) => e.id === activeId);
    if (edge) return { kind: "edge" as const, edge };
    const node = graph.nodes.find((n) => n.id === activeId);
    if (!node) return null;
    const edges = graph.edges
      .filter((e) => e.source === node.id || e.target === node.id)
      .sort((a, b) => b.throughput - a.throughput);
    return { kind: "node" as const, node, edges };
  }, [graph, activeId]);

  function toggleSelect(id: string) {
    setSelectedId((current) => (current === id ? null : id));
  }

  const empty = graph !== null && graph.totals.events === 0;

  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <PanelTitle>Flow canvas</PanelTitle>
            <p className="mt-1 text-sm text-muted">
              Live gather → craft → consume network with per-edge throughput.
              Hover to inspect, click to pin.
            </p>
          </div>
          <label className="flex w-full flex-col gap-1 text-xs text-muted sm:w-64">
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
        </div>
      </Panel>

      {error ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-bad/40 bg-panel px-4 py-3" role="alert">
          <span className="text-sm text-bad">{error}</span>
          <Button onClick={() => setReloadNonce((n) => n + 1)} title="Reload the flow graph">Retry</Button>
        </div>
      ) : null}

      {loading ? (
        <Panel>
          <p className="text-sm text-muted">Probing… fetching flow graph for {shardKey || "…"}</p>
        </Panel>
      ) : null}

      {!loading && !error && graph ? (
        <>
          <div className="grid gap-2 grid-cols-2 lg:grid-cols-4">
            <Stat label="Events" value={String(graph.totals.events)} />
            <Stat label="Created (faucets)" value={fmt(graph.totals.faucet)} tone="ok" />
            <Stat label="Drained (sinks)" value={fmt(graph.totals.sink)} tone="warn" />
            <Stat label="Net stock" value={fmt(graph.totals.net)} />
          </div>

          {empty ? (
            <EmptyState
              icon={<IconFlow className="h-8 w-8" />}
              title="No events recorded"
              body={`${graph.shard.name} has a model (${graph.nodes.length} nodes) but nothing has flowed through it yet. Ingest events to draw per-edge throughput.`}
            />
          ) : layout ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Chip tone="ok">gather</Chip>
                <Chip tone="ok">craft</Chip>
                <Chip tone="warn">consume</Chip>
                <span className="text-xs text-muted">edge width ∝ throughput · dashed = no events yet</span>
              </div>

              <Panel className="p-3">
                <div className="overflow-x-auto">
                  <div style={{ minWidth: layout.width }}>
                    <FlowGraph
                      layout={layout}
                      hoveredId={hoveredId}
                      selectedId={selectedId}
                      highlightNodes={highlight.nodeIds}
                      highlightEdges={highlight.edgeIds}
                      onHover={setHoveredId}
                      onSelect={toggleSelect}
                    />
                  </div>
                </div>
              </Panel>

              <Panel>
                <PanelTitle>Inspect</PanelTitle>
                {inspected ? (
                  inspected.kind === "edge" ? (
                    <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                      <Chip>{KIND_LABEL[inspected.edge.kind]}</Chip>
                      <span className="font-mono text-accent">{fmt(inspected.edge.throughput)} / window</span>
                      <span className="text-muted">{inspected.edge.events} events</span>
                      <span className="font-mono text-xs text-muted">
                        {inspected.edge.source.replace("resource:", "")} → {inspected.edge.target.replace("resource:", "")}
                      </span>
                    </div>
                  ) : (
                    <div className="mt-2 space-y-2">
                      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                        <Chip tone="ok">{inspected.node.kind}</Chip>
                        <span className="font-medium">{inspected.node.name}</span>
                        <span className="font-mono text-xs text-muted">{inspected.node.key}</span>
                      </div>
                      {inspected.edges.length === 0 ? (
                        <p className="text-sm text-muted">No edges touch this node.</p>
                      ) : (
                        <ul className="grid gap-1.5 sm:grid-cols-2">
                          {inspected.edges.slice(0, 6).map((edge) => (
                            <li
                              key={edge.id}
                              className="flex items-center justify-between gap-2 rounded-md border border-edge bg-panel-2 px-3 py-1.5 text-sm"
                            >
                              <span className="min-w-0 truncate font-mono text-xs text-muted">
                                {edge.source.replace("resource:", "")} → {edge.target.replace("resource:", "")}
                              </span>
                              <span className="font-mono text-accent">{fmt(edge.throughput)}</span>
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )
                ) : (
                  <p className="mt-2 text-sm text-muted">
                    Hover a node or edge to focus its flows; click to pin the selection here.
                  </p>
                )}
              </Panel>
            </>
          ) : null}
        </>
      ) : null}
    </div>
  );
}