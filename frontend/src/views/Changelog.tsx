import { useEffect, useRef, useState } from "react";
import {
  getShardChangelog,
  getSnapshotDiff,
  listShards,
  type ChangelogVersion,
  type ShardChangelog,
  type ShardSummary,
  type SnapshotDiff,
  type SnapshotDiffEntry,
} from "../api";
import { Button, Chip, EmptyState, ErrorState, LoadingState, Panel, PanelTitle } from "../components/ui";
import { IconLog } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

function fmt(n: number): string {
  return Number.isInteger(n) ? String(n) : n.toFixed(2).replace(/\.?0+$/, "");
}

function fmtSigned(n: number): string {
  return n > 0 ? `+${fmt(n)}` : fmt(n);
}

function deltaClass(delta: number | null): string {
  if (delta === null) return "text-muted";
  if (delta > 0) return "text-warn";
  if (delta < 0) return "text-accent";
  return "text-muted";
}

/** Render any before/after value: numbers, strings, booleans, or resource rows. */
function fmtValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "number") return fmt(value);
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "string") return value;
  if (typeof value === "object") {
    const row = value as { net?: number };
    return typeof row.net === "number" ? `net ${fmt(row.net)}` : "—";
  }
  return String(value);
}

const KIND_TONE: Record<SnapshotDiffEntry["kind"], "muted" | "ok" | "warn" | "bad"> = {
  metric: "muted",
  resource_added: "ok",
  resource_removed: "bad",
  resource_field: "muted",
  status: "warn",
  dead_gained: "bad",
  dead_lost: "ok",
  conservation: "ok",
};

const KIND_LABEL: Record<SnapshotDiffEntry["kind"], string> = {
  metric: "metric",
  resource_added: "added",
  resource_removed: "removed",
  resource_field: "field",
  status: "status",
  dead_gained: "dead +",
  dead_lost: "dead −",
  conservation: "check",
};

/** One change-log row: kind chip, what moved, before → after, signed delta. */
function EntryRow({ entry }: { entry: SnapshotDiffEntry }) {
  const tone = entry.kind === "conservation" ? (entry.after ? "ok" : "bad") : KIND_TONE[entry.kind];
  const title =
    entry.scope === "world"
      ? entry.label
      : entry.field
        ? `${entry.key} · ${entry.field}`
        : entry.key;
  return (
    <div className="grid grid-cols-[auto_minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-2 py-1.5">
      <Chip tone={tone}>{KIND_LABEL[entry.kind]}</Chip>
      <span className="min-w-0 truncate font-mono text-xs text-ink" title={title}>
        {title}
      </span>
      <span className="w-14 text-right font-mono text-xs text-muted">{fmtValue(entry.before)}</span>
      <span className="w-14 text-right font-mono text-xs text-ink">{fmtValue(entry.after)}</span>
      <span className={`w-16 text-right font-mono text-xs ${deltaClass(entry.delta)}`}>
        {entry.delta === null ? "—" : fmtSigned(entry.delta)}
      </span>
    </div>
  );
}

function EntryList({ entries }: { entries: SnapshotDiffEntry[] }) {
  return (
    <div className="divide-y divide-edge/60">
      {entries.map((entry, i) => (
        <EntryRow key={`${entry.kind}-${entry.key}-${entry.field ?? ""}-${i}`} entry={entry} />
      ))}
    </div>
  );
}

/** Summary chips: only the change categories that actually fired. */
function SummaryChips({ diff }: { diff: SnapshotDiff }) {
  const chips: { label: string; tone: "muted" | "ok" | "warn" | "bad" }[] = [];
  const s = diff.summary;
  if (s.metrics_changed) chips.push({ label: `${s.metrics_changed} metrics`, tone: "warn" });
  if (s.resources_added) chips.push({ label: `${s.resources_added} added`, tone: "ok" });
  if (s.resources_removed) chips.push({ label: `${s.resources_removed} removed`, tone: "bad" });
  if (s.resources_changed) chips.push({ label: `${s.resources_changed} fields`, tone: "muted" });
  if (s.status_changed) chips.push({ label: `${s.status_changed} status`, tone: "warn" });
  if (s.dead_changed) chips.push({ label: `${s.dead_changed} dead`, tone: "bad" });
  if (s.conservation_changed) chips.push({ label: "conservation flip", tone: "bad" });
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap items-center gap-2">
      {chips.map((chip) => (
        <Chip key={chip.label} tone={chip.tone}>{chip.label}</Chip>
      ))}
    </div>
  );
}

export function Changelog() {
  const [shards, setShards] = useState<ShardSummary[] | null>(null);
  const [shardKey, setShardKey] = useState("");
  const [changelog, setChangelog] = useState<ShardChangelog | null>(null);
  const [fromId, setFromId] = useState<number | null>(null);
  const [toId, setToId] = useState<number | null>(null);
  const [pair, setPair] = useState<{ from: { id: number; name: string }; to: { id: number; name: string }; diff: SnapshotDiff } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function loadChangelog(key: string) {
    try {
      const data = await getShardChangelog(key);
      if (!mounted.current) return;
      setChangelog(data);
      // Default the pairwise compare to the two newest versions.
      const versions = data.versions;
      if (versions.length >= 2) {
        setFromId(versions[versions.length - 2].id);
        setToId(versions[versions.length - 1].id);
        void compare(versions[versions.length - 2].id, versions[versions.length - 1].id);
      }
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    }
  }

  useEffect(() => {
    void (async () => {
      try {
        const list = await listShards();
        if (!mounted.current) return;
        setShards(list);
        if (list.length) {
          setShardKey(list[0].key);
          void loadChangelog(list[0].key);
        }
      } catch (err) {
        if (mounted.current) setError(err instanceof Error ? err.message : String(err));
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function pickShard(key: string) {
    setShardKey(key);
    setChangelog(null);
    setFromId(null);
    setToId(null);
    setPair(null);
    setExpanded({});
    setError(null);
    void loadChangelog(key);
  }

  async function compare(from: number, to: number) {
    setBusy(true);
    setError(null);
    try {
      const result = await getSnapshotDiff(from, to);
      if (mounted.current) setPair(result);
    } catch (err) {
      if (mounted.current) setError(err instanceof Error ? err.message : String(err));
    } finally {
      if (mounted.current) setBusy(false);
    }
  }

  const versions = changelog?.versions ?? [];

  return (
    <div className="space-y-4">
      <Panel>
        <PanelTitle>Change log</PanelTitle>
        <p className="mt-2 text-sm text-muted">
          Every completed simulation is a version of the world's balance state. The log below lists
          versions chronologically and what changed between them — the replacement for a hand-written
          build log.
        </p>
        {shards === null ? (
          <LoadingState label="Loading shards…" compact />
        ) : shards.length === 0 ? (
          <div className="mt-4">
            <EmptyState
              title="No shards yet"
              body="Seed the demo world (.venv/bin/python -m backend.seed) or ingest events to create a shard, then run a simulation to capture the first version."
              icon={<IconLog className="h-6 w-6" />}
            />
          </div>
        ) : (
          <label className="mt-4 flex max-w-md flex-col gap-1 text-xs text-muted">
            Shard
            <select className={inputClass} value={shardKey} onChange={(e) => pickShard(e.target.value)} title="Pick a world to read its version history">
              {shards.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </Panel>

      {error ? (
        <ErrorState
          message={error}
          onRetry={shardKey ? () => void loadChangelog(shardKey) : undefined}
          retryTitle="Retry loading the changelog"
        />
      ) : null}

      {changelog === null && shards !== null && shards.length > 0 ? (
        <LoadingState label="Loading versions…" compact />
      ) : changelog ? (
        versions.length === 0 ? (
          <Panel>
            <EmptyState
              title="No versions yet"
              body="Run a simulation on the Simulations view to capture the first snapshot — each completed run becomes a diffable version."
              icon={<IconLog className="h-6 w-6" />}
            />
          </Panel>
        ) : (
          <Panel>
            <PanelTitle>Version history</PanelTitle>
            <p className="mt-1 text-xs text-muted">Chronological, oldest first. Expand a version to see what changed since the previous one.</p>
            <ul className="mt-3 divide-y divide-edge">
              {versions.map((version) => (
                <VersionRow
                  key={version.id}
                  version={version}
                  open={Boolean(expanded[version.id])}
                  onToggle={() => setExpanded((prev) => ({ ...prev, [version.id]: !prev[version.id] }))}
                />
              ))}
            </ul>
          </Panel>
        )
      ) : null}

      {changelog && versions.length >= 2 ? (
        <Panel>
          <PanelTitle>Compare any two versions</PanelTitle>
          <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]">
            <label className="flex flex-col gap-1 text-xs text-muted">
              From
              <select
                className={inputClass}
                value={fromId ?? versions[0].id}
                onChange={(e) => setFromId(Number(e.target.value))}
                title="Baseline version"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>#{v.id} — {v.name}</option>
                ))}
              </select>
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted">
              To
              <select
                className={inputClass}
                value={toId ?? versions[versions.length - 1].id}
                onChange={(e) => setToId(Number(e.target.value))}
                title="Version to compare against"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>#{v.id} — {v.name}</option>
                ))}
              </select>
            </label>
            <div className="flex items-end">
              <Button
                variant="primary"
                onClick={() => void compare(fromId ?? versions[0].id, toId ?? versions[versions.length - 1].id)}
                disabled={busy}
                title="Diff the two versions"
              >
                <IconLog className="h-4 w-4" />
                {busy ? "Comparing…" : "Compare"}
              </Button>
            </div>
          </div>
          <div className="mt-4">
            {pair ? (
              <PairResult pair={pair} />
            ) : busy ? (
              <LoadingState label="Comparing versions…" compact />
            ) : null}
          </div>
        </Panel>
      ) : changelog && versions.length === 1 ? (
        <Panel>
          <div className="flex items-center gap-3 text-sm text-muted">
            <IconLog className="h-5 w-5 text-accent" />
            Only one version so far — run another simulation to have something to diff against.
          </div>
        </Panel>
      ) : null}
    </div>
  );
}

function VersionRow({ version, open, onToggle }: { version: ChangelogVersion; open: boolean; onToggle: () => void }) {
  const metrics = version.metrics;
  return (
    <li className="py-2.5">
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="min-w-0 flex-1 text-left"
          onClick={onToggle}
          title={open ? "Collapse changes" : "Expand changes"}
          aria-expanded={open}
          aria-label={`Version #${version.id} ${version.name} — ${open ? "collapse" : "expand"} changes`}
        >
          <span className="flex min-w-0 items-center gap-2">
            <Chip tone="muted">#{version.id}</Chip>
            <span className="min-w-0 truncate text-sm text-ink hover:text-accent">{version.name}</span>
          </span>
          <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-xs text-muted">
            <span className="hidden font-mono sm:inline">{version.created_at}</span>
            {metrics ? (
              <>
                <span className="font-mono">created {fmt(metrics.faucet_total)}</span>
                <span className="font-mono">net {fmt(metrics.net_total)}</span>
                <span className="font-mono">{version.dead_count ?? 0} dead</span>
              </>
            ) : null}
          </span>
        </button>
        {version.changes === null ? (
          <span className="shrink-0" title="First version — nothing earlier to compare">
            <Chip tone="muted">initial</Chip>
          </span>
        ) : version.changes.identical ? (
          <span className="shrink-0" title={version.note}>
            <Chip tone="ok">identical</Chip>
          </span>
        ) : (
          <button
            type="button"
            className="shrink-0"
            onClick={onToggle}
            title={version.note}
            aria-expanded={open}
            aria-label={`Show ${version.changes.summary.entries} changes in version #${version.id}`}
          >
            <Chip tone="warn">{version.changes.summary.entries} changes</Chip>
          </button>
        )}
      </div>
      {open && version.changes && !version.changes.identical ? (
        <div className="mt-2 rounded-md border border-edge bg-panel-2 px-3 py-2">
          <EntryList entries={version.changes.entries} />
        </div>
      ) : null}
      {open && version.changes?.identical ? (
        <p className="mt-2 text-xs text-muted">No changes — identical to the previous version.</p>
      ) : null}
    </li>
  );
}

function PairResult({ pair }: { pair: { from: { id: number; name: string }; to: { id: number; name: string }; diff: SnapshotDiff } }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold">
          <span className="font-mono text-muted">#{pair.from.id}</span> {pair.from.name} →{" "}
          <span className="font-mono text-muted">#{pair.to.id}</span> {pair.to.name}
        </span>
        {pair.diff.identical ? (
          <Chip tone="ok">identical versions</Chip>
        ) : (
          <Chip tone="warn">{pair.diff.summary.entries} changes</Chip>
        )}
      </div>
      {pair.diff.identical ? (
        <p className="text-sm text-muted">These two versions are identical — nothing moved between them.</p>
      ) : (
        <>
          <SummaryChips diff={pair.diff} />
          <div className="rounded-md border border-edge bg-panel-2 px-3 py-2">
            <div className="grid grid-cols-[auto_minmax(0,1fr)_auto_auto_auto] items-baseline gap-x-2 border-b border-edge pb-1.5">
              <span className="text-[11px] uppercase tracking-wide text-muted">Kind</span>
              <span className="text-[11px] uppercase tracking-wide text-muted">What</span>
              <span className="w-14 text-right text-[11px] uppercase tracking-wide text-muted">From</span>
              <span className="w-14 text-right text-[11px] uppercase tracking-wide text-muted">To</span>
              <span className="w-16 text-right text-[11px] uppercase tracking-wide text-muted">Δ</span>
            </div>
            <EntryList entries={pair.diff.entries} />
          </div>
        </>
      )}
    </div>
  );
}