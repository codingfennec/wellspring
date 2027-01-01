import { Chip } from "./ui";
import { IconClose, IconMenu, IconPanel } from "./icons";
import type { State } from "../hooks/useHealth";

function HealthChip({ state }: { state: State }) {
  if (state.phase === "loading") return <Chip>probing…</Chip>;
  if (state.phase === "error") return <Chip tone="bad">api down</Chip>;
  if (!state.health.db_ok) return <Chip tone="warn">db offline</Chip>;
  return <Chip tone="ok">healthy</Chip>;
}

export function TopBar({
  state,
  menuOpen,
  onToggleMenu,
  inspectorOpen,
  onToggleInspector,
  version,
}: {
  state: State;
  menuOpen: boolean;
  onToggleMenu: () => void;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
  version: string;
}) {
  return (
    <header className="flex h-14 shrink-0 items-center gap-3 border-b border-edge bg-panel px-4">
      <button
        type="button"
        onClick={onToggleMenu}
        className="relative z-50 flex h-9 w-9 items-center justify-center rounded-md border border-edge text-muted hover:text-ink lg:hidden"
        aria-label={menuOpen ? "Close navigation" : "Open navigation"}
        title="Navigation"
      >
        {menuOpen ? <IconClose className="h-5 w-5" /> : <IconMenu className="h-5 w-5" />}
      </button>
      <div className="flex min-w-0 items-center gap-2">
        <span className="h-2.5 w-2.5 rounded-full bg-accent" aria-hidden />
        <h1 className="truncate text-base font-semibold tracking-tight">Wellspring</h1>
        <span className="hidden font-mono text-xs text-muted sm:inline">v{version}</span>
      </div>
      <div className="ml-auto flex items-center gap-2">
        <HealthChip state={state} />
        <button
          type="button"
          onClick={onToggleInspector}
          className={`flex h-9 w-9 items-center justify-center rounded-md border transition-colors ${
            inspectorOpen
              ? "border-accent/60 text-accent"
              : "border-edge text-muted hover:text-ink"
          }`}
          aria-label="Toggle inspector"
          aria-pressed={inspectorOpen}
          title="Inspector drawer"
        >
          <IconPanel className="h-5 w-5" />
        </button>
      </div>
    </header>
  );
}