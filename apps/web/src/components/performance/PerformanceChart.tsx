"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AreaSeries,
  HistogramSeries,
  UTCTimestamp,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type Time,
} from "lightweight-charts";
import ChartSkeleton from "@/components/charts/ChartSkeleton";
import { areaOptions, baseChartOptions, histogramOptions } from "@/components/charts/theme";

export interface EquityPoint {
  time: string;
  cumulative_pnl: number;
}

export interface TradeMark {
  time: string;
  pnl: number;
}

interface Props {
  points: EquityPoint[];
  trades: TradeMark[];
  loading?: boolean;
}

const BULL = "#34d399";
const BEAR = "#f87171";

function toUnix(iso: string): number {
  return Math.floor(new Date(iso).getTime() / 1000);
}

export default function PerformanceChart({ points, trades, loading }: Props) {
  const equityRef = useRef<HTMLDivElement>(null);
  const ddRef = useRef<HTMLDivElement>(null);
  const equityChartRef = useRef<IChartApi | null>(null);
  const ddChartRef = useRef<IChartApi | null>(null);
  const equitySeriesRef = useRef<ISeriesApi<"Area"> | null>(null);
  const ddSeriesRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const [dots, setDots] = useState<{ x: number; y: number; win: boolean; pnl: number }[]>([]);

  const equityData = useMemo(
    () =>
      points.map((p) => ({
        time: toUnix(p.time) as UTCTimestamp,
        value: p.cumulative_pnl,
      })),
    [points],
  );

  const drawdownData = useMemo(() => {
    const out: { time: UTCTimestamp; value: number; color: string }[] = [];
    let peak = -Infinity;
    for (const p of equityData) {
      peak = Math.max(peak, p.value);
      const dd = p.value - peak;
      out.push({
        time: p.time,
        value: dd,
        color: dd < -0.005 ? "rgba(248,113,113,0.55)" : "rgba(148,163,184,0.12)",
      });
    }
    return out;
  }, [equityData]);

  // cumulative value at each trade close for dot placement
  const tradeDots = useMemo(() => {
    const sorted = [...trades].sort((a, b) => toUnix(a.time) - toUnix(b.time));
    const cum = new Map<number, number>();
    let running = 0;
    for (const t of sorted) {
      running += t.pnl;
      cum.set(toUnix(t.time), running);
    }
    return sorted.map((t) => ({
      time: toUnix(t.time),
      value: cum.get(toUnix(t.time)) ?? 0,
      win: t.pnl >= 0,
      pnl: t.pnl,
    }));
  }, [trades]);

  const metrics = useMemo(() => {
    const pnls = trades.map((t) => t.pnl);
    const wins = pnls.filter((p) => p > 0);
    const losses = pnls.filter((p) => p < 0);
    const winRate = pnls.length ? wins.length / pnls.length : null;
    const grossWin = wins.reduce((a, b) => a + b, 0);
    const grossLoss = -losses.reduce((a, b) => a + b, 0);
    const pf = grossLoss > 0 ? grossWin / grossLoss : grossWin > 0 ? Infinity : null;
    let peak = -Infinity;
    let maxDd = 0;
    for (const p of points) {
      peak = Math.max(peak, p.cumulative_pnl);
      maxDd = Math.min(maxDd, p.cumulative_pnl - peak);
    }
    const mean = pnls.length ? pnls.reduce((a, b) => a + b, 0) / pnls.length : 0;
    const sd = pnls.length > 1 ? Math.sqrt(pnls.reduce((a, b) => a + (b - mean) ** 2, 0) / (pnls.length - 1)) : 0;
    const sharpe = sd > 0 ? mean / sd : null;
    return { winRate, pf, maxDd, sharpe, count: pnls.length };
  }, [trades, points]);

  const layoutDots = useCallback(() => {
    const chart = equityChartRef.current;
    const series = equitySeriesRef.current;
    if (!chart || !series) return;
    const ts = chart.timeScale();
    const out: typeof dots = [];
    for (const d of tradeDots) {
      const x = ts.timeToCoordinate(d.time as Time);
      const y = series.priceToCoordinate(d.value);
      if (x == null || y == null) continue;
      out.push({ x, y, win: d.win, pnl: d.pnl });
    }
    setDots(out);
  }, [tradeDots]);

  useEffect(() => {
    if (!equityRef.current || !ddRef.current) return;

    const eq = createChart(equityRef.current, {
      ...baseChartOptions(),
      rightPriceScale: { borderColor: "rgba(148,163,184,0.15)", scaleMargins: { top: 0.1, bottom: 0.1 } },
      timeScale: { borderColor: "rgba(148,163,184,0.15)", timeVisible: true, secondsVisible: false },
    });
    equityChartRef.current = eq;
    const area = eq.addSeries(AreaSeries, {
      ...areaOptions(BULL),
      lineWidth: 2,
    });
    equitySeriesRef.current = area;

    const dd = createChart(ddRef.current, {
      ...baseChartOptions(),
      rightPriceScale: { borderColor: "rgba(148,163,184,0.15)", scaleMargins: { top: 0.15, bottom: 0.05 } },
      timeScale: { borderColor: "rgba(148,163,184,0.15)", visible: false },
    });
    ddChartRef.current = dd;
    const hist = dd.addSeries(HistogramSeries, {
      ...histogramOptions(""),
      priceLineVisible: false,
      lastValueVisible: false,
    });
    ddSeriesRef.current = hist;

    const onEqRange = () => layoutDots();
    eq.timeScale().subscribeVisibleLogicalRangeChange(onEqRange);
    const ro = new ResizeObserver(() => {
      layoutDots();
      // keep the two charts' time axes in sync
      const r = eq.timeScale().getVisibleLogicalRange();
      if (r) dd.timeScale().setVisibleLogicalRange(r);
    });
    ro.observe(equityRef.current);
    ro.observe(ddRef.current);

    const sync = () => {
      const r = eq.timeScale().getVisibleLogicalRange();
      if (r) dd.timeScale().setVisibleLogicalRange(r);
    };
    eq.timeScale().subscribeVisibleLogicalRangeChange(sync);

    return () => {
      ro.disconnect();
      eq.timeScale().unsubscribeVisibleLogicalRangeChange(onEqRange);
      eq.timeScale().unsubscribeVisibleLogicalRangeChange(sync);
      eq.remove();
      dd.remove();
      equityChartRef.current = null;
      ddChartRef.current = null;
      equitySeriesRef.current = null;
      ddSeriesRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    equitySeriesRef.current?.setData(equityData);
    ddSeriesRef.current?.setData(drawdownData);
    if (equityChartRef.current && equityData.length > 1) {
      equityChartRef.current.timeScale().fitContent();
    }
    requestAnimationFrame(layoutDots);
  }, [equityData, drawdownData, layoutDots]);

  const last = points[points.length - 1];
  const positive = last?.cumulative_pnl >= 0;
  const overlay = loading ? (
    <div className="absolute inset-0 z-30">
      <ChartSkeleton height={360} />
    </div>
  ) : points.length === 0 ? (
    <div className="absolute inset-0 z-30 flex items-center justify-center bg-nexus-panel text-sm text-nexus-muted">
      No closed trades yet — the curve starts plotting after the first
      reconciled exit.
    </div>
  ) : null;

  return (
    <div className="relative rounded border border-nexus-border bg-nexus-panel p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <span className="text-[10px] uppercase tracking-widest text-nexus-muted">
          Equity Curve — cumulative realized P/L
        </span>
        <div className="flex items-center gap-4 font-mono text-[10px] text-nexus-muted">
          <span>
            Trades <span className="text-nexus-text">{metrics.count}</span>
          </span>
          <span>
            Win rate <span className={metrics.winRate != null && metrics.winRate >= 0.5 ? "text-bull" : "text-bear"}>{metrics.winRate != null ? `${(metrics.winRate * 100).toFixed(0)}%` : "—"}</span>
          </span>
          <span>
            Profit factor <span className="text-nexus-text">{metrics.pf == null ? "—" : metrics.pf === Infinity ? "∞" : metrics.pf.toFixed(2)}</span>
          </span>
          <span>
            Sharpe <span className="text-nexus-text">{metrics.sharpe != null ? metrics.sharpe.toFixed(2) : "—"}</span>
          </span>
          <span>
            Max DD <span className="text-bear">{metrics.maxDd.toFixed(2)}</span>
          </span>
          <span className={`text-xs font-semibold ${positive ? "text-bull" : "text-bear"}`}>
            {last ? `${positive ? "+" : ""}${last.cumulative_pnl.toFixed(2)}` : "—"}
          </span>
        </div>
      </div>

      <div className="relative">
        <div ref={equityRef} style={{ height: 240, width: "100%" }} />
        {dots.map((d, i) => (
          <span
            key={i}
            title={`${d.win ? "Win" : "Loss"} ${d.pnl >= 0 ? "+" : ""}${d.pnl.toFixed(2)}`}
            className="pointer-events-none absolute z-10 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full border border-nexus-bg"
            style={{
              left: d.x,
              top: d.y,
              background: d.win ? BULL : BEAR,
              boxShadow: `0 0 6px ${d.win ? BULL : BEAR}88`,
            }}
          />
        ))}
      </div>

      <div className="mt-1 flex items-center justify-between">
        <span className="text-[9px] uppercase tracking-widest text-nexus-muted">Drawdown</span>
      </div>
      <div ref={ddRef} style={{ height: 80, width: "100%" }} />

      <div className="mt-1 flex justify-between font-mono text-[10px] text-nexus-muted">
        <span>{points.length ? new Date(points[0].time).toLocaleString() : ""}</span>
        <span>{last ? new Date(last.time).toLocaleString() : ""}</span>
      </div>
      {overlay}
    </div>
  );
}
