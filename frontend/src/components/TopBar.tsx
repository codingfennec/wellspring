import { Chip } from "./ui";
import { IconClose, IconLogout, IconMenu, IconPanel } from "./icons";
import type { State } from "../hooks/useHealth";
import type { AuthUser } from "../api";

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
  user,
  onLogout,
}: {
  state: State;
  menuOpen: boolean;
  onToggleMenu: () => void;
  inspectorOpen: boolean;
  onToggleInspector: () => void;
  version: string;
  user: AuthUser;
  onLogout: () => void;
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
        <span
          className="flex items-center gap-2 rounded-full border border-edge px-2.5 py-1 sm:px-3"
          title={`Signed in as ${user.username}`}
        >
          <span className="hidden max-w-28 truncate font-mono text-xs text-ink sm:inline">{user.username}</span>
          <Chip tone={user.role === "editor" ? "ok" : "muted"}>{user.role}</Chip>
        </span>
        <button
          type="button"
          onClick={onLogout}
          className="flex h-9 w-9 items-center justify-center rounded-md border border-edge text-muted hover:border-bad/60 hover:text-bad"
          aria-label="Sign out"
          title={`Sign out ${user.username}`}
        >
          <IconLogout className="h-5 w-5" />
        </button>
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