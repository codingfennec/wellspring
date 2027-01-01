/** Typed fetch helpers for the Wellspring API. */

export type Health = {
  status: string;
  version: string;
  db_ok: boolean;
};

export async function getHealth(): Promise<Health> {
  const res = await fetch("/api/health");
  if (!res.ok) throw new Error(`Health probe failed: HTTP ${res.status}`);
  return (await res.json()) as Health;
}

export async function getConfig(): Promise<{ version: string; api: string }> {
  const res = await fetch("/api/config");
  if (!res.ok) throw new Error(`Config fetch failed: HTTP ${res.status}`);
  return (await res.json()) as { version: string; api: string };
}

// --- session auth ------------------------------------------------------------

export type AuthUser = { username: string; role: "editor" | "viewer" };

export async function getMe(): Promise<AuthUser | null> {
  const res = await fetch("/api/auth/me");
  if (!res.ok) throw new Error(`Session probe failed: HTTP ${res.status}`);
  const body = (await res.json()) as { user: AuthUser | null };
  return body.user;
}

export async function login(username: string, password: string): Promise<AuthUser> {
  const res = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return ((await res.json()) as { user: AuthUser }).user;
}

export async function logout(): Promise<void> {
  await fetch("/api/auth/logout", { method: "POST" }).catch(() => undefined);
}

// --- event ingest -----------------------------------------------------------

export type RowError = { line: number; field: string; message: string };

export type IngestSummary = {
  batch_id: number;
  source: string;
  shard: string;
  filename: string;
  received: number;
  inserted: number;
  errors: RowError[];
};

export type EventRow = {
  id: number;
  shard: string;
  timestamp: string;
  actor: string;
  resource: string;
  resource_name: string;
  unit: string;
  delta: number;
  reason: string;
  kind: string;
  tick: number | null;
  source: string;
  created_at: string;
};

async function ingestResponse(res: Response): Promise<IngestSummary> {
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return (await res.json()) as IngestSummary;
}

export async function ingestJson(shard: string, events: unknown): Promise<IngestSummary> {
  const payload = shard.trim() ? { shard: shard.trim(), events } : { events };
  const res = await fetch("/api/events", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  return ingestResponse(res);
}

export async function ingestCsv(shard: string, file: File): Promise<IngestSummary> {
  const form = new FormData();
  form.append("file", file, file.name);
  if (shard.trim()) form.append("shard", shard.trim());
  const res = await fetch("/api/events/csv", { method: "POST", body: form });
  return ingestResponse(res);
}

export async function listEvents(shard?: string): Promise<{ events: EventRow[]; limit: number }> {
  const params = new URLSearchParams();
  if (shard?.trim()) params.set("shard", shard.trim());
  params.set("limit", "50");
  const res = await fetch(`/api/events?${params}`);
  if (!res.ok) throw new Error(`Event query failed: HTTP ${res.status}`);
  return (await res.json()) as { events: EventRow[]; limit: number };
}

// --- recipe graph expansion -------------------------------------------------

export type RecipeSpec = {
  name: string;
  inputs: Record<string, number>;
  outputs: Record<string, number>;
};

export type ExpansionEdge = {
  source: string;
  target: string;
  recipe: string;
  throughput: number;
};

export type ExpansionResult = {
  effective_demand: Record<string, number>;
  edges: ExpansionEdge[];
  cycles: string[][];
  truncated: { resource: string; depth: number }[];
  max_depth: number;
};

export async function expandRecipes(
  recipes: RecipeSpec[],
  demand: Record<string, number>,
  maxDepth: number,
): Promise<ExpansionResult> {
  const res = await fetch("/api/recipes/expand", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ recipes, demand, max_depth: maxDepth }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return (await res.json()) as ExpansionResult;
}

// --- balance metrics ---------------------------------------------------------

export type ResourceStatus = "dead" | "growing" | "shrinking" | "stable" | "idle";

export type FlowSpec = { resource: string; rate: number; start: number; end: number };

export type ResourceMetric = {
  resource: string;
  inflow: number;
  outflow: number;
  net: number;
  velocity: number | null;
  status: ResourceStatus;
};

export type BalanceMetrics = {
  faucet_total: number;
  sink_total: number;
  net_total: number;
  inflation_index: number | null;
  sink_to_faucet_ratio: number | null;
  duration: number | null;
  bucket_size: number;
  dead: string[];
  resources: ResourceMetric[];
};

export async function computeBalanceMetrics(
  flows: FlowSpec[],
  resources?: string[],
  bucketSize?: number,
): Promise<BalanceMetrics> {
  const payload: Record<string, unknown> = { flows };
  if (resources?.length) payload.resources = resources;
  if (bucketSize) payload.bucket_size = bucketSize;
  const res = await fetch("/api/metrics/balance", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return (await res.json()) as BalanceMetrics;
}

// --- simulations -------------------------------------------------------------

export type ShardSummary = {
  id: number;
  key: string;
  name: string;
  description: string;
  created_at: string;
  resources: number;
  faucets: number;
  sinks: number;
  events: number;
};

export type SimStatus = "running" | "done" | "failed";

export type Perturbations = {
  faucets?: Record<string, number>;
  sinks?: Record<string, number>;
  recipes?: Record<string, number>;
};

// --- counterfactual diff ------------------------------------------------------

export type MetricDelta = {
  baseline: number | null;
  counterfactual: number | null;
  delta: number | null;
};

export type ResourceDeltaRow = {
  resource: string;
  baseline: ResourceMetric | null;
  counterfactual: ResourceMetric | null;
  delta: { inflow: number; outflow: number; net: number; velocity: number } | null;
  status_changed: boolean;
};

export type CounterfactualDiff = {
  metrics: {
    faucet_total: MetricDelta;
    sink_total: MetricDelta;
    net_total: MetricDelta;
    inflation_index: MetricDelta;
    sink_to_faucet_ratio: MetricDelta;
  };
  resources: ResourceDeltaRow[];
  dead: { baseline: string[]; counterfactual: string[]; gained: string[]; lost: string[] };
  conservation: boolean;
};

export type SimResult = {
  faucet_total: number;
  sink_total: number;
  net_total: number;
  inflation_index: number | null;
  sink_to_faucet_ratio: number | null;
  duration: number | null;
  bucket_size: number;
  conservation: boolean;
  events_applied: number;
  events_skipped: number;
  dead: string[];
  resources: ResourceMetric[];
  diff?: CounterfactualDiff | null;
  baseline_id?: number | null;
};

export type Simulation = {
  id: number;
  shard: string;
  name: string;
  status: SimStatus;
  start: number;
  end: number;
  bucket_size: number;
  error: string | null;
  created_at: string;
  result: SimResult | null;
  baseline_id?: number | null;
  perturbations?: Perturbations | null;
};

async function simError(res: Response): Promise<Error> {
  const body = await res.json().catch(() => null);
  const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
  return new Error(detail);
}

export async function listShards(): Promise<ShardSummary[]> {
  const res = await fetch("/api/shards");
  if (!res.ok) throw await simError(res);
  return ((await res.json()) as { shards: ShardSummary[] }).shards;
}

export async function runSimulation(input: {
  shard: string;
  name?: string;
  start: number;
  end: number;
  bucketSize?: number;
  perturbations?: Perturbations;
  baseline?: number;
}): Promise<{ id: number; status: SimStatus }> {
  const payload: Record<string, unknown> = {
    shard: input.shard,
    start: input.start,
    end: input.end,
  };
  if (input.name?.trim()) payload.name = input.name.trim();
  if (input.bucketSize) payload.bucket_size = input.bucketSize;
  if (input.perturbations) payload.perturbations = input.perturbations;
  if (input.baseline) payload.baseline = input.baseline;
  const res = await fetch("/api/simulations", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await simError(res);
  return (await res.json()) as { id: number; status: SimStatus };
}

export async function getSimulation(id: number): Promise<Simulation> {
  const res = await fetch(`/api/simulations/${id}`);
  if (!res.ok) throw await simError(res);
  return (await res.json()) as Simulation;
}

export async function listSimulations(shard?: string): Promise<Simulation[]> {
  const params = new URLSearchParams();
  if (shard?.trim()) params.set("shard", shard.trim());
  params.set("limit", "20");
  const res = await fetch(`/api/simulations?${params}`);
  if (!res.ok) throw await simError(res);
  return ((await res.json()) as { simulations: Simulation[] }).simulations;
}

// --- shard dashboard -----------------------------------------------------------

export type DashboardEdge = {
  id: string;
  kind: "gather" | "craft" | "consume";
  source: string;
  target: string;
  throughput: number;
  events: number;
};

export type FaucetDetail = { key: string; name: string; rate: number };
export type SinkDetail = { key: string; name: string; rate: number };

export type ModelFaucet = { key: string; name: string; rate: number; resource: string };
export type ModelSink = { key: string; name: string; rate: number; resource: string };
export type ModelRecipe = {
  key: string;
  name: string;
  inputs: { resource: string; quantity: number }[];
  outputs: { resource: string; quantity: number }[];
};
export type RecipeRole = {
  recipe: string;
  name: string;
  role: "input" | "output";
  quantity: number;
};

export type ResourceDetail = {
  key: string;
  name: string;
  category: string;
  unit: string;
  faucets: FaucetDetail[];
  sinks: SinkDetail[];
  recipes: RecipeRole[];
  metrics: ResourceMetric | null;
};

export type ShardDashboard = {
  shard: { key: string; name: string; description: string };
  metrics: BalanceMetrics;
  top_edges: DashboardEdge[];
  resources: ResourceDetail[];
  faucets: ModelFaucet[];
  sinks: ModelSink[];
  recipes: ModelRecipe[];
  events: number;
};

export async function getShardDashboard(shardKey: string): Promise<ShardDashboard> {
  const res = await fetch(`/api/shards/${encodeURIComponent(shardKey)}/dashboard`);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return (await res.json()) as ShardDashboard;
}

// --- flow graph canvas -------------------------------------------------------

export type GraphNodeKind = "faucet" | "resource" | "recipe" | "sink";

export type GraphNode = {
  id: string;
  kind: GraphNodeKind;
  key: string;
  name: string;
  layer: number;
  unit?: string;
  category?: string;
};

export type GraphEdge = {
  id: string;
  kind: "gather" | "craft" | "consume";
  source: string;
  target: string;
  throughput: number;
  events: number;
};

export type ShardGraph = {
  shard: { key: string; name: string; description: string };
  layers: string[];
  nodes: GraphNode[];
  edges: GraphEdge[];
  totals: { events: number; faucet: number; sink: number; net: number };
};

export async function getShardGraph(shardKey: string): Promise<ShardGraph> {
  const res = await fetch(`/api/shards/${encodeURIComponent(shardKey)}/graph`);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = body && typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`;
    throw new Error(detail);
  }
  return (await res.json()) as ShardGraph;
}

// --- snapshot diffing + changelog ----------------------------------------------

export type SnapshotDiffEntry = {
  kind: "metric" | "resource_added" | "resource_removed" | "resource_field" | "status" | "dead_gained" | "dead_lost" | "conservation";
  scope: "world" | "resource";
  key: string;
  field: string | null;
  label: string;
  before: unknown;
  after: unknown;
  delta: number | null;
};

export type SnapshotDiffSummary = {
  entries: number;
  metrics_changed: number;
  resources_added: number;
  resources_removed: number;
  resources_changed: number;
  status_changed: number;
  dead_changed: number;
  conservation_changed: number;
};

export type SnapshotDiff = {
  identical: boolean;
  summary: SnapshotDiffSummary;
  entries: SnapshotDiffEntry[];
};

export type VersionMetrics = {
  faucet_total: number;
  sink_total: number;
  net_total: number;
  inflation_index: number | null;
  sink_to_faucet_ratio: number | null;
};

export type VersionSummary = {
  id: number;
  name: string;
  status: SimStatus;
  start: number;
  end: number;
  bucket_size: number;
  created_at: string;
  error: string | null;
  perturbations?: Perturbations | null;
  metrics?: VersionMetrics;
  dead_count?: number;
};

export type ChangelogVersion = VersionSummary & { changes: SnapshotDiff | null; note: string };

export type ShardChangelog = {
  shard: { id: number; key: string; name: string; description: string };
  versions: ChangelogVersion[];
};

export async function getSnapshotDiff(
  fromId: number,
  toId: number,
): Promise<{ from: VersionSummary; to: VersionSummary; diff: SnapshotDiff }> {
  const params = new URLSearchParams({ from: String(fromId), to: String(toId) });
  const res = await fetch(`/api/snapshots/diff?${params}`);
  if (!res.ok) throw await simError(res);
  return (await res.json()) as { from: VersionSummary; to: VersionSummary; diff: SnapshotDiff };
}

export async function getShardChangelog(shardKey: string): Promise<ShardChangelog> {
  const res = await fetch(`/api/shards/${encodeURIComponent(shardKey)}/changelog`);
  if (!res.ok) throw await simError(res);
  return (await res.json()) as ShardChangelog;
}

// --- cross-shard comparison ---------------------------------------------------

export type CompareMetricTriple = {
  left: number | null;
  right: number | null;
  delta: number | null;
};

export type CompareResourceSide = {
  inflow: number | null;
  outflow: number | null;
  net: number | null;
  velocity: number | null;
  status: ResourceStatus | null;
};

export type CompareResourceRow = {
  key: string;
  name: string;
  category: string;
  unit: string;
  left: CompareResourceSide | null;
  right: CompareResourceSide | null;
  delta: number | null;
  only_in: "left" | "right" | null;
};

export type ShardComparison = {
  left: { key: string; name: string };
  right: { key: string; name: string };
  metrics: {
    faucet_total: CompareMetricTriple;
    sink_total: CompareMetricTriple;
    net_total: CompareMetricTriple;
    inflation_index: CompareMetricTriple;
    sink_to_faucet_ratio: CompareMetricTriple;
  };
  resources: CompareResourceRow[];
  dead: { left: string[]; right: string[]; gained: string[]; lost: string[] };
  mismatch: { only_left: string[]; only_right: string[]; shared: number };
};

export async function compareShards(a: string, b: string): Promise<ShardComparison> {
  const params = new URLSearchParams({ a, b });
  const res = await fetch(`/api/shards/compare?${params}`);
  if (!res.ok) throw await simError(res);
  return (await res.json()) as ShardComparison;
}

// --- model export / import ------------------------------------------------------

export type ModelFormat = "json" | "yaml";

export type ModelImportSummary = {
  shard: { key: string; name: string };
  counts: { resources: number; faucets: number; sinks: number; recipes: number };
  source_format: string;
};

export function exportModelUrl(shardKey: string, format: ModelFormat): string {
  return `/api/shards/${encodeURIComponent(shardKey)}/export?format=${format}`;
}

export function modelFileName(shardKey: string, format: ModelFormat): string {
  return `${shardKey}_model.${format === "yaml" ? "yaml" : "json"}`;
}

export async function fetchModelExport(shardKey: string, format: ModelFormat): Promise<string> {
  const res = await fetch(exportModelUrl(shardKey, format));
  if (!res.ok) throw await simError(res);
  return res.text();
}

export async function importModel(
  text: string,
  format: ModelFormat,
  shardKey?: string,
): Promise<ModelImportSummary> {
  const payload: Record<string, unknown> = { format, text };
  if (shardKey?.trim()) payload.shard_key = shardKey.trim();
  const res = await fetch("/api/models/import", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw await simError(res);
  return (await res.json()) as ModelImportSummary;
}