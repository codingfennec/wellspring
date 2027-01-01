import { NAV, type ViewId } from "../nav";
import { Chip, Stat } from "./ui";
import { IconClose } from "./icons";
import type { State } from "../hooks/useHealth";

/** Right inspector drawer: context for the active view + live system stats. */
export function Inspector({
  open,
  onClose,
  view,
  state,
}: {
  open: boolean;
  onClose: () => void;
  view: ViewId;
  state: State;
}) {
  if (!open) return null;
  const item = NAV.find((n) => n.id === view);

  return (
    <>
      <div className="fixed inset-0 z-40 bg-canvas/70" onClick={onClose} aria-hidden />
      <aside
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-sm flex-col border-l border-edge bg-panel"
        aria-label="Inspector"
      >
        <div className="flex h-14 shrink-0 items-center justify-between border-b border-edge px-4">
          <h2 className="text-sm font-semibold">Inspector</h2>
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
                  <Stat label="Database" value={state.health.db_ok ? "online" : "offline"} tone={state.health.db_ok ? "ok" : "bad"} />
                  <Stat label="Version" value={state.health.version} />
                  <Stat label="Port" value={typeof window !== "undefined" ? String(window.location.port || "80") : "—"} />
                </>
              ) : state.phase === "loading" ? (
                <Stat label="API" value="probing…" />
              ) : (
                <Stat label="API" value="unreachable" tone="bad" />
              )}
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Chip>art: ink-slate</Chip>
            <Chip tone="ok">accent: teal</Chip>
            <Chip tone="warn">warn: amber</Chip>
          </div>
        </div>
      </aside>
    </>
  );
}