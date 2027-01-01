import { useCallback, useEffect, useRef, useState } from "react";
import { ingestCsv, ingestJson, listEvents, type EventRow, type IngestSummary } from "../api";
import { Button, Chip, EmptyState, Panel, PanelTitle } from "../components/ui";
import { IconImport } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

export function Ingest({ canWrite }: { canWrite: boolean }) {
  const [shard, setShard] = useState("");
  const [jsonText, setJsonText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState<"json" | "csv" | null>(null);
  const [summary, setSummary] = useState<IngestSummary | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [events, setEvents] = useState<EventRow[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const reloadToken = useRef(0);

  const refresh = useCallback(async () => {
    const token = ++reloadToken.current;
    setLoading(true);
    setListError(null);
    try {
      const { events: rows } = await listEvents(shard || undefined);
      if (token === reloadToken.current) setEvents(rows);
    } catch (err) {
      if (token === reloadToken.current) {
        setEvents(null);
        setListError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      if (token === reloadToken.current) setLoading(false);
    }
  }, [shard]);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function run(kind: "json" | "csv", action: () => Promise<IngestSummary>) {
    setBusy(kind);
    setFormError(null);
    try {
      const result = await action();
      setSummary(result);
      void refresh();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  function submitJson() {
    let parsed: unknown;
    try {
      parsed = JSON.parse(jsonText);
    } catch (err) {
      setFormError(`JSON parse error: ${err instanceof Error ? err.message : String(err)}`);
      return;
    }
    if (!Array.isArray(parsed) && !(parsed && typeof parsed === "object")) {
      setFormError("Expected a JSON array of events, or {events: [...], shard?}");
      return;
    }
    void run("json", () => ingestJson(shard, parsed));
  }

  function submitCsv() {
    if (!file) {
      setFormError("Choose a CSV file first.");
      return;
    }
    void run("csv", () => ingestCsv(shard, file));
  }

  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="text-lg font-semibold">Event ingest</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Import flow events as JSON or CSV. Schema: timestamp, actor, resource, delta, reason.
          Malformed rows are reported per line; valid rows still land.
        </p>
      </header>

      <Panel>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <label className="flex-1">
            <span className="mb-1 block text-xs uppercase tracking-wide text-muted">Shard key (optional)</span>
            <input
              className={inputClass}
              value={shard}
              onChange={(e) => setShard(e.target.value)}
              placeholder="empty = default shard"
              spellCheck={false}
            />
          </label>
        </div>
      </Panel>

      {formError && (
        <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
          {formError}
        </div>
      )}

      {canWrite ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <Panel className="flex flex-col gap-3">
            <PanelTitle>JSON payload</PanelTitle>
            <textarea
              className="min-h-36 flex-1 rounded-md border border-edge bg-panel-2 p-3 font-mono text-xs text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50"
              value={jsonText}
              onChange={(e) => setJsonText(e.target.value)}
              placeholder={'[{"timestamp":"2026-01-15T08:30:00Z","actor":"guild","resource":"iron_ore","delta":12,"reason":"shipment"}]'}
              spellCheck={false}
            />
            <Button variant="primary" onClick={submitJson} disabled={busy !== null} title="Validate and persist the JSON events">
              {busy === "json" ? "Ingesting…" : "Ingest JSON"}
            </Button>
          </Panel>

          <Panel className="flex flex-col gap-3">
            <PanelTitle>CSV upload</PanelTitle>
            <label
              className="flex h-9 cursor-pointer items-center justify-center rounded-md border border-dashed border-edge bg-panel-2 px-3 text-sm text-muted hover:border-accent/60"
              title="Choose a CSV file with columns timestamp, actor, resource, delta, reason"
            >
              <input
                type="file"
                accept=".csv,text/csv"
                className="sr-only"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
              {file ? file.name : "Choose CSV file…"}
            </label>
            <Button variant="primary" onClick={submitCsv} disabled={busy !== null} title="Validate and persist the CSV rows">
              {busy === "csv" ? "Ingesting…" : "Ingest CSV"}
            </Button>
            <p className="text-xs text-muted">
              Header required: <span className="font-mono">timestamp, actor, resource, delta</span>; reason optional.
            </p>
          </Panel>
        </div>
      ) : (
        <Panel className="flex items-center gap-3">
          <IconImport className="h-5 w-5 shrink-0 text-muted" />
          <p className="text-sm text-muted">
            Viewer role — event ingest is editor-only. Sign in as an editor to import
            JSON or CSV events; the table below stays readable.
          </p>
        </Panel>
      )}

      {summary && (
        <Panel className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-3">
            <PanelTitle>Batch #{summary.batch_id}</PanelTitle>
            <div className="flex gap-2">
              <Chip tone="ok">{summary.inserted} inserted</Chip>
              <Chip tone={summary.errors.length ? "bad" : "muted"}>{summary.errors.length} errors</Chip>
            </div>
          </div>
          {summary.errors.length > 0 && (
            <ul className="flex flex-col gap-1.5">
              {summary.errors.map((err, i) => (
                <li key={i} className="rounded-md border border-edge bg-panel-2 px-3 py-2 text-sm">
                  <span className="font-mono text-xs text-bad">line {err.line}</span>
                  <span className="mx-2 font-mono text-xs text-warn">{err.field}</span>
                  <span className="text-muted">{err.message}</span>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}

      <Panel className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-3">
          <PanelTitle>Recent events</PanelTitle>
          <Button onClick={() => void refresh()} disabled={loading} title="Reload the event list">
            {loading ? "Loading…" : "Refresh"}
          </Button>
        </div>
        {loading && !events && <p className="text-sm text-muted">Loading events…</p>}
        {listError && (
          <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
            {listError}
          </div>
        )}
        {!loading && !listError && events && events.length === 0 && (
          <EmptyState
            title="No events ingested yet"
            body="Import a JSON array or CSV file above; valid rows appear here immediately."
            icon={<IconImport className="h-8 w-8" />}
          />
        )}
        {events && events.length > 0 && (
          <div className="overflow-x-auto rounded-md border border-edge">
            <table className="w-full min-w-[560px] text-left text-sm">
              <thead>
                <tr className="border-b border-edge text-xs uppercase tracking-wide text-muted">
                  <th className="px-3 py-2 font-medium">Time (UTC)</th>
                  <th className="px-3 py-2 font-medium">Actor</th>
                  <th className="px-3 py-2 font-medium">Resource</th>
                  <th className="px-3 py-2 text-right font-medium">Delta</th>
                  <th className="px-3 py-2 font-medium">Reason</th>
                  <th className="px-3 py-2 font-medium">Source</th>
                </tr>
              </thead>
              <tbody>
                {events.map((row) => (
                  <tr key={row.id} className="border-b border-edge/60 last:border-0">
                    <td className="whitespace-nowrap px-3 py-2 font-mono text-xs text-muted">{row.timestamp}</td>
                    <td className="px-3 py-2">{row.actor}</td>
                    <td className="px-3 py-2">{row.resource_name}</td>
                    <td className={`px-3 py-2 text-right font-mono ${row.delta > 0 ? "text-accent" : "text-warn"}`}>
                      {row.delta > 0 ? "+" : ""}
                      {row.delta}
                    </td>
                    <td className="max-w-40 truncate px-3 py-2 text-muted" title={row.reason}>
                      {row.reason || "—"}
                    </td>
                    <td className="px-3 py-2 font-mono text-xs text-muted">{row.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  );
}