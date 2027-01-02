/** SVG renderer for the placed flow graph: nodes, edges, throughput labels.
 *
 * Hover and click are wired through props so the view owns inspection state.
 * Highlighting dims everything except the focused node/edge and its
 * immediate neighbours; zero-throughput edges render dashed and muted.
 * All colour comes from Tailwind theme tokens (never raw hex).
 */

import type { GraphLayout, PlacedEdge, PlacedNode } from "./layout";
import { NODE_H, NODE_W } from "./layout";

const EDGE_STROKE: Record<PlacedEdge["kind"], string> = {
  gather: "stroke-accent",
  craft: "stroke-accent-dim",
  consume: "stroke-warn",
};
const MARKER_CLASS: Record<PlacedEdge["kind"], string> = {
  gather: "fill-accent",
  craft: "fill-accent-dim",
  consume: "fill-warn",
};

function truncate(text: string, max: number): string {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text;
}

function nodeSublabel(node: PlacedNode, layout: GraphLayout): string {
  switch (node.kind) {
    case "faucet": {
      const edge = layout.edges.find((e) => e.source === node.id);
      return edge ? `→ ${edge.target.replace("resource:", "")}` : node.key;
    }
    case "sink": {
      const edge = layout.edges.find((e) => e.target === node.id);
      return edge ? `− ${edge.source.replace("resource:", "")}` : node.key;
    }
    case "resource":
      return `${node.unit ?? "unit"} · ${node.category ?? "other"}`;
    case "recipe": {
      const ins = layout.edges.filter((e) => e.target === node.id && e.kind === "craft").length;
      const outs = layout.edges.filter((e) => e.source === node.id && e.kind === "craft").length;
      return `${ins} in → ${outs} out`;
    }
  }
}

export function FlowGraph({
  layout,
  hoveredId,
  selectedId,
  highlightNodes,
  highlightEdges,
  onHover,
  onSelect,
}: {
  layout: GraphLayout;
  hoveredId: string | null;
  selectedId: string | null;
  highlightNodes: Set<string>;
  highlightEdges: Set<string>;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  const focusing = hoveredId !== null || selectedId !== null;
  const dim = (active: boolean) => (focusing && !active ? 0.3 : 1);

  return (
    <svg
      viewBox={`0 0 ${layout.width} ${layout.height}`}
      width={layout.width}
      height={layout.height}
      role="group"
      aria-label="Resource flow graph — nodes and edges are focusable; press Enter to pin"
      className="block"
      onPointerLeave={() => onHover(null)}
    >
      <defs>
        {(["gather", "craft", "consume"] as const).map((kind) => (
          <marker
            key={kind}
            id={`arrow-${kind}`}
            viewBox="0 0 8 8"
            refX="7"
            refY="4"
            markerWidth="7"
            markerHeight="7"
            markerUnits="userSpaceOnUse"
            orient="auto"
          >
            <path d="M0 0 L8 4 L0 8 z" className={MARKER_CLASS[kind]} />
          </marker>
        ))}
      </defs>

      {layout.edges.map((edge) => {
        const active = highlightEdges.has(edge.id);
        const zero = edge.throughput <= 0;
        return (
          <g
            key={edge.id}
            className="cursor-pointer"
            opacity={dim(active)}
            tabIndex={0}
            role="button"
            aria-label={`Edge ${edge.source.replace("resource:", "")} to ${edge.target.replace("resource:", "")}, throughput ${edge.throughput}`}
            onPointerEnter={() => onHover(edge.id)}
            onPointerLeave={() => onHover(null)}
            onFocus={() => onHover(edge.id)}
            onBlur={() => onHover(null)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(edge.id);
              }
            }}
            onClick={() => onSelect(edge.id)}
          >
            {/* Wide invisible hit path so thin edges stay hoverable. */}
            <path d={edge.path} fill="none" stroke="transparent" strokeWidth={14} />
            <path
              d={edge.path}
              fill="none"
              strokeWidth={active ? edge.strokeWidth + 1.5 : edge.strokeWidth}
              strokeDasharray={zero ? "4 5" : undefined}
              className={zero ? "stroke-muted/60" : EDGE_STROKE[edge.kind]}
              markerEnd={zero ? undefined : `url(#arrow-${edge.kind})`}
            />
            <text
              x={edge.labelX}
              y={edge.labelY}
              textAnchor="middle"
              className="font-mono text-[11px] fill-ink stroke-canvas"
              strokeWidth={3}
              paintOrder="stroke"
            >
              {edge.throughput > 0 ? edge.throughput : "0"}
            </text>
          </g>
        );
      })}

      {layout.nodes.map((node) => {
        const active = highlightNodes.has(node.id);
        const isSelected = node.id === selectedId;
        return (
          <g
            key={node.id}
            className="cursor-pointer"
            opacity={dim(active)}
            tabIndex={0}
            role="button"
            aria-label={`${node.kind} ${node.name}, ${nodeSublabel(node, layout)}`}
            onPointerEnter={() => onHover(node.id)}
            onPointerLeave={() => onHover(null)}
            onFocus={() => onHover(node.id)}
            onBlur={() => onHover(null)}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                onSelect(node.id);
              }
            }}
            onClick={() => onSelect(node.id)}
          >
            <rect
              x={node.x}
              y={node.y}
              width={NODE_W}
              height={NODE_H}
              rx={8}
              className={
                active
                  ? "fill-panel-2 stroke-accent"
                  : "fill-panel-2 stroke-edge"
              }
              strokeWidth={isSelected || active ? 1.6 : 1}
            />
            <text
              x={node.x + 12}
              y={node.y + 21}
              className="font-display text-[13px] font-medium fill-ink"
            >
              {truncate(node.name, 20)}
            </text>
            <text
              x={node.x + 12}
              y={node.y + 38}
              className="font-mono text-[11px] fill-muted"
            >
              {truncate(nodeSublabel(node, layout), 22)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}