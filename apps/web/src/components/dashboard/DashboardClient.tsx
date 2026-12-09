"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import CandleChart from "@/components/charts/CandleChart";
import SignalBoard from "@/components/signals/SignalBoard";
import MarketBrowser from "@/components/markets/MarketBrowser";
import type { Candle, Instrument } from "@/types";

interface AiSignal {
  direction: string;
  summary: string;
  signal: {
    probability_up: number | null;
    probability_down: number | null;
    entry_reference: number | null;
    stop_loss: number | null;
    take_profit: number | null;
    target_time: string;
  } | null;
}

const TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"];

export default function DashboardClient() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [symbol, setSymbol] = useState("EUR/USD");
  const [timeframe, setTimeframe] = useState("M5");
  const [candles, setCandles] = useState<Candle[]>([]);
  const [aiSignal, setAiSignal] = useState<AiSignal | null>(null);
  const [authed, setAuthed] = useState(false);

  useEffect(() => {
    setAuthed(Boolean(getToken()));
    api<Instrument[]>("/markets")
      .then((list) => {
        setInstruments(list);
        if (list.length > 0 && !list.some((i) => i.symbol === symbol)) {
          setSymbol(list[0].symbol);
        }
      })
      .catch(() => {});
  }, []);

  const loadCandles = useCallback(() => {
    api<Candle[]>(
      `/markets/${symbol.replace("/", "")}/candles?timeframe=${timeframe}&limit=300`,
    )
      .then(setCandles)
      .catch(() => setCandles([]));
  }, [symbol, timeframe]);

  useEffect(() => {
    loadCandles();
    api<AiSignal>(`/analysis/${symbol.replace("/", "")}?timeframe=${timeframe}`)
      .then(setAiSignal)
      .catch(() => setAiSignal(null));
  }, [loadCandles, symbol, timeframe]);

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
          <select
            value={timeframe}
            onChange={(e) => setTimeframe(e.target.value)}
            className="rounded border border-nexus-border bg-nexus-panel px-2 py-1 font-mono text-xs text-nexus-text"
          >
            {TIMEFRAMES.map((tf) => (
              <option key={tf} value={tf}>
                {tf}
              </option>
            ))}
          </select>
        </div>
      </div>

      <MarketBrowser />

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <CandleChart candles={candles} />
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
                    {aiSignal.signal.take_profit?.toFixed(5) ?? "—"}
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
