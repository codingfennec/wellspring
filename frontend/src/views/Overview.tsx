import { useHealth } from "../hooks/useHealth";
import { Button, Chip, EmptyState, Panel, PanelTitle, Stat } from "../components/ui";
import { IconDrop } from "../components/icons";

export function Overview() {
  const { state, refresh } = useHealth();

  return (
    <div className="space-y-4">
      <Panel>
        <div className="mb-3 flex items-center justify-between gap-2">
          <PanelTitle>System readiness</PanelTitle>
          <Button onClick={refresh} title="Re-run the health probe">
            Re-probe
          </Button>
        </div>
        {state.phase === "loading" && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Stat label="API" value="probing…" />
            <Stat label="Database" value="probing…" />
            <Stat label="Version" value="—" />
          </div>
        )}
        {state.phase === "ok" && (
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            <Stat label="API" value={state.health.status} tone="ok" />
            <Stat
              label="Database"
              value={state.health.db_ok ? "online" : "offline"}
              tone={state.health.db_ok ? "ok" : "bad"}
            />
            <Stat label="Version" value={state.health.version} />
          </div>
        )}
        {state.phase === "error" && (
          <div className="space-y-3">
            <p className="text-sm text-bad">{state.message}</p>
            <Button onClick={refresh} variant="primary" title="Retry the health probe">
              Retry
            </Button>
          </div>
        )}
      </Panel>

      <EmptyState
        icon={<IconDrop className="h-8 w-8" />}
        title="No shards yet"
        body="The flow engine lands in the next milestone: shard creation, resource faucets and sinks, event ingest, and simulation. This vertical slice proves the API + SPA wire-up."
      />

      <div className="flex flex-wrap gap-2 text-xs">
        <Chip tone="ok">FastAPI</Chip>
        <Chip>SQLite WAL</Chip>
        <Chip>React + Vite</Chip>
        <Chip>Tailwind v4</Chip>
      </div>
    </div>
  );
}