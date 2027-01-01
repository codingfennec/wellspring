import { useCallback, useEffect, useState } from "react";
import {
  exportModelUrl,
  fetchModelExport,
  importModel,
  listShards,
  modelFileName,
  type ModelFormat,
  type ModelImportSummary,
  type ShardSummary,
} from "../api";
import { Button, Chip, EmptyState, Panel, PanelTitle } from "../components/ui";
import { IconExport } from "../components/icons";

const inputClass =
  "h-9 w-full rounded-md border border-edge bg-panel-2 px-3 text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50";

/** Segmented format switch (JSON / YAML); every control stays intentionally styled. */
function FormatToggle({ value, onChange, disabled }: {
  value: ModelFormat;
  onChange: (v: ModelFormat) => void;
  disabled?: boolean;
}) {
  return (
    <div className="inline-flex h-9 items-stretch overflow-hidden rounded-md border border-edge" role="group" aria-label="Model format">
      {(["json", "yaml"] as const).map((fmt) => (
        <button
          key={fmt}
          type="button"
          disabled={disabled}
          onClick={() => onChange(fmt)}
          aria-pressed={value === fmt}
          title={`Serialize the model as ${fmt.toUpperCase()}`}
          className={`px-4 text-sm font-medium transition-colors disabled:opacity-50 ${
            value === fmt ? "bg-accent/15 text-accent" : "bg-panel-2 text-muted hover:text-ink"
          }`}
        >
          {fmt.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

export function Transfer({ canWrite }: { canWrite: boolean }) {
  const [shards, setShards] = useState<ShardSummary[] | null>(null);
  const [shardError, setShardError] = useState<string | null>(null);
  const [shardKey, setShardKey] = useState("");
  const [exportFormat, setExportFormat] = useState<ModelFormat>("json");
  const [exportNote, setExportNote] = useState<string | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [busyExport, setBusyExport] = useState<"download" | "copy" | null>(null);

  const [importFormat, setImportFormat] = useState<ModelFormat>("json");
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState("");
  const [targetKey, setTargetKey] = useState("");
  const [busyImport, setBusyImport] = useState(false);
  const [summary, setSummary] = useState<ModelImportSummary | null>(null);
  const [importError, setImportError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const rows = await listShards();
      setShards(rows);
      setShardError(null);
      setShardKey((current) => current || rows[0]?.key || "");
    } catch (err) {
      setShards(null);
      setShardError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  async function withExport(kind: "download" | "copy", act: (url: string) => Promise<void>) {
    if (!shardKey.trim()) {
      setExportError("Pick a shard to export first.");
      return;
    }
    setBusyExport(kind);
    setExportError(null);
    setExportNote(null);
    try {
      await act(exportModelUrl(shardKey.trim(), exportFormat));
      setExportNote(
        kind === "download"
          ? `Downloaded ${modelFileName(shardKey.trim(), exportFormat)}`
          : "Model copied to clipboard",
      );
    } catch (err) {
      setExportError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusyExport(null);
    }
  }

  function download() {
    void withExport("download", async (url) => {
      const res = await fetch(url);
      if (!res.ok) throw new Error(`Export failed: HTTP ${res.status}`);
      const blob = await res.blob();
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = modelFileName(shardKey.trim(), exportFormat);
      anchor.click();
      URL.revokeObjectURL(objectUrl);
    });
  }

  function copy() {
    void withExport("copy", async () => {
      const modelText = await fetchModelExport(shardKey.trim(), exportFormat);
      await navigator.clipboard.writeText(modelText);
    });
  }

  function pickFile(file: File) {
    setFileName(file.name);
    const lower = file.name.toLowerCase();
    if (lower.endsWith(".yaml") || lower.endsWith(".yml")) setImportFormat("yaml");
    else if (lower.endsWith(".json")) setImportFormat("json");
    void file.text().then(setText).catch(() => setText(""));
  }

  function submitImport() {
    if (!text.trim()) {
      setImportError("Paste a model document or choose a file first.");
      return;
    }
    // Mirror the Ingest view: catch JSON syntax errors before the request so
    // the user gets instant feedback (YAML is validated server-side).
    if (importFormat === "json") {
      try {
        JSON.parse(text);
      } catch (err) {
        setImportError(`JSON parse error: ${err instanceof Error ? err.message : String(err)}`);
        return;
      }
    }
    setBusyImport(true);
    setImportError(null);
    setSummary(null);
    void importModel(text, importFormat, targetKey)
      .then((result) => {
        setSummary(result);
        void refresh();
      })
      .catch((err) => setImportError(err instanceof Error ? err.message : String(err)))
      .finally(() => setBusyImport(false));
  }

  return (
    <div className="flex flex-col gap-4">
      <header>
        <h1 className="text-lg font-semibold">Model transfer</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted">
          Export a shard's full model — resources, faucets, sinks, and recipes — as JSON or YAML,
          then re-import it into a fresh shard. Events and snapshots stay behind; the model travels.
        </p>
      </header>

      {shardError && (
        <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
          {shardError}
        </div>
      )}

      <Panel className="flex flex-col gap-3">
        <PanelTitle>Export a shard model</PanelTitle>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <label className="flex-1">
            <span className="mb-1 block text-xs uppercase tracking-wide text-muted">Shard</span>
            <select
              className={inputClass}
              value={shardKey}
              onChange={(e) => setShardKey(e.target.value)}
              disabled={!shards || shards.length === 0}
              title="Shard whose model will be exported"
            >
              {!shards && <option value="">Loading shards…</option>}
              {shards?.map((s) => (
                <option key={s.key} value={s.key}>
                  {s.name} ({s.key})
                </option>
              ))}
            </select>
          </label>
          <FormatToggle value={exportFormat} onChange={setExportFormat} />
        </div>
        <div className="flex flex-wrap gap-2">
          <Button variant="primary" onClick={download} disabled={busyExport !== null || !shards?.length} title="Download the model file">
            {busyExport === "download" ? "Exporting…" : "Download file"}
          </Button>
          <Button onClick={copy} disabled={busyExport !== null || !shards?.length} title="Copy the serialized model to the clipboard">
            {busyExport === "copy" ? "Copying…" : "Copy"}
          </Button>
        </div>
        {exportNote && (
          <p className="font-mono text-xs text-accent" role="status">{exportNote}</p>
        )}
        {exportError && (
          <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
            {exportError}
          </div>
        )}
        {shards && shards.length === 0 && (
          <EmptyState
            title="No shards to export"
            body="Ingest events or import a model first — the Transfer view exports whatever shards exist."
            icon={<IconExport className="h-8 w-8" />}
          />
        )}
      </Panel>

      {canWrite ? (
        <Panel className="flex flex-col gap-3">
          <PanelTitle>Import into a fresh shard</PanelTitle>
          <div className="grid gap-3 lg:grid-cols-2">
            <div className="flex flex-col gap-3">
              <label
                className="flex h-9 cursor-pointer items-center justify-center rounded-md border border-dashed border-edge bg-panel-2 px-3 text-sm text-muted hover:border-accent/60"
                title="Choose a model file (.json, .yaml, .yml)"
              >
                <input
                  type="file"
                  accept=".json,.yaml,.yml,application/json,application/yaml,text/yaml"
                  className="sr-only"
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) pickFile(file);
                  }}
                />
                {fileName || "Choose model file…"}
              </label>
              <textarea
                className="min-h-40 flex-1 rounded-md border border-edge bg-panel-2 p-3 font-mono text-xs text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/50"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={'{"format":"wellspring.model","version":1,"shard":{"key":"…","name":"…"},"resources":[…]}'}
                spellCheck={false}
                aria-label="Model document"
              />
            </div>
            <div className="flex flex-col gap-3">
              <div className="flex items-end justify-between gap-3">
                <FormatToggle value={importFormat} onChange={setImportFormat} />
              </div>
              <label className="flex-1">
                <span className="mb-1 block text-xs uppercase tracking-wide text-muted">Target shard key (optional)</span>
                <input
                  className={inputClass}
                  value={targetKey}
                  onChange={(e) => setTargetKey(e.target.value)}
                  placeholder="empty = the model's own key"
                  spellCheck={false}
                />
              </label>
              <Button variant="primary" onClick={submitImport} disabled={busyImport} title="Validate the document and create a fresh shard">
                {busyImport ? "Importing…" : "Import model"}
              </Button>
              <p className="text-xs text-muted">
                Imports land in a <span className="text-ink">fresh</span> shard; an existing key is rejected.
                Malformed documents return field-level validation errors.
              </p>
            </div>
          </div>
          {importError && (
            <div role="alert" className="rounded-md border border-bad/40 bg-bad/10 px-3 py-2 text-sm text-bad">
              {importError}
            </div>
          )}
          {summary && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border border-accent/40 bg-accent/10 px-3 py-2">
              <Chip tone="ok">imported {summary.shard.key}</Chip>
              <Chip>{summary.counts.resources} resources</Chip>
              <Chip>{summary.counts.faucets} faucets</Chip>
              <Chip>{summary.counts.sinks} sinks</Chip>
              <Chip>{summary.counts.recipes} recipes</Chip>
            </div>
          )}
        </Panel>
      ) : (
        <Panel className="flex items-center gap-3">
          <IconExport className="h-5 w-5 shrink-0 text-muted" />
          <p className="text-sm text-muted">
            Viewer role — model import is editor-only. Sign in as an editor to import JSON or YAML
            models; exporting stays available.
          </p>
        </Panel>
      )}
    </div>
  );
}