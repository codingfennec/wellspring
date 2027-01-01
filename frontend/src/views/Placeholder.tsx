import { EmptyState } from "../components/ui";
import { IconChart, IconDrop, IconFlow, IconShard } from "../components/icons";
import type { ComponentType } from "react";

type Spec = {
  title: string;
  body: string;
  icon: ComponentType<{ className?: string }>;
  points: string[];
};

const SPECS: Record<string, Spec> = {
  shards: {
    title: "Shards are empty",
    body: "A shard is one persistent world: its resources, recipes, and event ledger. Create the first shard in the next milestone.",
    icon: IconShard,
    points: ["World metadata & seed epoch", "Per-shard isolation", "Migration-safe schema"],
  },
  resources: {
    title: "No resources defined",
    body: "Resources track stock over time with faucets (creation) and sinks (destruction). Define them once the shard store exists.",
    icon: IconDrop,
    points: ["Stock buckets", "Faucet / sink registry", "Zero-volume guard"],
  },
  flows: {
    title: "No flow graph yet",
    body: "Faucets, sinks, and crafting recipes form the flow graph the engine simulates and the UI visualizes.",
    icon: IconFlow,
    points: ["Recipe expansion", "Cycle detection", "Top-N edges"],
  },
  metrics: {
    title: "No metrics computed",
    body: "Metrics derive from ingested events: inflation index, sink/faucet ratio, velocity, and dead-resource detection.",
    icon: IconChart,
    points: ["Inflation index", "Per-resource velocity", "Dead-resource detection"],
  },
};

export function Placeholder({ view }: { view: string }) {
  const spec = SPECS[view];
  if (!spec) return null;
  return (
    <div className="space-y-4">
      <EmptyState title={spec.title} body={spec.body} icon={<spec.icon className="h-8 w-8" />} />
      <div className="grid gap-2 sm:grid-cols-3">
        {spec.points.map((p) => (
          <div key={p} className="rounded-md border border-edge bg-panel-2 px-3 py-2 text-xs text-muted">
            {p}
          </div>
        ))}
      </div>
    </div>
  );
}