"use client";

import { useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import PerformanceChart, {
  type EquityPoint,
  type TradeMark,
} from "@/components/performance/PerformanceChart";

interface MarketStat {
  symbol: string;
  timeframe: string;
  evaluated: number;
  accuracy: number | null;
}

interface TradingStats {
  closed_trades: number;
  wins: number;
  losses: number;
  win_rate: number | null;
  total_pnl: number;
  profit_factor: number | null;
}

interface Performance {
  evaluated: number;
  directional_accuracy: number | null;
  by_market: MarketStat[];
  trading: TradingStats;
  equity_curve: EquityPoint[];
  trade_marks?: TradeMark[];
}

function pct(v: number | null | undefined) {
  return v == null ? "—" : `${(v * 100).toFixed(1)}%`;
}

function pnl(v: number | undefined) {
  if (v == null) return "—";
  return `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
}

export default function PerformanceClient() {
  const [data, setData] = useState<Performance | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!getToken()) return;
    api<Performance>("/signals/performance")
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  if (!getToken()) {
    return (
      <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
        <a href="/login" className="text-nexus-text underline">Sign in</a> to view performance.
      </div>
    );
  }
  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data && loading) {
    return (
      <div className="space-y-4">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Performance
        </h1>
        <PerformanceChart points={[]} trades={[]} loading />
      </div>
    );
  }
  if (!data) return <p className="text-sm text-nexus-muted">Loading…</p>;

  const t = data.trading ?? ({} as TradingStats);

  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
        Performance
      </h1>
      <p className="text-xs text-nexus-muted">
        Every prediction is stored before its target candle closes, so results
        cannot be retroactively edited. Trade P/L is reconciled from broker
        deal history.
      </p>

      <PerformanceChart
        points={data.equity_curve ?? []}
        trades={data.trade_marks ?? []}
        loading={loading}
      />

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Evaluated Signals" value={String(data.evaluated)} />
        <Stat label="Directional Accuracy" value={pct(data.directional_accuracy)} />
        <Stat label="Closed Trades" value={String(t.closed_trades ?? 0)} />
        <Stat
          label="Win Rate"
          value={pct(t.win_rate)}
          tone={t.win_rate != null && t.win_rate >= 0.5 ? "bull" : "bear"}
        />
        <Stat
          label="Total P/L"
          value={pnl(t.total_pnl)}
          tone={(t.total_pnl ?? 0) >= 0 ? "bull" : "bear"}
        />
        <Stat label="Profit Factor" value={t.profit_factor?.toFixed(2) ?? "—"} />
        <Stat label="Wins / Losses" value={`${t.wins ?? 0} / ${t.losses ?? 0}`} />
      </div>

      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Accuracy by Market
        </div>
        {data.by_market.length === 0 ? (
          <p className="text-sm text-nexus-muted">
            No evaluated predictions yet — the evaluator scores each signal once
            its target candle closes.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[420px] font-mono text-xs">
            <thead>
              <tr className="text-left text-nexus-muted">
                <th className="pb-2">Symbol</th>
                <th className="pb-2">TF</th>
                <th className="pb-2 text-right">Evaluated</th>
                <th className="pb-2 text-right">Accuracy</th>
              </tr>
            </thead>
            <tbody>
              {data.by_market.map((m) => (
                <tr key={`${m.symbol}-${m.timeframe}`} className="border-t border-nexus-border/50">
                  <td className="py-1.5">{m.symbol}</td>
                  <td className="py-1.5 text-nexus-muted">{m.timeframe}</td>
                  <td className="py-1.5 text-right">{m.evaluated}</td>
                  <td
                    className={`py-1.5 text-right ${
                      (m.accuracy ?? 0) >= 0.5 ? "text-bull" : "text-bear"
                    }`}
                  >
                    {pct(m.accuracy)}
                  </td>
                </tr>
              ))}
            </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

function Stat({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: "bull" | "bear";
}) {
  return (
    <div className="rounded border border-nexus-border bg-nexus-panel p-4">
      <div className="text-[10px] uppercase tracking-widest text-nexus-muted">{label}</div>
      <div
        className={`mt-1 font-mono text-xl font-semibold ${
          tone === "bull" ? "text-bull" : tone === "bear" ? "text-bear" : "text-nexus-text"
        }`}
      >
        {value}
      </div>
    </div>
  );
}
