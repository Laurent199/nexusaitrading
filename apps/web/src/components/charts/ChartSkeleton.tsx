export default function ChartSkeleton({ height = 380 }: { height?: number }) {
  return (
    <div
      className="relative overflow-hidden rounded border border-nexus-border bg-nexus-panel"
      style={{ height }}
    >
      <div className="absolute inset-0 animate-pulse bg-gradient-to-r from-nexus-panel via-nexus-border/40 to-nexus-panel bg-[length:200%_100%]" />
      <div className="absolute inset-x-0 top-6 space-y-3 px-6">
        {Array.from({ length: 6 }).map((_, i) => (
          <div
            key={i}
            className="h-2 rounded bg-nexus-border/50"
            style={{ width: `${88 - i * 9}%` }}
          />
        ))}
      </div>
    </div>
  );
}
