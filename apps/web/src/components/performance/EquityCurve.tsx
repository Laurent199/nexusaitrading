"use client";

interface Point {
  time: string;
  cumulative_pnl: number;
}

const W = 720;
const H = 180;
const PAD = 8;

export default function EquityCurve({ points }: { points: Point[] }) {
  if (points.length === 0) {
    return (
      <div className="flex h-44 items-center justify-center rounded border border-nexus-border bg-nexus-panel text-sm text-nexus-muted">
        No closed trades yet — the curve starts plotting after the first
        reconciled exit.
      </div>
    );
  }

  const values = points.map((p) => p.cumulative_pnl);
  const min = Math.min(0, ...values);
  const max = Math.max(0, ...values);
  const span = max - min || 1;

  const xy = points.map((p, i) => {
    const x = PAD + (i / Math.max(points.length - 1, 1)) * (W - 2 * PAD);
    const y = H - PAD - ((p.cumulative_pnl - min) / span) * (H - 2 * PAD);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  const zeroY = H - PAD - ((0 - min) / span) * (H - 2 * PAD);
  const last = points[points.length - 1];
  const positive = last.cumulative_pnl >= 0;

  return (
    <div className="rounded border border-nexus-border bg-nexus-panel p-4">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-[10px] uppercase tracking-widest text-nexus-muted">
          Equity Curve — cumulative realized P/L
        </span>
        <span className={`font-mono text-xs ${positive ? "text-bull" : "text-bear"}`}>
          {positive ? "+" : ""}
          {last.cumulative_pnl.toFixed(2)}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
        <line
          x1={PAD}
          x2={W - PAD}
          y1={zeroY}
          y2={zeroY}
          stroke="#3a4a5c"
          strokeDasharray="4 4"
        />
        <polyline
          points={xy.join(" ")}
          fill="none"
          stroke={positive ? "#34D399" : "#F87171"}
          strokeWidth="1.5"
        />
        {points.length > 1 && (
          <circle
            cx={W - PAD}
            cy={H - PAD - ((last.cumulative_pnl - min) / span) * (H - 2 * PAD)}
            r="3"
            fill={positive ? "#34D399" : "#F87171"}
          />
        )}
      </svg>
      <div className="mt-1 flex justify-between font-mono text-[10px] text-nexus-muted">
        <span>{new Date(points[0].time).toLocaleString()}</span>
        <span>{new Date(last.time).toLocaleString()}</span>
      </div>
    </div>
  );
}
