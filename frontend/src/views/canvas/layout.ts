/** Column layout for the flow canvas: gather → stock → craft → consume.
 *
 * Nodes are placed in four columns (one per graph layer), vertically centred.
 * Edges get a cubic path per kind:
 * - forward edges (gather, craft-in) cross the gap between columns;
 * - craft-out edges (recipe → resource, backwards) route through a bottom
 *   lane so they never tangle with the forward craft edges;
 * - consume edges (resource → sink, skipping the craft column) arc over a
 *   top lane.
 * Lane edges are staggered so parallel curves stay distinguishable, and each
 * edge carries its throughput label position (bezier midpoint, staggered).
 */

import type { GraphEdge, GraphNode, ShardGraph } from "../../api";

export const NODE_W = 168;
export const NODE_H = 52;
const COL_W = 224;
const ROW_H = 78;
const PAD_X = 28;
const TOP_LANE = 46;
const BOTTOM_LANE = 52;

export type PlacedNode = GraphNode & { x: number; y: number };

export type PlacedEdge = GraphEdge & {
  path: string;
  labelX: number;
  labelY: number;
  strokeWidth: number;
  lane: "direct" | "top" | "bottom";
};

export type GraphLayout = {
  nodes: PlacedNode[];
  edges: PlacedEdge[];
  width: number;
  height: number;
};

type Pt = { x: number; y: number };

function bezierMid(a: Pt, b: Pt, c: Pt, d: Pt): Pt {
  return { x: (a.x + 3 * b.x + 3 * c.x + d.x) / 8, y: (a.y + 3 * b.y + 3 * c.y + d.y) / 8 };
}

function f(n: number): string {
  return Number(n.toFixed(1)).toString();
}

export function layoutGraph(graph: ShardGraph): GraphLayout {
  const columns: GraphNode[][] = [[], [], [], []];
  for (const node of graph.nodes) columns[node.layer]?.push(node);

  const maxCount = Math.max(1, ...columns.map((c) => c.length));
  const contentH = maxCount * ROW_H;
  const nodes: PlacedNode[] = [];
  const pos = new Map<string, PlacedNode>();
  columns.forEach((column, layer) => {
    const startY = TOP_LANE + (contentH - column.length * ROW_H) / 2;
    column.forEach((node, i) => {
      const placed: PlacedNode = {
        ...node,
        x: PAD_X + layer * COL_W,
        y: startY + i * ROW_H + (ROW_H - NODE_H) / 2,
      };
      nodes.push(placed);
      pos.set(node.id, placed);
    });
  });

  const width = PAD_X * 2 + 3 * COL_W + NODE_W;
  const height = TOP_LANE + contentH + BOTTOM_LANE;
  const maxT = Math.max(0, ...graph.edges.map((e) => e.throughput));

  const laneCounters: Record<"top" | "bottom", number> = { top: 0, bottom: 0 };
  const edges = graph.edges.map((edge) => {
    const s = pos.get(edge.source);
    const t = pos.get(edge.target);
    if (!s || !t) throw new Error(`edge ${edge.id} references a missing node`);

    let path: string;
    let mid: Pt;
    let lane: PlacedEdge["lane"];
    let stagger = 0;
    if (edge.kind === "consume") {
      lane = "top";
      stagger = laneCounters.top++;
      const laneY = TOP_LANE * 0.55 - stagger * 5;
      const a = { x: s.x + NODE_W / 2, y: s.y };
      const b = { x: a.x, y: laneY };
      const c = { x: t.x + NODE_W / 2, y: laneY };
      const d = { x: t.x + NODE_W / 2, y: t.y };
      path = `M ${f(a.x)} ${f(a.y)} C ${f(b.x)} ${f(b.y)}, ${f(c.x)} ${f(c.y)}, ${f(d.x)} ${f(d.y)}`;
      mid = bezierMid(a, b, c, d);
    } else if (edge.kind === "gather" || s.layer < t.layer) {
      lane = "direct";
      const a = { x: s.x + NODE_W, y: s.y + NODE_H / 2 };
      const d = { x: t.x, y: t.y + NODE_H / 2 };
      const b = { x: a.x + 48, y: a.y };
      const c = { x: d.x - 48, y: d.y };
      path = `M ${f(a.x)} ${f(a.y)} C ${f(b.x)} ${f(b.y)}, ${f(c.x)} ${f(c.y)}, ${f(d.x)} ${f(d.y)}`;
      mid = bezierMid(a, b, c, d);
    } else {
      // Backwards craft edge (recipe → resource): dip through the bottom lane.
      lane = "bottom";
      stagger = laneCounters.bottom++;
      const laneY = TOP_LANE + contentH + BOTTOM_LANE * 0.45 + stagger * 8;
      const a = { x: s.x, y: s.y + NODE_H / 2 };
      const d = { x: t.x + NODE_W, y: t.y + NODE_H / 2 };
      const b = { x: a.x - 56, y: laneY };
      const c = { x: d.x + 56, y: laneY };
      path = `M ${f(a.x)} ${f(a.y)} C ${f(b.x)} ${f(b.y)}, ${f(c.x)} ${f(c.y)}, ${f(d.x)} ${f(d.y)}`;
      mid = bezierMid(a, b, c, d);
    }

    const strokeWidth =
      edge.throughput > 0 && maxT > 0 ? 1.5 + 3.5 * Math.sqrt(edge.throughput / maxT) : 1.2;
    return { ...edge, path, labelX: mid.x, labelY: mid.y, strokeWidth, lane };
  });

  // Stagger lane labels so parallel throughput chips never overlap.
  for (const lane of ["top", "bottom"] as const) {
    const inLane = edges.filter((e) => e.lane === lane);
    inLane.forEach((e, i) => {
      e.labelY += (i - (inLane.length - 1) / 2) * 13;
    });
  }

  return { nodes, edges, width, height };
}