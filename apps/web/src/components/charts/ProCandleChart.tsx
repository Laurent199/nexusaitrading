"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  UTCTimestamp,
  createChart,
  type IChartApi,
  type IPriceLine,
  type ISeriesApi,
  type MouseEventParams,
  type Time,
} from "lightweight-charts";
import type { Candle } from "@/types";
import ChartSkeleton from "./ChartSkeleton";
import {
  BULL,
  BEAR,
  WARN,
  baseChartOptions,
  candleSeriesOptions,
  histogramOptions,
  lineOptions,
} from "./theme";
import { bollinger, ema, supportResistance, type Ohlc } from "./indicators";
import { SRZonesPrimitive } from "./srPrimitive";

export interface ChartSignalMarker {
  id: string;
  time: number; // unix seconds — candle to anchor on
  price: number; // y position
  direction: "BUY" | "SELL" | "WAIT" | string;
  confidence: number | null;
}

interface Props {
  candles: Candle[];
  height?: number;
  loading?: boolean;
  /** live mid/last price — updates the forming last candle */
  livePrice?: number | null;
  /** dashed horizontal line (e.g. AI target / current price) */
  levelLine?: { price: number; color: string; title: string; style?: LineStyle } | null;
  /** multiple labeled horizontal lines (entry / stop / target zones) */
  priceLines?: { price: number; color: string; title: string; style?: LineStyle }[];
  /** projected path drawn into the future — the "where we expect it to go" arrow */
  forecastPath?: { time: number; value: number }[] | null;
  forecastColor?: string;
  emas?: number[];
  bollinger?: boolean;
  srZones?: boolean;
  rsiPane?: boolean;
  markers?: ChartSignalMarker[];
  onMarkerClick?: (id: string) => void;
  emptyText?: string;
}

interface LegendState {
  time: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number;
}

const EMA_COLORS: Record<number, string> = {
  9: "#22d3ee",
  20: "#818cf8",
  50: "#c084fc",
  100: "#f472b6",
  200: "#fbbf24",
};

// stable defaults — inline `= []` would create a new array each render and
// retrigger effects that call setState, causing an infinite render loop
const EMPTY_EMAS: number[] = [];
const EMPTY_MARKERS: ChartSignalMarker[] = [];

function toUnix(iso: string): number {
  return Math.floor(new Date(iso).getTime() / 1000);
}

export default function ProCandleChart({
  candles,
  height = 420,
  loading,
  livePrice,
  levelLine,
  emas = EMPTY_EMAS,
  bollinger: showBB = false,
  srZones = false,
  markers = EMPTY_MARKERS,
  priceLines,
  forecastPath,
  forecastColor = "#22d3ee",
  onMarkerClick,
  emptyText = "No candle data for this market/timeframe yet",
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volumeRef = useRef<ISeriesApi<"Histogram"> | null>(null);
  const emaRefs = useRef<Map<number, ISeriesApi<"Line">>>(new Map());
  const bbRefs = useRef<{ up?: ISeriesApi<"Line">; mid?: ISeriesApi<"Line">; low?: ISeriesApi<"Line"> }>({});
  const srPrimRef = useRef<SRZonesPrimitive | null>(null);
  const priceLineRef = useRef<IPriceLine | null>(null);
  const priceLinesRef = useRef<IPriceLine[]>([]);
  const forecastRef = useRef<ISeriesApi<"Line"> | null>(null);
  const [legend, setLegend] = useState<LegendState | null>(null);
  const [initError, setInitError] = useState<string | null>(null);
  const [markerPos, setMarkerPos] = useState<{ id: string; x: number; y: number; dir: string; conf: number | null }[]>([]);
  const fittedRef = useRef(false);
  const ohlcRef = useRef<Ohlc[]>([]);

  const ohlc = useMemo<Ohlc[]>(() => {
    const seen = new Set<number>();
    return candles
      .map((c) => ({
        time: toUnix(c.open_time),
        open: Number(c.open),
        high: Number(c.high),
        low: Number(c.low),
        close: Number(c.close),
        volume: Number(c.tick_volume ?? 0),
      }))
      .filter((c) => {
        if (seen.has(c.time)) return false;
        seen.add(c.time);
        return true;
      })
      .sort((a, b) => a.time - b.time);
  }, [candles]);

  useEffect(() => {
    ohlcRef.current = ohlc;
  }, [ohlc]);

  const closes = useMemo(() => ohlc.map((c) => c.close), [ohlc]);

  const emaData = useMemo(() => {
    const map = new Map<number, { time: UTCTimestamp; value: number }[]>();
    for (const p of emas) {
      const series = ema(closes, p);
      map.set(
        p,
        ohlc
          .map((c, i) => ({ time: c.time as UTCTimestamp, value: series[i] }))
          .filter((d): d is { time: UTCTimestamp; value: number } => d.value != null),
      );
    }
    return map;
  }, [ohlc, closes, emas]);

  const bbData = useMemo(() => {
    if (!showBB) return null;
    const bb = bollinger(closes, 20, 2);
    const mk = (arr: (number | null)[]) =>
      ohlc
        .map((c, i) => ({ time: c.time as UTCTimestamp, value: arr[i] }))
        .filter((d): d is { time: UTCTimestamp; value: number } => d.value != null);
    return { up: mk(bb.upper), mid: mk(bb.mid), low: mk(bb.lower) };
  }, [ohlc, closes, showBB]);

  const zones = useMemo(() => (srZones ? supportResistance(ohlc) : []), [ohlc, srZones]);

  const layoutMarkers = useCallback(() => {
    const chart = chartRef.current;
    const series = candleRef.current;
    if (!chart || !series) return;
    const ts = chart.timeScale();
    const out: typeof markerPos = [];
    for (const m of markers) {
      const x = ts.timeToCoordinate(m.time as Time);
      const y = series.priceToCoordinate(m.price);
      if (x == null || y == null) continue;
      out.push({ id: m.id, x, y, dir: m.direction, conf: m.confidence ?? null });
    }
    setMarkerPos(out);
  }, [markers]);

  // ---------- chart bootstrap ----------
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    let chart: IChartApi;
    try {
      chart = createChart(el, baseChartOptions());
    } catch (err) {
      const msg = err instanceof Error ? err.message : "chart init failed";
      queueMicrotask(() => setInitError(msg));
      return;
    }
    chartRef.current = chart;

    const candle = chart.addSeries(CandlestickSeries, candleSeriesOptions);
    candleRef.current = candle;
    const volume = chart.addSeries(HistogramSeries, histogramOptions("", ""));
    volumeRef.current = volume;
    chart.priceScale("").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

    // EMA series (created lazily for requested periods)
    for (const p of [9, 20, 50, 100, 200]) {
      const s = chart.addSeries(LineSeries, lineOptions(EMA_COLORS[p] ?? "#22d3ee"));
      s.applyOptions({ visible: false });
      emaRefs.current.set(p, s);
    }
    const bbUp = chart.addSeries(LineSeries, lineOptions(WARN, 1, LineStyle.Dotted));
    const bbMid = chart.addSeries(LineSeries, lineOptions("#64748b", 1, LineStyle.Dotted));
    const bbLow = chart.addSeries(LineSeries, lineOptions(WARN, 1, LineStyle.Dotted));
    for (const s of [bbUp, bbMid, bbLow]) s.applyOptions({ visible: false });
    bbRefs.current = { up: bbUp, mid: bbMid, low: bbLow };

    const forecast = chart.addSeries(LineSeries, {
      ...lineOptions("#22d3ee", 2, LineStyle.Dashed),
      crosshairMarkerVisible: false,
      priceLineVisible: false,
      lastValueVisible: false,
    });
    forecast.applyOptions({ visible: false });
    forecastRef.current = forecast;

    const sr = new SRZonesPrimitive();
    srPrimRef.current = sr;
    candle.attachPrimitive(sr);

    const onRange = () => layoutMarkers();
    const onCross = (param: MouseEventParams<Time>) => {
      const t = param.time;
      if (t == null) {
        setLegend(null);
        return;
      }
      const idx = ohlcRef.current.findIndex((c) => c.time === Number(t));
      if (idx < 0) return;
      const c = ohlcRef.current[idx];
      setLegend({
        time: new Date(c.time * 1000).toLocaleString(),
        o: c.open,
        h: c.high,
        l: c.low,
        c: c.close,
        v: c.volume,
      });
    };
    chart.timeScale().subscribeVisibleLogicalRangeChange(onRange);
    chart.subscribeCrosshairMove(onCross);

    const ro = new ResizeObserver(() => layoutMarkers());
    ro.observe(el);

    return () => {
      ro.disconnect();
      chart.timeScale().unsubscribeVisibleLogicalRangeChange(onRange);
      chart.unsubscribeCrosshairMove(onCross);
      chart.remove();
      chartRef.current = null;
      candleRef.current = null;
      volumeRef.current = null;
      fittedRef.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // ---------- data ----------
  useEffect(() => {
    const candle = candleRef.current;
    const volume = volumeRef.current;
    const chart = chartRef.current;
    if (!candle || !volume || !chart) return;

    candle.setData(
      ohlc.map((c) => ({
        time: c.time as UTCTimestamp,
        open: c.open,
        high: c.high,
        low: c.low,
        close: c.close,
      })),
    );
    volume.setData(
      ohlc.map((c) => ({
        time: c.time as UTCTimestamp,
        value: c.volume,
        color: c.close >= c.open ? "rgba(52,211,153,0.35)" : "rgba(248,113,113,0.35)",
      })),
    );

    if (!fittedRef.current && ohlc.length > 1) {
      fittedRef.current = true;
      chart.timeScale().fitContent();
    }
    requestAnimationFrame(layoutMarkers);
  }, [ohlc, layoutMarkers]);

  // default legend = last candle (hover overrides via crosshair subscription)
  const lastCandle = ohlc[ohlc.length - 1];
  const defaultLegend: LegendState | null = lastCandle
    ? {
        time: new Date(lastCandle.time * 1000).toLocaleString(),
        o: lastCandle.open,
        h: lastCandle.high,
        l: lastCandle.low,
        c: lastCandle.close,
        v: lastCandle.volume,
      }
    : null;
  const shownLegend = legend ?? defaultLegend;

  // ---------- overlays ----------
  useEffect(() => {
    for (const [p, s] of emaRefs.current) {
      const visible = emas.includes(p);
      s.applyOptions({ visible });
      if (visible) s.setData(emaData.get(p) ?? []);
    }
    const { up, mid, low } = bbRefs.current;
    const bbVisible = showBB && bbData != null;
    up?.applyOptions({ visible: bbVisible });
    mid?.applyOptions({ visible: bbVisible });
    low?.applyOptions({ visible: bbVisible });
    if (bbVisible && bbData) {
      up?.setData(bbData.up);
      mid?.setData(bbData.mid);
      low?.setData(bbData.low);
    }
    if (srPrimRef.current) {
      srPrimRef.current.zones = zones;
    }
    layoutMarkers();
  }, [emas, emaData, showBB, bbData, zones, layoutMarkers]);

  // ---------- level line (current price / AI target) ----------
  useEffect(() => {
    const series = candleRef.current;
    if (!series) return;
    if (priceLineRef.current) {
      series.removePriceLine(priceLineRef.current);
      priceLineRef.current = null;
    }
    if (levelLine) {
      priceLineRef.current = series.createPriceLine({
        price: levelLine.price,
        color: levelLine.color,
        lineWidth: 1,
        lineStyle: levelLine.style ?? LineStyle.Dashed,
        axisLabelVisible: true,
        title: levelLine.title,
      });
    }
  }, [levelLine]);

  // ---------- multiple labeled price lines ----------
  useEffect(() => {
    const series = candleRef.current;
    if (!series) return;
    for (const pl of priceLinesRef.current) series.removePriceLine(pl);
    priceLinesRef.current = [];
    for (const l of priceLines ?? []) {
      priceLinesRef.current.push(
        series.createPriceLine({
          price: l.price,
          color: l.color,
          lineWidth: 1,
          lineStyle: l.style ?? LineStyle.Solid,
          axisLabelVisible: true,
          title: l.title,
        }),
      );
    }
  }, [priceLines]);

  // ---------- forecast path ----------
  useEffect(() => {
    const series = forecastRef.current;
    if (!series) return;
    if (!forecastPath || forecastPath.length < 2) {
      series.applyOptions({ visible: false });
      series.setData([]);
      return;
    }
    series.applyOptions({ visible: true, color: forecastColor });
    series.setData(
      forecastPath.map((pt) => ({ time: pt.time as UTCTimestamp, value: pt.value })),
    );
    // zoom out once so the projection into the future is visible alongside price
    chartRef.current?.timeScale().fitContent();
  }, [forecastPath, forecastColor]);

  // ---------- live price tick ----------
  useEffect(() => {
    const candle = candleRef.current;
    if (!candle || livePrice == null || ohlc.length === 0) return;
    const last = ohlc[ohlc.length - 1];
    candle.update({
      time: last.time as UTCTimestamp,
      open: last.open,
      high: Math.max(last.high, livePrice),
      low: Math.min(last.low, livePrice),
      close: livePrice,
    });
    layoutMarkers();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [livePrice]);

  const fmt = (n: number) =>
    n >= 1000 ? n.toLocaleString(undefined, { maximumFractionDigits: 2 }) : n.toFixed(5);

  const overlay = initError ? (
    <div className="absolute inset-0 z-30 flex items-center justify-center bg-nexus-panel px-4 text-center text-xs text-bear">
      Chart failed to initialize: {initError}
    </div>
  ) : loading ? (
    <div className="absolute inset-0 z-30">
      <ChartSkeleton height={height} />
    </div>
  ) : ohlc.length === 0 ? (
    <div className="absolute inset-0 z-30 flex items-center justify-center bg-nexus-panel text-sm text-nexus-muted">
      {emptyText}
    </div>
  ) : null;

  return (
    <div className="relative overflow-hidden rounded border border-nexus-border bg-nexus-panel">
      {/* OHLC legend */}
      <div className="pointer-events-none absolute left-3 top-2 z-10 flex flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-[10px]">
        {shownLegend ? (
          <>
            <span className="text-nexus-muted">{shownLegend.time}</span>
            <span className="text-nexus-muted">
              O <span className="text-nexus-text">{fmt(shownLegend.o)}</span>
            </span>
            <span className="text-nexus-muted">
              H <span className={shownLegend.h >= shownLegend.o ? "text-bull" : "text-bear"}>{fmt(shownLegend.h)}</span>
            </span>
            <span className="text-nexus-muted">
              L <span className={shownLegend.l >= shownLegend.o ? "text-bull" : "text-bear"}>{fmt(shownLegend.l)}</span>
            </span>
            <span className="text-nexus-muted">
              C <span className={shownLegend.c >= shownLegend.o ? "text-bull" : "text-bear"}>{fmt(shownLegend.c)}</span>
            </span>
            <span className="text-nexus-muted">
              Vol <span className="text-nexus-text">{shownLegend.v.toLocaleString()}</span>
            </span>
          </>
        ) : (
          <span className="text-nexus-muted">Hover for OHLCV</span>
        )}
      </div>

      {/* signal markers */}
      {markerPos.map((m) => {
        const up = m.dir === "BUY";
        const flat = m.dir === "WAIT";
        const color = flat ? WARN : up ? BULL : BEAR;
        return (
          <button
            key={m.id}
            type="button"
            onClick={() => onMarkerClick?.(m.id)}
            title={m.conf != null ? `Confidence ${(m.conf * 100).toFixed(0)}%` : m.dir}
            className="absolute z-20 -translate-x-1/2 -translate-y-full cursor-pointer transition hover:scale-125"
            style={{ left: m.x, top: m.y }}
          >
            <span
              className="flex h-6 w-6 items-center justify-center rounded-full border text-[11px] font-bold shadow-lg"
              style={{
                color,
                borderColor: color,
                background: "rgba(7,11,31,0.85)",
                boxShadow: `0 0 12px ${color}66`,
              }}
            >
              {up ? "▲" : flat ? "●" : "▼"}
            </span>
          </button>
        );
      })}

      <div ref={containerRef} style={{ height, width: "100%" }} />
      {overlay}
    </div>
  );
}
