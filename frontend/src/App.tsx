import { useState } from "react";
import { Rail } from "./components/Rail";
import { TopBar } from "./components/TopBar";
import { Inspector } from "./components/Inspector";
import { Overview } from "./views/Overview";
import { Flows } from "./views/Flows";
import { Canvas } from "./views/Canvas";
import { Ingest } from "./views/Ingest";
import { Metrics } from "./views/Metrics";
import { Simulations } from "./views/Simulations";
import { Placeholder } from "./views/Placeholder";
import { useHealth } from "./hooks/useHealth";
import type { ViewId } from "./nav";

const VERSION = "0.8.0";

export default function App() {
  const [view, setView] = useState<ViewId>("overview");
  const [menuOpen, setMenuOpen] = useState(false);
  const [inspectorOpen, setInspectorOpen] = useState(false);
  const health = useHealth();

  return (
    <div className="flex h-full overflow-hidden">
      <Rail
        active={view}
        onSelect={setView}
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
            <Metrics />
          ) : view === "simulations" ? (
            <Simulations />
          ) : view === "ingest" ? (
            <Ingest />
          ) : (
            <Placeholder view={view} />
          )}
        </main>
      </div>
      <Inspector open={inspectorOpen} onClose={() => setInspectorOpen(false)} view={view} state={health.state} />
    </div>
  );
}