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