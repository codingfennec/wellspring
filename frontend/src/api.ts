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