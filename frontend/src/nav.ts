import type { ComponentType } from "react";
import { IconChart, IconDrop, IconFlow, IconGauge, IconImport, IconShard } from "./components/icons";

export type ViewId = "overview" | "shards" | "resources" | "flows" | "metrics" | "ingest";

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
  { id: "metrics", label: "Metrics", hint: "Inflation & velocity", icon: IconChart },
  { id: "ingest", label: "Ingest", hint: "CSV & JSON events", icon: IconImport },
];