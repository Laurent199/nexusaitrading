"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { LineStyle } from "lightweight-charts";
import { api, hasToken, subscribeToToken } from "@/lib/api";
import ProCandleChart from "@/components/charts/ProCandleChart";
import TimeframeBar from "@/components/charts/TimeframeBar";
import SignalBoard from "@/components/signals/SignalBoard";
import MarketBrowser from "@/components/markets/MarketBrowser";
import type { Candle, Instrument, Quote } from "@/types";

const DASH_EMAS = [20, 50];

interface AiSignal {
  direction: string;
  summary: string;
  signal: {
    probability_up: number | null;
    probability_down: number | null;
    entry_reference: number | null;
    stop_loss: number | null;
    take_profit: number | null;
    target_price?: number | null;
    target_time: string;
  } | null;
}

export default function DashboardClient() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [symbol, setSymbol] = useState("EUR/USD");
  const [timeframe, setTimeframe] = useState("M5");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [loading, setLoading] = useState(true);
  const [aiSignal, setAiSignal] = useState<AiSignal | null>(null);
  const [quote, setQuote] = useState<Quote | null>(null);
  const [quoteLive, setQuoteLive] = useState(false);
  const authed = useSyncExternalStore(subscribeToToken, hasToken, () => false);

  useEffect(() => {
    api<Instrument[]>("/markets")
      .then((list) => {
        setInstruments(list);
        if (list.length > 0 && !list.some((i) => i.symbol === symbol)) {
          setSymbol(list[0].symbol);
        }
      })
      .catch(() => {});
  }, [symbol]);

  const loadCandles = useCallback(() => {
    api<Candle[]>(
      `/markets/${symbol.replace("/", "")}/candles?timeframe=${timeframe}&limit=500`,
    )
      .then(setCandles)
      .catch(() => setCandles([]))
      .finally(() => setLoading(false));
  }, [symbol, timeframe]);

  useEffect(() => {
    loadCandles();
    const id = setInterval(loadCandles, 30000);
    return () => clearInterval(id);
  }, [loadCandles]);

  useEffect(() => {
    api<AiSignal>(`/analysis/${symbol.replace("/", "")}?timeframe=${timeframe}`)
      .then(setAiSignal)
      .catch(() => setAiSignal(null));
  }, [symbol, timeframe]);

  // live quote polling for the price line + LIVE badge
  useEffect(() => {
    let alive = true;
    const poll = () => {
      api<Quote>(`/markets/${symbol.replace("/", "")}/quote`)
        .then((q) => {
          if (!alive) return;
          setQuote(q);
          setQuoteLive(
            q.timestamp != null &&
              Date.now() - new Date(q.timestamp).getTime() < 120_000 &&
              q.bid != null,
          );
        })
        .catch(() => {});
    };
    poll();
    const id = setInterval(poll, 10000);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [symbol]);

  const isLive = quoteLive;
  const livePrice = quote?.bid != null && quote?.ask != null
    ? (quote.bid + quote.ask) / 2
    : quote?.bid ?? null;

  const aiTarget =
    aiSignal?.signal?.take_profit ?? aiSignal?.signal?.target_price ?? null;
  const lastClose = candles.length ? Number(candles[candles.length - 1].close) : null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Market Overview
        </h1>
        <div className="flex items-center gap-2">
          <select
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            className="rounded border border-nexus-border bg-nexus-panel px-2 py-1 font-mono text-xs text-nexus-text"
          >
            {(instruments.length ? instruments.map((i) => i.symbol) : ["EUR/USD", "GBP/USD", "XAU/USD"]).map(
              (s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ),
            )}
          </select>
          <TimeframeBar value={timeframe} onChange={setTimeframe} />
        </div>
      </div>

      <MarketBrowser />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <div className="mb-1 flex items-center justify-between">
            <span className="font-mono text-[10px] uppercase tracking-widest text-nexus-muted">
              {symbol} · {timeframe}
            </span>
            <span className="flex items-center gap-2 font-mono text-[11px]">
              {livePrice != null && (
                <span className="text-nexus-text">{livePrice.toFixed(5)}</span>
              )}
              <span
                className={`flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-[9px] font-bold uppercase tracking-widest ${
                  isLive
                    ? "border-bull/40 bg-bull/10 text-bull"
                    : "border-nexus-border text-nexus-muted"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${isLive ? "animate-pulse bg-bull" : "bg-nexus-muted"}`}
                />
                {isLive ? "Live" : "Offline"}
              </span>
            </span>
          </div>
          <ProCandleChart
            candles={candles}
            loading={loading}
            livePrice={livePrice}
            emas={DASH_EMAS}
            levelLine={
              aiTarget != null && lastClose != null
                ? {
                    price: aiTarget,
                    color: "#818cf8",
                    title: `AI ${aiSignal?.direction === "SELL" ? "target" : "proj"}`,
                    style: LineStyle.Dashed,
                  }
                : livePrice != null
                  ? { price: livePrice, color: "#34d399", title: "PRICE" }
                  : null
            }
          />
        </div>
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
            AI Signal — {symbol} {timeframe}
          </div>
          {aiSignal ? (
            <div className="space-y-2 text-sm">
              <div
                className={`text-2xl font-bold ${
                  aiSignal.direction === "BUY"
                    ? "text-bull"
                    : aiSignal.direction === "SELL"
                      ? "text-bear"
                      : "text-warn"
                }`}
              >
                {aiSignal.direction}
              </div>
              <p className="text-xs text-nexus-muted">{aiSignal.summary}</p>
              {aiSignal.signal && (
                <dl className="grid grid-cols-2 gap-x-3 gap-y-1 font-mono text-[11px] text-nexus-muted">
                  <dt>Entry</dt>
                  <dd className="text-right text-nexus-text">
                    {aiSignal.signal.entry_reference?.toFixed(5) ?? "—"}
                  </dd>
                  <dt>Stop</dt>
                  <dd className="text-right text-nexus-text">
                    {aiSignal.signal.stop_loss?.toFixed(5) ?? "—"}
                  </dd>
                  <dt>Target</dt>
                  <dd className="text-right text-nexus-text">
                    {(aiSignal.signal.take_profit ?? aiSignal.signal.target_price)?.toFixed(5) ?? "—"}
                  </dd>
                  <dt>Resolves</dt>
                  <dd className="text-right text-nexus-text">
                    {new Date(aiSignal.signal.target_time).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </dd>
                </dl>
              )}
            </div>
          ) : (
            <p className="text-sm text-nexus-muted">
              No signal data for this market yet.
            </p>
          )}
          {!authed && (
            <p className="mt-3 text-xs text-warn">
              <a href="/login" className="underline">Sign in</a> to access trading features.
            </p>
          )}
        </div>
      </div>

      <div>
        <h2 className="mb-2 text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Latest Signals
        </h2>
        <SignalBoard />
      </div>
    </div>
  );
}
