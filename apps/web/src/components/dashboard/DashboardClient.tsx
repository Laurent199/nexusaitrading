"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import CandleChart from "@/components/charts/CandleChart";
import SignalBoard from "@/components/signals/SignalBoard";
import MarketBrowser from "@/components/markets/MarketBrowser";
import type { Candle, Instrument } from "@/types";

const TIMEFRAMES = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"];

export default function DashboardClient() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [symbol, setSymbol] = useState("EUR/USD");
  const [timeframe, setTimeframe] = useState("M5");
  const [candles, setCandles] = useState<Candle[]>([]);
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
      `/markets/${encodeURIComponent(symbol)}/candles?timeframe=${timeframe}&limit=300`,
    )
      .then(setCandles)
      .catch(() => setCandles([]));
  }, [symbol, timeframe]);

  useEffect(() => {
    loadCandles();
  }, [loadCandles]);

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
          <p className="text-sm text-nexus-muted">
            Signal engine pending (Sprint 3). Predictions will appear here with
            direction, probability, entry, stop-loss and take-profit once the
            model is trained and validated.
          </p>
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
