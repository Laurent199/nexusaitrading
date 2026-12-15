"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import ProCandleChart, { type ChartSignalMarker } from "@/components/charts/ProCandleChart";
import TimeframeBar from "@/components/charts/TimeframeBar";
import { snapshotAt, type Ohlc } from "@/components/charts/indicators";
import WhyPanel from "@/components/analysis/WhyPanel";
import type { Candle, Instrument, Signal } from "@/types";

interface Analysis {
  symbol: string;
  timeframe: string;
  direction: string;
  summary: string;
  indicators: Record<string, number | boolean | null>;
  signal: Signal | null;
}

interface HistoryRow {
  signal: Signal;
  result: {
    actual_close: number | null;
    actual_direction: string | null;
    directional_correct: boolean | null;
    evaluated_at: string | null;
  } | null;
}

interface PerfRow {
  symbol: string;
  timeframe: string;
  evaluated: number;
  accuracy: number | null;
}

function fmt(n: number | null | undefined, digits = 5): string {
  return n != null && Number.isFinite(Number(n)) ? Number(n).toFixed(digits) : "—";
}

function IndicatorCard({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "bull" | "bear" | "warn" | "muted";
}) {
  const cls =
    tone === "bull"
      ? "text-bull"
      : tone === "bear"
        ? "text-bear"
        : tone === "warn"
          ? "text-warn"
          : "text-nexus-text";
  return (
    <div className="rounded border border-nexus-border bg-nexus-panel p-3">
      <div className="text-[10px] uppercase tracking-widest text-nexus-muted">{label}</div>
      <div className={`mt-1 font-mono text-lg font-semibold ${cls}`}>{value}</div>
      {sub && <div className="mt-0.5 text-[10px] text-nexus-muted">{sub}</div>}
    </div>
  );
}

function rsiZone(rsi: number | null): { label: string; tone: "bull" | "bear" | "warn" | "muted" } {
  if (rsi == null) return { label: "—", tone: "muted" };
  if (rsi >= 70) return { label: "Overbought", tone: "bear" };
  if (rsi <= 30) return { label: "Oversold", tone: "bull" };
  if (rsi >= 55) return { label: "Bullish", tone: "bull" };
  if (rsi <= 45) return { label: "Bearish", tone: "bear" };
  return { label: "Neutral", tone: "muted" };
}

const TF_SECONDS: Record<string, number> = {
  M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400, D1: 86400,
};

interface PlainBullet {
  text: string;
  tone: "bull" | "bear" | "warn" | "muted";
}

function plainEnglish(opts: {
  direction: string;
  close: number | null;
  ema20: number | null;
  ema50: number | null;
  rsi: number | null;
  macdHist: number | null;
  bbPos: number | null;
}): { headline: string; sub: string; bullets: PlainBullet[]; tone: "bull" | "bear" | "warn" } {
  const { direction, close, ema50, rsi, macdHist, bbPos } = opts;
  const bullets: PlainBullet[] = [];

  if (close != null && ema50 != null) {
    bullets.push(
      close > ema50
        ? { text: "Price is ABOVE the trend line — buyers are in control right now", tone: "bull" }
        : { text: "Price is BELOW the trend line — sellers are in control right now", tone: "bear" },
    );
  }
  if (rsi != null) {
    if (rsi >= 70) bullets.push({ text: `Market is OVERHEATED (RSI ${rsi.toFixed(0)}) — like a stretched rubber band, it may snap back down`, tone: "bear" });
    else if (rsi <= 30) bullets.push({ text: `Market is OVERSOLD (RSI ${rsi.toFixed(0)}) — beaten down hard, a bounce upward is possible`, tone: "bull" });
    else bullets.push({ text: `Market temperature is normal (RSI ${rsi.toFixed(0)}) — no extreme in either direction`, tone: "muted" });
  }
  if (macdHist != null) {
    bullets.push(
      macdHist > 0
        ? { text: "Momentum is pushing UP — the wind is at the buyers' backs", tone: "bull" }
        : { text: "Momentum is pushing DOWN — the wind is at the sellers' backs", tone: "bear" },
    );
  }
  if (bbPos != null) {
    if (bbPos > 0.9) bullets.push({ text: "Price is at the very TOP of its normal range — a pullback is common from here", tone: "warn" });
    else if (bbPos < 0.1) bullets.push({ text: "Price is at the very BOTTOM of its normal range — a bounce is common from here", tone: "warn" });
  }

  if (direction === "BUY") {
    return {
      headline: "The market looks like it wants to go UP",
      sub: "The system would look for places to BUY — profit if price rises",
      bullets,
      tone: "bull",
    };
  }
  if (direction === "SELL") {
    return {
      headline: "The market looks like it wants to go DOWN",
      sub: "The system would look for places to SELL — profit if price falls",
      bullets,
      tone: "bear",
    };
  }
  return {
    headline: "No clear direction right now",
    sub: "The market is undecided — sitting out is a position too",
    bullets,
    tone: "warn",
  };
}

export default function AnalysisClient() {
  const params = useSearchParams();
  const [symbol, setSymbol] = useState(params.get("symbol") ?? "EUR/USD");
  const [timeframe, setTimeframe] = useState("M5");
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [data, setData] = useState<Analysis | null>(null);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [history, setHistory] = useState<HistoryRow[]>([]);
  const [perf, setPerf] = useState<PerfRow | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [now, setNow] = useState(() => Date.now());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [chartEmas, setChartEmas] = useState<number[]>([20, 50]);
  const [showBB, setShowBB] = useState(true);
  const [showSR, setShowSR] = useState(true);

  useEffect(() => {
    api<Instrument[]>("/markets")
      .then((inst) => setInstruments(inst.filter((i) => i.enabled)))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    let cancelled = false;
    const sym = symbol.replace("/", "");
    Promise.all([
      api<Analysis>(`/analysis/${sym}?timeframe=${timeframe}`).catch((e) => {
        throw e;
      }),
      api<Candle[]>(`/markets/${sym}/candles?timeframe=${timeframe}&limit=1000`).catch(
        () => [] as Candle[],
      ),
      api<HistoryRow[]>(`/signals/history?symbol=${encodeURIComponent(symbol)}&limit=200`).catch(
        () => [] as HistoryRow[],
      ),
      api<{ by_market: PerfRow[] }>("/signals/performance").catch(() => ({ by_market: [] })),
    ])
      .then(([a, c, h, p]) => {
        if (cancelled) return;
        setData(a);
        setCandles(c);
        setHistory(h);
        setPerf(
          p.by_market.find((r) => r.symbol === symbol && r.timeframe === timeframe) ?? null,
        );
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : "Failed to load analysis");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [symbol, timeframe]);

  const ind = data?.indicators ?? {};
  const sig = data?.signal ?? null;
  const rsi = typeof ind.rsi_14 === "number" ? ind.rsi_14 : null;
  const rsiZ = rsiZone(rsi);
  const close = typeof ind.close === "number" ? ind.close : null;
  const ema20 = typeof ind.ema_20 === "number" ? ind.ema_20 : null;
  const ema50 = typeof ind.ema_50 === "number" ? ind.ema_50 : null;
  const atr = typeof ind.atr_14 === "number" ? ind.atr_14 : null;
  const bbPos = typeof ind.bb_position === "number" ? ind.bb_position : null;
  const macd = typeof ind.macd === "number" ? ind.macd : null;
  const macdSig = typeof ind.macd_signal === "number" ? ind.macd_signal : null;
  const macdHist = typeof ind.macd_hist === "number" ? ind.macd_hist : null;

  const direction = data?.direction ?? "WAIT";
  const confidence =
    sig && direction !== "WAIT"
      ? direction === "BUY"
        ? sig.probability_up
        : sig.probability_down
      : null;
  const entry = sig?.entry_reference ?? null;
  const sl = sig?.stop_loss ?? null;
  const tp = sig?.take_profit ?? null;
  const rr =
    entry != null && sl != null && tp != null && sl !== entry
      ? Math.abs(tp - entry) / Math.abs(entry - sl)
      : null;
  const resolveMs = sig?.target_time ? new Date(sig.target_time).getTime() - now : null;
  const resolveLabel =
    resolveMs == null
      ? null
      : resolveMs <= 0
        ? "resolving…"
        : `${Math.floor(resolveMs / 60000)}m ${Math.floor((resolveMs % 60000) / 1000)}s`;

  const emaAlignment = useMemo(() => {
    if (close == null || ema20 == null || ema50 == null) return null;
    if (close > ema20 && ema20 > ema50) return { label: "Bullish stack", tone: "bull" as const };
    if (close < ema20 && ema20 < ema50) return { label: "Bearish stack", tone: "bear" as const };
    return { label: "Mixed / transitioning", tone: "warn" as const };
  }, [close, ema20, ema50]);

  const verdict = useMemo(
    () => plainEnglish({ direction, close, ema20, ema50, rsi, macdHist, bbPos }),
    [direction, close, ema20, ema50, rsi, macdHist, bbPos],
  );

  // labeled horizontal lines: entry / danger / target in caveman language
  const zoneLines = useMemo(() => {
    if (!sig || direction === "WAIT" || entry == null) return [];
    const isBuy = direction === "BUY";
    const lines: { price: number; color: string; title: string }[] = [
      { price: entry, color: "#818cf8", title: isBuy ? "BUY HERE" : "SELL HERE" },
    ];
    if (sl != null) lines.push({ price: sl, color: "#f87171", title: "DANGER LINE — wrong if hit" });
    if (tp != null) lines.push({ price: tp, color: "#34d399", title: "TARGET — where we expect it" });
    return lines;
  }, [sig, direction, entry, sl, tp]);

  const chartOhlc = useMemo<Ohlc[]>(
    () =>
      candles.map((c) => ({
        time: Math.floor(new Date(c.open_time).getTime() / 1000),
        open: Number(c.open),
        high: Number(c.high),
        low: Number(c.low),
        close: Number(c.close),
        volume: Number(c.tick_volume ?? 0),
      })),
    [candles],
  );

  // projected path: straight dashed line from the last close toward the target,
  // extended ~25 candles into the future so it reads as an arrow of intent
  const forecastPath = useMemo(() => {
    if (!sig || direction === "WAIT" || tp == null || chartOhlc.length === 0) return null;
    const step = TF_SECONDS[timeframe] ?? 300;
    const last = chartOhlc[chartOhlc.length - 1];
    const pts: { time: number; value: number }[] = [];
    const n = 25;
    for (let i = 0; i <= n; i++) {
      pts.push({
        time: last.time + i * step,
        value: last.close + ((tp - last.close) * i) / n,
      });
    }
    return pts;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sig, direction, tp, chartOhlc, timeframe]);

  const candleIndexAt = (unix: number) => {
    let idx = -1;
    for (let i = chartOhlc.length - 1; i >= 0; i--) {
      if (chartOhlc[i].time <= unix) {
        idx = i;
        break;
      }
    }
    return idx;
  };

  const markers = useMemo<ChartSignalMarker[]>(
    () =>
      history
        .filter(({ signal: s }) => s.timeframe === timeframe && s.direction !== "WAIT")
        .map(({ signal: s }) => {
          const idx = candleIndexAt(Math.floor(new Date(s.generated_at).getTime() / 1000));
          if (idx < 0) return null;
          return {
            id: s.id,
            time: chartOhlc[idx].time,
            price: s.entry_reference ?? chartOhlc[idx].close,
            direction: s.direction,
            confidence:
              s.direction === "BUY" ? s.probability_up : s.probability_down,
          };
        })
        .filter((m): m is ChartSignalMarker => m != null),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [history, timeframe, chartOhlc],
  );

  const selectedRow = history.find((h) => h.signal.id === selectedId) ?? null;
  const selectedSnap = useMemo(() => {
    if (!selectedRow) return null;
    const idx = candleIndexAt(
      Math.floor(new Date(selectedRow.signal.generated_at).getTime() / 1000),
    );
    return idx >= 0 ? snapshotAt(chartOhlc, idx) : null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedRow, chartOhlc]);

  const digits = symbol.includes("JPY") ? 3 : symbol.includes("XAU") ? 2 : 5;

  const toggleEma = (p: number) =>
    setChartEmas((cur) => (cur.includes(p) ? cur.filter((x) => x !== p) : [...cur, p].sort((a, b) => a - b)));

  const pickSymbol = (v: string) => {
    setLoading(true);
    setError(null);
    setSymbol(v);
  };
  const pickTimeframe = (v: string) => {
    setLoading(true);
    setError(null);
    setTimeframe(v);
  };

  return (
    <div className="space-y-4">
      {/* Header + selectors */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Market Analysis
        </h1>
        <div className="flex items-center gap-2">
          <select
            value={symbol}
            onChange={(e) => pickSymbol(e.target.value)}
            className="rounded border border-nexus-border bg-nexus-panel px-2 py-1 font-mono text-sm text-nexus-text"
          >
            {instruments.map((i) => (
              <option key={i.id} value={i.symbol}>
                {i.symbol}
              </option>
            ))}
            {instruments.length === 0 && <option value={symbol}>{symbol}</option>}
          </select>
          <TimeframeBar value={timeframe} onChange={pickTimeframe} />
        </div>
      </div>

      {error && <p className="text-sm text-bear">{error}</p>}
      {loading && !data && <p className="text-sm text-nexus-muted">Loading analysis…</p>}

      {data && (
        <>
          {/* Signal hero */}
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="rounded border border-nexus-border bg-nexus-panel p-4">
              <div className="flex items-center justify-between">
                <div className="text-[10px] uppercase tracking-widest text-nexus-muted">
                  AI Signal — {data.symbol} {data.timeframe}
                </div>
                {perf?.accuracy != null && (
                  <div
                    className={`font-mono text-[10px] ${
                      perf.accuracy >= 0.55 ? "text-bull" : "text-bear"
                    }`}
                  >
                    {(perf.accuracy * 100).toFixed(0)}% acc · n={perf.evaluated}
                  </div>
                )}
              </div>
              <div
                className={`mt-2 text-3xl font-bold ${
                  direction === "BUY"
                    ? "text-bull"
                    : direction === "SELL"
                      ? "text-bear"
                      : "text-warn"
                }`}
              >
                {direction}
              </div>
              <div className="mt-1 font-mono text-xs text-nexus-muted">
                {confidence != null ? `confidence ${(confidence * 100).toFixed(0)}%` : "no model signal"}
                {resolveLabel && <span className="ml-2">resolves in {resolveLabel}</span>}
              </div>
              {sig && (
                <div className="mt-3 grid grid-cols-3 gap-2 border-t border-nexus-border/60 pt-3 font-mono text-xs">
                  <div>
                    <div className="text-[10px] uppercase text-nexus-muted">Entry</div>
                    <div className="text-nexus-text">{fmt(entry, digits)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase text-nexus-muted">Stop</div>
                    <div className="text-bear">{fmt(sl, digits)}</div>
                  </div>
                  <div>
                    <div className="text-[10px] uppercase text-nexus-muted">Target</div>
                    <div className="text-bull">{fmt(tp, digits)}</div>
                  </div>
                  <div className="col-span-3 flex justify-between border-t border-nexus-border/40 pt-2">
                    <span className="text-nexus-muted">R:R</span>
                    <span className="text-nexus-text">{rr != null ? `${rr.toFixed(2)} : 1` : "—"}</span>
                  </div>
                </div>
              )}
              <p className="mt-3 text-xs text-nexus-muted">{data.summary}</p>
            </div>

            {/* Indicator grid */}
            <div className="rounded border border-nexus-border bg-nexus-panel p-4 lg:col-span-2">
              <div className="mb-3 flex items-center justify-between">
                <div className="text-[10px] uppercase tracking-widest text-nexus-muted">
                  Technical Indicators — last {candles.length || 300} candles
                </div>
                {close != null && (
                  <div className="font-mono text-sm text-nexus-text">{fmt(close, digits)}</div>
                )}
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                <IndicatorCard
                  label="RSI-14"
                  value={rsi != null ? rsi.toFixed(1) : "—"}
                  sub={rsiZ.label}
                  tone={rsiZ.tone}
                />
                <IndicatorCard
                  label="MACD hist"
                  value={macdHist != null ? macdHist.toFixed(5) : "—"}
                  sub={
                    macdHist == null
                      ? undefined
                      : macdHist > 0
                        ? "bullish momentum"
                        : "bearish momentum"
                  }
                  tone={macdHist == null ? "muted" : macdHist > 0 ? "bull" : "bear"}
                />
                <IndicatorCard
                  label="ATR-14"
                  value={atr != null ? atr.toFixed(digits) : "—"}
                  sub="avg true range"
                />
                <IndicatorCard
                  label="EMA-20"
                  value={ema20 != null ? fmt(ema20, digits) : "—"}
                  sub={close != null && ema20 != null ? (close > ema20 ? "price above" : "price below") : undefined}
                  tone={close != null && ema20 != null ? (close > ema20 ? "bull" : "bear") : "muted"}
                />
                <IndicatorCard
                  label="EMA-50"
                  value={ema50 != null ? fmt(ema50, digits) : "—"}
                  sub={close != null && ema50 != null ? (close > ema50 ? "price above" : "price below") : undefined}
                  tone={close != null && ema50 != null ? (close > ema50 ? "bull" : "bear") : "muted"}
                />
                <IndicatorCard
                  label="Trend stack"
                  value={emaAlignment?.label ?? "—"}
                  tone={emaAlignment?.tone ?? "muted"}
                />
                <IndicatorCard
                  label="Bollinger pos"
                  value={bbPos != null ? `${(bbPos * 100).toFixed(0)}%` : "—"}
                  sub="0=lower band · 100=upper"
                  tone={
                    bbPos == null ? "muted" : bbPos > 0.8 ? "bear" : bbPos < 0.2 ? "bull" : "muted"
                  }
                />
                <IndicatorCard
                  label="MACD / signal"
                  value={`${fmt(macd, 5)} / ${fmt(macdSig, 5)}`}
                  sub={macd != null && macdSig != null ? (macd > macdSig ? "MACD above signal" : "MACD below signal") : undefined}
                />
              </div>
            </div>
          </div>

          {/* Plain-English verdict */}
          <div
            className={`rounded border p-4 ${
              verdict.tone === "bull"
                ? "border-bull/40 bg-bull/5"
                : verdict.tone === "bear"
                  ? "border-bear/40 bg-bear/5"
                  : "border-warn/40 bg-warn/5"
            }`}
          >
            <div className="flex flex-wrap items-center gap-4">
              <div
                className={`flex h-14 w-14 shrink-0 items-center justify-center rounded-full border-2 text-3xl font-bold ${
                  verdict.tone === "bull"
                    ? "border-bull text-bull"
                    : verdict.tone === "bear"
                      ? "border-bear text-bear"
                      : "border-warn text-warn"
                }`}
                style={{
                  boxShadow: `0 0 24px ${
                    verdict.tone === "bull" ? "#34d39955" : verdict.tone === "bear" ? "#f8717155" : "#fbbf2455"
                  }`,
                }}
              >
                {verdict.tone === "bull" ? "▲" : verdict.tone === "bear" ? "▼" : "■"}
              </div>
              <div className="min-w-0 flex-1">
                <div className="text-lg font-bold text-nexus-text">{verdict.headline}</div>
                <div className="text-xs text-nexus-muted">{verdict.sub}</div>
              </div>
            </div>
            <ul className="mt-3 space-y-1.5 border-t border-nexus-border/40 pt-3">
              {verdict.bullets.map((b, i) => (
                <li key={i} className="flex items-start gap-2 text-xs">
                  <span
                    className={`mt-0.5 inline-block h-2 w-2 shrink-0 rounded-full ${
                      b.tone === "bull"
                        ? "bg-bull"
                        : b.tone === "bear"
                          ? "bg-bear"
                          : b.tone === "warn"
                            ? "bg-warn"
                            : "bg-nexus-muted"
                    }`}
                  />
                  <span className="text-nexus-text">{b.text}</span>
                </li>
              ))}
            </ul>
            {sig && direction !== "WAIT" && entry != null && sl != null && tp != null && (
              <div className="mt-3 grid gap-2 border-t border-nexus-border/40 pt-3 text-xs sm:grid-cols-3">
                <div className="rounded border border-indigo-400/40 bg-indigo-500/10 p-2">
                  <div className="font-semibold text-indigo-300">
                    {direction === "BUY" ? "BUY HERE" : "SELL HERE"} — {fmt(entry, digits)}
                  </div>
                  <div className="mt-0.5 text-nexus-muted">This is where the trade starts.</div>
                </div>
                <div className="rounded border border-bear/40 bg-bear/10 p-2">
                  <div className="font-semibold text-bear">DANGER LINE — {fmt(sl, digits)}</div>
                  <div className="mt-0.5 text-nexus-muted">
                    If price reaches here, the idea was wrong — the trade closes and the loss stays small.
                  </div>
                </div>
                <div className="rounded border border-bull/40 bg-bull/10 p-2">
                  <div className="font-semibold text-bull">TARGET — {fmt(tp, digits)}</div>
                  <div className="mt-0.5 text-nexus-muted">
                    This is where we expect the market to go. The dashed line on the chart shows the path.
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* Chart */}
          <div>
            <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10px] uppercase tracking-widest text-nexus-muted">
                {data.symbol} {data.timeframe} candles
                {markers.length > 0 && (
                  <span className="ml-2 normal-case text-nexus-muted/70">
                    · {markers.length} AI signals — click a marker for the reasoning
                  </span>
                )}
              </span>
              <div className="flex flex-wrap items-center gap-1.5">
                {([20, 50, 200] as const).map((p) => (
                  <button
                    key={p}
                    type="button"
                    onClick={() => toggleEma(p)}
                    className={`rounded border px-2 py-1 font-mono text-[10px] transition ${
                      chartEmas.includes(p)
                        ? "border-indigo-400/50 bg-indigo-500/15 text-indigo-300"
                        : "border-nexus-border text-nexus-muted hover:text-nexus-text"
                    }`}
                  >
                    EMA {p}
                  </button>
                ))}
                {(
                  [
                    ["BB", showBB, () => setShowBB((v) => !v)],
                    ["S/R", showSR, () => setShowSR((v) => !v)],
                  ] as const
                ).map(([label, on, toggle]) => (
                  <button
                    key={label}
                    type="button"
                    onClick={toggle}
                    className={`rounded border px-2 py-1 font-mono text-[10px] transition ${
                      on
                        ? "border-fuchsia-400/50 bg-fuchsia-500/15 text-fuchsia-300"
                        : "border-nexus-border text-nexus-muted hover:text-nexus-text"
                    }`}
                  >
                    {label}
                  </button>
                ))}
              </div>
            </div>
            <ProCandleChart
              candles={candles}
              loading={loading && candles.length === 0}
              emas={chartEmas}
              bollinger={showBB}
              srZones={showSR}
              markers={markers}
              priceLines={zoneLines}
              forecastPath={forecastPath}
              forecastColor={direction === "BUY" ? "#34d399" : "#f87171"}
              onMarkerClick={(id) => setSelectedId(id)}
            />
          </div>

          {/* Prediction history */}
          <div className="rounded border border-nexus-border bg-nexus-panel p-4">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-nexus-muted">
              Recent Predictions — {symbol}
            </div>
            {history.length === 0 ? (
              <p className="text-sm text-nexus-muted">No evaluated predictions yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] text-xs">
                  <thead>
                    <tr className="border-b border-nexus-border/60 text-left text-[10px] uppercase tracking-widest text-nexus-muted">
                      <th className="py-1.5 pr-3">Time</th>
                      <th className="py-1.5 pr-3">TF</th>
                      <th className="py-1.5 pr-3">Call</th>
                      <th className="py-1.5 pr-3 text-right">Conf</th>
                      <th className="py-1.5 pr-3 text-right">Entry</th>
                      <th className="py-1.5 pr-3 text-right">Actual</th>
                      <th className="py-1.5 text-right">Result</th>
                    </tr>
                  </thead>
                  <tbody>
                    {history.map(({ signal: s, result }) => {
                      const conf =
                        s.direction === "BUY"
                          ? s.probability_up
                          : s.direction === "SELL"
                            ? s.probability_down
                            : null;
                      return (
                        <tr key={s.id} className="border-b border-nexus-border/40 last:border-0">
                          <td className="py-1.5 pr-3 font-mono text-nexus-muted">
                            {new Date(s.generated_at).toLocaleString()}
                          </td>
                          <td className="py-1.5 pr-3 font-mono">{s.timeframe}</td>
                          <td
                            className={`py-1.5 pr-3 font-mono font-semibold ${
                              s.direction === "BUY"
                                ? "text-bull"
                                : s.direction === "SELL"
                                  ? "text-bear"
                                  : "text-warn"
                            }`}
                          >
                            {s.direction}
                          </td>
                          <td className="py-1.5 pr-3 text-right font-mono">
                            {conf != null ? `${(conf * 100).toFixed(0)}%` : "—"}
                          </td>
                          <td className="py-1.5 pr-3 text-right font-mono">
                            {fmt(s.entry_reference, digits)}
                          </td>
                          <td className="py-1.5 pr-3 text-right font-mono text-nexus-muted">
                            {result?.actual_close != null ? fmt(result.actual_close, digits) : "—"}
                          </td>
                          <td className="py-1.5 text-right">
                            {result == null ? (
                              <span className="text-nexus-muted">pending</span>
                            ) : result.directional_correct == null ? (
                              <span className="text-nexus-muted">—</span>
                            ) : result.directional_correct ? (
                              <span className="font-semibold text-bull">correct</span>
                            ) : (
                              <span className="font-semibold text-bear">wrong</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Assistant moved to the global floating widget (TerminalShell) */}
        </>
      )}

      <WhyPanel
        row={selectedRow}
        snap={selectedSnap}
        digits={digits}
        onClose={() => setSelectedId(null)}
      />
    </div>
  );
}
