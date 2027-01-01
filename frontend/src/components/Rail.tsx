import { NAV, type ViewId } from "../nav";

export function Rail({
  active,
  onSelect,
  mobileOpen,
  onClose,
}: {
  active: ViewId;
  onSelect: (id: ViewId) => void;
  mobileOpen: boolean;
  onClose: () => void;
}) {
  const items = NAV.map((item) => {
    const isActive = item.id === active;
    return (
      <button
        key={item.id}
        type="button"
        onClick={() => {
          onSelect(item.id);
          onClose();
        }}
        title={item.hint}
        aria-current={isActive ? "page" : undefined}
        className={`flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-left text-sm transition-colors ${
          isActive
            ? "border border-accent/40 bg-accent/10 text-ink"
            : "border border-transparent text-muted hover:bg-panel-2 hover:text-ink"
        }`}
      >
        <item.icon className={`h-5 w-5 shrink-0 ${isActive ? "text-accent" : ""}`} />
        <span className="min-w-0">
          <span className="block font-medium">{item.label}</span>
          <span className="block truncate text-xs text-muted">{item.hint}</span>
        </span>
      </button>
    );
  });

  return (
    <>
      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-canvas/70 lg:hidden"
          onClick={onClose}
          aria-hidden
        />
      )}
      <nav
        className={`fixed inset-y-0 left-0 z-40 flex w-64 flex-col border-r border-edge bg-panel p-3 transition-transform lg:static lg:translate-x-0 ${
          mobileOpen ? "translate-x-0" : "-translate-x-full"
        }`}
        aria-label="Primary"
      >
        <div className="px-2 pb-3 pt-1 text-[11px] font-semibold uppercase tracking-widest text-muted">
          Flow studio
        </div>
        <div className="flex flex-col gap-1">{items}</div>
        <div className="mt-auto px-2 pb-1 font-mono text-[11px] text-muted">
          slice 0.10.0 · counterfactual diff
        </div>
      </nav>
    </>
  );
}