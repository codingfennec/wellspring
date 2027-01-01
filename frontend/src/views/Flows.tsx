import { useState } from "react";
import { expandRecipes, type ExpansionResult, type RecipeSpec } from "../api";
import { Button, Panel, PanelTitle, Stat } from "../components/ui";
import { IconFlow } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

type Scenario = {
  id: string;
  label: string;
  hint: string;
  resource: string;
  rate: number;
  recipes: RecipeSpec[];
};

const SCENARIOS: Scenario[] = [
  {
    id: "linear",
    label: "Bakery chain",
    hint: "wheat → flour → bread",
    resource: "bread",
    rate: 4,
    recipes: [
      { name: "bake_bread", inputs: { flour: 2 }, outputs: { bread: 1 } },
      { name: "mill_flour", inputs: { wheat: 3 }, outputs: { flour: 1 } },
    ],
  },
  {
    id: "branching",
    label: "Feast (branching)",
    hint: "wheat + milk converge on one recipe",
    resource: "feast",
    rate: 1,
    recipes: [
      { name: "feast", inputs: { bread: 2, cheese: 1 }, outputs: { feast: 1 } },
      { name: "bake_bread", inputs: { wheat: 2 }, outputs: { bread: 1 } },
      { name: "mature_cheese", inputs: { milk: 2 }, outputs: { cheese: 1 } },
    ],
  },
  {
    id: "split",
    label: "Iron, two veins",
    hint: "two recipes feed the same resource",
    resource: "iron",
    rate: 2,
    recipes: [
      { name: "mine_iron", inputs: { iron_ore: 2 }, outputs: { iron: 1 } },
      { name: "refine_steel", inputs: { scrap: 3 }, outputs: { iron: 1 } },
    ],
  },
  {
    id: "cyclic",
    label: "Smelt ↔ forge loop",
    hint: "iron → steel → iron cycles; flagged, never loops",
    resource: "iron",
    rate: 5,
    recipes: [
      { name: "smelt", inputs: { iron: 1 }, outputs: { steel: 1 } },
      { name: "forge", inputs: { steel: 1 }, outputs: { iron: 1 } },
    ],
  },
];

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

export function Flows() {
  const [scenarioId, setScenarioId] = useState(SCENARIOS[0].id);
  const [rate, setRate] = useState(String(SCENARIOS[0].rate));
  const [depth, setDepth] = useState("8");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ExpansionResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const scenario = SCENARIOS.find((s) => s.id === scenarioId) ?? SCENARIOS[0];

  function pickScenario(id: string) {
    const next = SCENARIOS.find((s) => s.id === id);
    if (!next) return;
    setScenarioId(id);
    setRate(String(next.rate));
    setResult(null);
    setError(null);
  }

  async function run() {
    const parsedRate = Number(rate);
    const parsedDepth = Number(depth);
    if (!Number.isFinite(parsedRate) || parsedRate < 0) {
      setError("Demand rate must be a number ≥ 0.");
      return;
    }
    if (!Number.isInteger(parsedDepth) || parsedDepth < 1) {
      setError("Max depth must be a whole number ≥ 1.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      setResult(await expandRecipes(scenario.recipes, { [scenario.resource]: parsedRate }, parsedDepth));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const demandEntries = Object.entries(result?.effective_demand ?? {});

  return (
    <div className="space-y-4">
      <Panel>
        <PanelTitle>Recipe graph expansion</PanelTitle>
        <p className="mt-2 text-sm text-muted">
          Expand a demand for finished goods backwards through the recipe graph into raw
          resource demand, with per-edge throughput and cycle safety.
        </p>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1 text-xs text-muted">
            Scenario
            <select className={inputClass} value={scenarioId} onChange={(e) => pickScenario(e.target.value)}>
              {SCENARIOS.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.label} — {s.hint}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">
            Demand: {scenario.resource} / tick
            <input
              className={inputClass}
              type="number"
              min={0}
              step="any"
              value={rate}
              onChange={(e) => setRate(e.target.value)}
            />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted">
            Max recursion depth
            <input
              className={inputClass}
              type="number"
              min={1}
              step={1}
              value={depth}
              onChange={(e) => setDepth(e.target.value)}
            />
          </label>
          <div className="flex items-end">
            <Button variant="primary" onClick={() => void run()} disabled={busy} title="Expand demand through the recipe graph">
              <IconFlow className="h-4 w-4" />
              {busy ? "Expanding…" : "Expand graph"}
            </Button>
          </div>
        </div>
      </Panel>

      {error ? (
        <div className="rounded-md border border-bad/40 bg-panel px-4 py-3 text-sm text-bad" role="alert">
          {error}
        </div>
      ) : null}

      {result && result.cycles.length > 0 ? (
        <div className="rounded-md border border-warn/40 bg-panel px-4 py-3 text-sm text-warn" role="alert">
          {result.cycles.length} cycle{result.cycles.length > 1 ? "s" : ""} detected and stopped —
          expansion would otherwise recurse forever:{" "}
          {result.cycles.map((path) => (
            <span key={path.join(">")} className="font-mono text-xs">
              {path.join(" → ")}{" "}
            </span>
          ))}
        </div>
      ) : null}

      {result && result.truncated.length > 0 ? (
        <div className="rounded-md border border-edge bg-panel-2 px-4 py-3 text-sm text-muted">
          Depth cap reached at {result.truncated.map((t) => `${t.resource} (depth ${t.depth})`).join(", ")} —
          those branches were not expanded further.
        </div>
      ) : null}

      {result ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel>
            <PanelTitle>Effective raw demand</PanelTitle>
            {demandEntries.length === 0 ? (
              <p className="mt-3 text-sm text-muted">
                No raw resources needed — every demanded resource is produced by a recipe
                {result.cycles.length ? " (and the chain is cyclic)" : ""}.
              </p>
            ) : (
              <ul className="mt-3 space-y-2">
                {demandEntries.map(([resource, qty]) => (
                  <li key={resource} className="flex items-center justify-between gap-3 rounded-md border border-edge bg-panel-2 px-3 py-2">
                    <span className="truncate text-sm">{resource}</span>
                    <span className="font-mono text-sm text-accent">{fmt(qty)} / tick</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel>
            <PanelTitle>Throughput per edge</PanelTitle>
            {result.edges.length === 0 ? (
              <p className="mt-3 text-sm text-muted">No edges — nothing flows through this graph.</p>
            ) : (
              <ul className="mt-3 space-y-2">
                {result.edges.map((edge) => (
                  <li
                    key={`${edge.source}>${edge.target}>${edge.recipe}`}
                    className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 rounded-md border border-edge bg-panel-2 px-3 py-2"
                  >
                    <span className="min-w-0 text-sm">
                      <span className="font-mono">{edge.source}</span>
                      <span className="text-muted"> → </span>
                      <span className="font-mono">{edge.target}</span>
                      <span className="ml-2 text-xs text-muted">via {edge.recipe}</span>
                    </span>
                    <span className="font-mono text-sm text-accent">{fmt(edge.throughput)} / tick</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      ) : (
        !error ? (
          <Panel>
            <div className="flex items-center gap-3 text-sm text-muted">
              <IconFlow className="h-5 w-5 text-accent" />
              Pick a scenario and press <span className="text-ink">Expand graph</span> to see raw
              demand and per-edge throughput. Cyclic graphs are flagged, never followed forever.
            </div>
          </Panel>
        ) : null
      )}

      {result ? (
        <div className="grid gap-2 sm:grid-cols-3">
          <Stat label="Raw demand resources" value={String(demandEntries.length)} />
          <Stat label="Graph edges" value={String(result.edges.length)} />
          <Stat
            label="Cycles / truncations"
            value={`${result.cycles.length} / ${result.truncated.length}`}
            tone={result.cycles.length ? "warn" : undefined}
          />
        </div>
      ) : null}
    </div>
  );
}