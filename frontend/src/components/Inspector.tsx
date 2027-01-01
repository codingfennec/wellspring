import { NAV, type ViewId } from "../nav";
import { Chip, Stat } from "./ui";
import { IconClose } from "./icons";
import type { ResourceDetail } from "../api";
import type { State } from "../hooks/useHealth";

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

/** Right inspector drawer: selected resource detail (faucets, sinks, recipes)
 * plus view context and live system stats. Collapses to a bottom sheet on mobile. */
export function Inspector({
  open,
  onClose,
  view,
  state,
  resource,
}: {
  open: boolean;
  onClose: () => void;
  view: ViewId;
  state: State;
  resource: ResourceDetail | null;
}) {
  if (!open) return null;
  const item = NAV.find((n) => n.id === view);

  return (
    <>
      <div className="fixed inset-0 z-40 bg-canvas/70" onClick={onClose} aria-hidden />
      <aside
        className="fixed z-50 flex flex-col border-edge bg-panel md:inset-y-0 md:right-0 md:w-[360px] md:border-l max-md:inset-x-0 max-md:bottom-0 max-md:max-h-[78vh] max-md:rounded-t-xl max-md:border-t"
        aria-label="Inspector"
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-edge px-4">
          <h2 className="text-sm font-semibold">
            Inspector{resource ? <span className="text-muted"> · {resource.key}</span> : null}
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="flex h-9 w-9 items-center justify-center rounded-md border border-edge text-muted hover:text-ink"
            aria-label="Close inspector"
            title="Close"
          >
            <IconClose className="h-5 w-5" />
          </button>
        </div>
        <div className="flex-1 space-y-4 overflow-y-auto p-4">
          {resource ? <ResourceSection resource={resource} /> : null}

          <div className="space-y-2">
            <div className="text-[11px] uppercase tracking-wide text-muted">Context</div>
            <div className="rounded-md border border-edge bg-panel-2 px-3 py-2 text-sm">
              <span className="font-medium">{item?.label ?? view}</span>
              <span className="text-muted"> — {item?.hint ?? "—"}</span>
            </div>
          </div>

          <div className="space-y-2">
            <div className="text-[11px] uppercase tracking-wide text-muted">System</div>
            <div className="grid grid-cols-2 gap-2">
              {state.phase === "ok" ? (
                <>
                  <Stat label="API" value={state.health.status} tone="ok" />
                  <Stat
                    label="Database"
                    value={state.health.db_ok ? "online" : "offline"}
                    tone={state.health.db_ok ? "ok" : "bad"}
                  />
                  <Stat label="Version" value={state.health.version} />
                  <Stat
                    label="Port"
                    value={typeof window !== "undefined" ? String(window.location.port || "80") : "—"}
                  />
                </>
              ) : state.phase === "loading" ? (
                <Stat label="API" value="probing…" />
              ) : (
                <Stat label="API" value="unreachable" tone="bad" />
              )}
            </div>
          </div>
        </div>
      </aside>
    </>
  );
}

function ResourceSection({ resource }: { resource: ResourceDetail }) {
  const m = resource.metrics;
  return (
    <div className="space-y-4">
      <div className="space-y-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">Resource</div>
        <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
          <div className="flex items-center justify-between gap-2">
            <span className="min-w-0 truncate font-medium">{resource.name}</span>
            {m ? <Chip tone={m.status === "dead" ? "bad" : m.status === "idle" ? "muted" : "ok"}>{m.status}</Chip> : null}
          </div>
          <div className="mt-1 flex flex-wrap gap-x-3 font-mono text-xs text-muted">
            <span>{resource.key}</span>
            <span>{resource.category}</span>
            <span>unit: {resource.unit}</span>
          </div>
        </div>
      </div>

      {m ? (
        <div className="grid grid-cols-2 gap-2">
          <Stat label="Inflow" value={fmt(m.inflow)} tone="ok" />
          <Stat label="Outflow" value={fmt(m.outflow)} tone="warn" />
          <Stat label="Net" value={fmt(m.net)} />
          <Stat label="Velocity" value={m.velocity === null ? "—" : `${fmt(m.velocity)} /s`} />
        </div>
      ) : (
        <p className="text-sm text-muted">No metric row — this resource has not appeared in events yet.</p>
      )}

      <div className="space-y-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">
          Faucets ({resource.faucets.length})
        </div>
        {resource.faucets.length === 0 ? (
          <p className="text-sm text-muted">None — this resource is only produced by recipes or never created.</p>
        ) : (
          <ul className="space-y-1.5">
            {resource.faucets.map((f) => (
              <li key={f.key} className="flex items-center justify-between gap-2 rounded-md border border-edge bg-panel-2 px-3 py-1.5 text-sm">
                <span className="min-w-0 truncate">{f.name}</span>
                <span className="shrink-0 font-mono text-xs text-accent">+{fmt(f.rate)}/tick</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">Sinks ({resource.sinks.length})</div>
        {resource.sinks.length === 0 ? (
          <p className="text-sm text-muted">
            {resource.faucets.length > 0 || resource.recipes.some((r) => r.role === "output")
              ? "None — nothing consumes it; stock grows forever."
              : "None."}
          </p>
        ) : (
          <ul className="space-y-1.5">
            {resource.sinks.map((s) => (
              <li key={s.key} className="flex items-center justify-between gap-2 rounded-md border border-edge bg-panel-2 px-3 py-1.5 text-sm">
                <span className="min-w-0 truncate">{s.name}</span>
                <span className="shrink-0 font-mono text-xs text-warn">−{fmt(s.rate)}/tick</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="space-y-2">
        <div className="text-[11px] uppercase tracking-wide text-muted">
          Recipes ({resource.recipes.length})
        </div>
        {resource.recipes.length === 0 ? (
          <p className="text-sm text-muted">Not part of any recipe — flows only through faucets and sinks.</p>
        ) : (
          <ul className="space-y-1.5">
            {resource.recipes.map((r, i) => (
              <li
                key={`${r.recipe}-${r.role}-${i}`}
                className="flex items-center justify-between gap-2 rounded-md border border-edge bg-panel-2 px-3 py-1.5 text-sm"
              >
                <span className="min-w-0 truncate">
                  <span className="font-mono text-xs text-muted">{r.recipe}</span> · {r.name}
                </span>
                <Chip tone={r.role === "input" ? "warn" : "ok"}>
                  {r.role} ×{fmt(r.quantity)}
                </Chip>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}