import { useState } from "react";
import { Rail } from "./components/Rail";
import { TopBar } from "./components/TopBar";
import { Inspector } from "./components/Inspector";
import { Overview } from "./views/Overview";
import { Flows } from "./views/Flows";
import { Canvas } from "./views/Canvas";
import { Compare } from "./views/Compare";
import { Ingest } from "./views/Ingest";
import { Metrics } from "./views/Metrics";
import { Simulations } from "./views/Simulations";
import { Changelog } from "./views/Changelog";
import { Placeholder } from "./views/Placeholder";
import { useHealth } from "./hooks/useHealth";
import type { ResourceDetail } from "./api";
import type { ViewId } from "./nav";

const VERSION = "0.12.0";

export default function App() {
  const [view, setView] = useState<ViewId>("overview");
  const [menuOpen, setMenuOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const [inspected, setInspected] = useState<ResourceDetail | null>(null);
  const health = useHealth();

  function selectView(next: ViewId) {
    setView(next);
    setInspected(null);
  }

  function inspectResource(detail: ResourceDetail) {
    setInspected(detail);
    setInspectorOpen(true);
  }

  return (
    <div className="flex h-full overflow-hidden">
      <Rail
        active={view}
        onSelect={selectView}
        mobileOpen={menuOpen}
        onClose={() => setMenuOpen(false)}
      />
      <div className="flex min-w-0 flex-1 flex-col">
        <TopBar
          state={health.state}
          menuOpen={menuOpen}
          onToggleMenu={() => setMenuOpen((v) => !v)}
          inspectorOpen={inspectorOpen}
          onToggleInspector={() => setInspectorOpen((v) => !v)}
          version={VERSION}
        />
        <main className="min-w-0 flex-1 overflow-y-auto p-4 md:p-6">
          {view === "overview" ? (
            <Overview />
          ) : view === "flows" ? (
            <Flows />
          ) : view === "canvas" ? (
            <Canvas />
          ) : view === "metrics" ? (
            <Metrics onInspect={inspectResource} selectedKey={inspected?.key ?? null} />
          ) : view === "compare" ? (
            <Compare />
          ) : view === "simulations" ? (
            <Simulations />
          ) : view === "changelog" ? (
            <Changelog />
          ) : view === "ingest" ? (
            <Ingest />
          ) : (
            <Placeholder view={view} />
          )}
        </main>
      </div>
      <Inspector
        open={inspectorOpen}
        onClose={() => {
          setInspectorOpen(false);
          setInspected(null);
        }}
        view={view}
        state={health.state}
        resource={inspected}
      />
    </div>
  );
}