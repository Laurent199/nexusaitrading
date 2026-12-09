export default function PerformancePage() {
  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
        Performance
      </h1>
      <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
        Backtesting and signal-accuracy reporting arrive with the performance
        engine (Sprint 3+). Every prediction is stored before its target
        candle closes, so results cannot be retroactively edited.
      </div>
    </div>
  );
}
