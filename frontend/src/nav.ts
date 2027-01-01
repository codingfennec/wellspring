import type { ComponentType } from "react";
import { IconChart, IconDrop, IconFlow, IconGauge, IconImport, IconLog, IconPanel, IconShard, IconSim } from "./components/icons";

export type ViewId = "overview" | "shards" | "resources" | "flows" | "canvas" | "metrics" | "ingest" | "simulations" | "changelog";

export type NavItem = {
  id: ViewId;
  label: string;
  hint: string;
  icon: ComponentType<{ className?: string }>;
};

export const NAV: NavItem[] = [
  { id: "overview", label: "Overview", hint: "System readiness", icon: IconGauge },
  { id: "shards", label: "Shards", hint: "Persistent worlds", icon: IconShard },
  { id: "resources", label: "Resources", hint: "Stock & faucets", icon: IconDrop },
  { id: "flows", label: "Flows", hint: "Faucets, sinks, recipes", icon: IconFlow },
  { id: "canvas", label: "Canvas", hint: "Flow graph", icon: IconPanel },
  { id: "metrics", label: "Metrics", hint: "Inflation & velocity", icon: IconChart },
  { id: "simulations", label: "Simulations", hint: "Runs & snapshots", icon: IconSim },
  { id: "changelog", label: "Change log", hint: "Snapshot versions", icon: IconLog },
  { id: "ingest", label: "Ingest", hint: "CSV & JSON events", icon: IconImport },
];