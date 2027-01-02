/** Sortable per-resource table for the metrics dashboard. Rows open the inspector. */

import { useMemo, useState } from "react";
import type { ResourceDetail, ResourceStatus } from "../../api";
import { Chip } from "../../components/ui";

const STATUS_TONE: Record<ResourceStatus, "muted" | "ok" | "warn" | "bad"> = {
  dead: "bad",
  growing: "warn",
  shrinking: "warn",
  stable: "ok",
  idle: "muted",
};

type SortKey = "resource" | "inflow" | "outflow" | "net" | "velocity";

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtPrecise(n: number): string {
  return n.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

export function ResourceTable({
  resources,
  selectedKey,
  onInspect,
}: {
  resources: ResourceDetail[];
  selectedKey: string | null;
  onInspect: (detail: ResourceDetail) => void;
}) {
  const [sortKey, setSortKey] = useState<SortKey>("net");
  const [desc, setDesc] = useState(true);

  const rows = useMemo(() => {
    const sorted = [...resources].sort((a, b) => {
      const av = sortValue(a, sortKey);
      const bv = sortValue(b, sortKey);
      if (typeof av === "string" || typeof bv === "string") {
        return String(av).localeCompare(String(bv)) * (desc ? -1 : 1);
      }
      return (av - bv) * (desc ? -1 : 1);
    });
    return sorted;
  }, [resources, sortKey, desc]);

  function header(key: SortKey, label: string, numeric = true) {
    const active = sortKey === key;
    return (
      <th
        className="px-2 py-2 text-left first:pl-3"
        aria-sort={active ? (desc ? "descending" : "ascending") : "none"}
      >
        <button
          type="button"
          onClick={() => {
            if (active) setDesc((d) => !d);
            else {
              setSortKey(key);
              setDesc(numeric);
            }
          }}
          className={`inline-flex h-7 items-center gap-1 rounded px-1 text-[11px] font-medium uppercase tracking-wide ${
            active ? "text-accent" : "text-muted hover:text-ink"
          }`}
          title={`Sort by ${label}${active && desc ? " (ascending)" : ""}`}
        >
          {label}
          {active ? <span aria-hidden>{desc ? "▾" : "▴"}</span> : null}
        </button>
      </th>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[560px] border-collapse text-sm">
        <thead>
          <tr className="border-b border-edge">
            {header("resource", "Resource", false)}
            <th className="px-2 py-2 text-left text-[11px] font-medium uppercase tracking-wide text-muted">Status</th>
            {header("inflow", "Inflow")}
            {header("outflow", "Outflow")}
            {header("net", "Net")}
            {header("velocity", "Velocity")}
            <th className="px-2 py-2 text-right pr-3 text-[11px] font-medium uppercase tracking-wide text-muted">Out/In</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => {
            const m = row.metrics;
            const selected = row.key === selectedKey;
            return (
              <tr
                key={row.key}
                tabIndex={0}
                aria-label={`Inspect ${row.name} — faucets, sinks, recipes`}
                onClick={() => onInspect(row)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onInspect(row);
                  }
                }}
                className={`cursor-pointer border-b border-edge/60 transition-colors hover:bg-panel-2 ${
                  selected ? "bg-panel-2" : ""
                }`}
                title={`Inspect ${row.name} — faucets, sinks, recipes`}
              >
                <td className="px-2 py-2 pl-3">
                  <div className="font-medium">{row.name}</div>
                  <div className="font-mono text-xs text-muted">{row.key}</div>
                </td>
                <td className="px-2 py-2">
                  <Chip tone={m ? STATUS_TONE[m.status] : "muted"}>{m?.status ?? "no data"}</Chip>
                </td>
                <td className="px-2 py-2 font-mono text-accent">{m ? fmt(m.inflow) : "—"}</td>
                <td className="px-2 py-2 font-mono text-warn">{m ? fmt(m.outflow) : "—"}</td>
                <td className="px-2 py-2 font-mono">{m ? fmt(m.net) : "—"}</td>
                <td className="px-2 py-2 font-mono text-muted">
                  {m?.velocity === null || m?.velocity === undefined ? "—" : `${fmt(m.velocity)} /s`}
                </td>
                <td className="px-2 py-2 pr-3 text-right font-mono text-muted">
                  {m && m.inflow > 0 ? fmtPrecise(m.outflow / m.inflow) : "—"}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function sortValue(row: ResourceDetail, key: SortKey): number | string {
  if (key === "resource") return row.key;
  const m = row.metrics;
  if (!m) return Number.NEGATIVE_INFINITY;
  if (key === "velocity") return m.velocity ?? Number.NEGATIVE_INFINITY;
  return m[key];
}