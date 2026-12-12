"use client";

import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { useWsChannel } from "@/lib/ws";
import type { Candle, Instrument, Quote, Signal } from "@/types";

interface MarketStats {
  changePct: number | null;
  spark: number[];
  loading: boolean;
}

interface PerfRow {
  symbol: string;
  timeframe: string;
  evaluated: number;
  accuracy: number | null;
}

const SPARK_BARS = 60;

function Sparkline({ data, positive }: { data: number[]; positive: boolean }) {
  if (data.length < 2) return <div className="h-8" />;
  const min = Math.min(...data);
  const max = Math.max(...data);
  const range = max - min || 1;
  const W = 120;
  const H = 32;
  const step = W / (data.length - 1);
  const pts = data
    .map((v, i) => `${(i * step).toFixed(1)},${(H - 2 - ((v - min) / range) * (H - 4)).toFixed(1)}`)
    .join(" ");
  const color = positive ? "#34d399" : "#f87171";
  return (
    <svg width={W} height={H} className="overflow-visible">
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5" />
    </svg>
  );
}

function signalDir(s: Signal | undefined): { label: string; cls: string; conf: number | null } {
  if (!s || s.direction === "WAIT") return { label: "—", cls: "text-nexus-muted", conf: null };
  const conf =
    s.direction === "BUY" ? s.probability_up : s.direction === "SELL" ? s.probability_down : null;
  return {
    label: s.direction,
    cls: s.direction === "BUY" ? "text-bull" : "text-bear",
    conf: conf != null ? Math.round(conf * 100) : null,
  };
}

export default function MarketBrowser() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [signals, setSignals] = useState<Record<string, Signal>>({});
  const [perf, setPerf] = useState<Record<string, PerfRow>>({});
  const [stats, setStats] = useState<Record<string, MarketStats>>({});
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const wsQuotes = useWsChannel<Quote[]>("markets");

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const [inst, sigs, performance] = await Promise.all([
          api<Instrument[]>("/markets"),
          api<Signal[]>("/signals?limit=200").catch(() => [] as Signal[]),
          api<{ by_market: PerfRow[] }>("/signals/performance").catch(() => ({ by_market: [] })),
        ]);
        if (cancelled) return;
        const enabled = inst.filter((i) => i.enabled);
        setInstruments(enabled);

        const sigMap: Record<string, Signal> = {};
        for (const s of sigs) {
          const key = `${s.symbol ?? ""}|${s.timeframe}`;
          if (s.symbol && !sigMap[key]) sigMap[key] = s;
        }
        setSignals(sigMap);

        const perfMap: Record<string, PerfRow> = {};
        for (const p of performance.by_market ?? []) {
          perfMap[`${p.symbol}|${p.timeframe}`] = p;
        }
        setPerf(perfMap);

        const quoteResults = await Promise.all(
          enabled.map((i) =>
            api<Quote>(`/markets/${i.symbol.replace("/", "")}/quote`).catch(() => null),
          ),
        );
        if (cancelled) return;
        const qmap: Record<string, Quote> = {};
        quoteResults.forEach((q) => {
          if (q?.symbol) qmap[q.symbol] = q;
        });
        setQuotes(qmap);

        // Per-symbol candle stats + sparkline (M5)
        const candleResults = await Promise.all(
          enabled.map((i) =>
            api<Candle[]>(`/markets/${i.symbol.replace("/", "")}/candles?timeframe=M5&limit=${SPARK_BARS}`)
              .catch(() => [] as Candle[]),
          ),
        );
        if (cancelled) return;
        const smap: Record<string, MarketStats> = {};
        candleResults.forEach((cs, idx) => {
          const sym = enabled[idx]?.symbol;
          if (!sym) return;
          const closes = cs.map((c) => Number(c.close)).filter((n) => Number.isFinite(n));
          smap[sym] = {
            changePct: closes.length > 1 ? ((closes[closes.length - 1] - closes[0]) / closes[0]) * 100 : null,
            spark: closes.slice(-SPARK_BARS),
            loading: false,
          };
        });
        setStats(smap);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    const id = setInterval(load, 30000); // slow fallback poll; WS is primary for quotes
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    if (wsQuotes && Array.isArray(wsQuotes)) {
      setQuotes((prev) => {
        const next = { ...prev };
        wsQuotes.forEach((q) => {
          if (q?.symbol) next[q.symbol] = q;
        });
        return next;
      });
      setLive(true);
    }
  }, [wsQuotes]);

  const rows = useMemo(() => {
    return instruments.map((inst) => {
      const sym = inst.symbol;
      const q = quotes[sym];
      const sig = signals[`${sym}|M5`];
      const dir = signalDir(sig);
      const acc = perf[`${sym}|M5`];
      const st = stats[sym];
      const bid = q?.bid != null ? Number(q.bid) : null;
      const ask = q?.ask != null ? Number(q.ask) : null;
      const spread = bid != null && ask != null ? ask - bid : null;
      const mid = bid != null && ask != null ? (bid + ask) / 2 : null;
      return { inst, sym, q, bid, ask, spread, mid, dir, acc, st };
    });
  }, [instruments, quotes, signals, perf, stats]);

  if (loading) return <p className="text-sm text-nexus-muted">Loading markets…</p>;

  const advancing = rows.filter((r) => (r.st?.changePct ?? 0) > 0).length;
  const declining = rows.filter((r) => (r.st?.changePct ?? 0) < 0).length;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        {live ? (
          <div className="flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-bull">
            <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-bull" />
            Live — MT5 bridge
          </div>
        ) : (
          <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Polling</div>
        )}
        <div className="font-mono text-[10px] text-nexus-muted">
          {advancing} up · {declining} down · {rows.length} instruments
        </div>
      </div>

      <div className="overflow-x-auto rounded border border-nexus-border">
        <table className="w-full min-w-[900px] text-sm">
          <thead>
            <tr className="border-b border-nexus-border bg-nexus-panel/60 text-left text-[10px] uppercase tracking-widest text-nexus-muted">
              <th className="px-3 py-2">Instrument</th>
              <th className="px-3 py-2 text-right">Bid</th>
              <th className="px-3 py-2 text-right">Ask</th>
              <th className="px-3 py-2 text-right">Spread</th>
              <th className="px-3 py-2 text-right">M5 Chg</th>
              <th className="px-3 py-2">Trend (M5)</th>
              <th className="px-3 py-2 text-right">AI Signal</th>
              <th className="px-3 py-2 text-right">Accuracy</th>
              <th className="px-3 py-2">Source</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ inst, sym, bid, ask, spread, st, dir, acc, q }) => {
              const chg = st?.changePct ?? null;
              return (
                <tr
                  key={inst.id}
                  className="border-b border-nexus-border/50 last:border-0 hover:bg-nexus-panel/40"
                >
                  <td className="px-3 py-2.5">
                    <div className="font-mono font-semibold text-nexus-text">{sym}</div>
                    <div className="text-[10px] uppercase tracking-widest text-nexus-muted">
                      {inst.category}
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-bull">
                    {bid != null ? bid.toFixed(sym.includes("JPY") ? 3 : 5) : "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-bear">
                    {ask != null ? ask.toFixed(sym.includes("JPY") ? 3 : 5) : "—"}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-nexus-muted">
                    {spread != null ? spread.toFixed(5) : "—"}
                  </td>
                  <td
                    className={`px-3 py-2.5 text-right font-mono ${
                      chg == null ? "text-nexus-muted" : chg >= 0 ? "text-bull" : "text-bear"
                    }`}
                  >
                    {chg != null ? `${chg >= 0 ? "+" : ""}${chg.toFixed(2)}%` : "—"}
                  </td>
                  <td className="px-3 py-2.5">
                    <Sparkline data={st?.spark ?? []} positive={(chg ?? 0) >= 0} />
                  </td>
                  <td className={`px-3 py-2.5 text-right font-mono font-semibold ${dir.cls}`}>
                    {dir.label}
                    {dir.conf != null && (
                      <span className="ml-1 text-[10px] font-normal text-nexus-muted">
                        {dir.conf}%
                      </span>
                    )}
                  </td>
                  <td className="px-3 py-2.5 text-right font-mono text-nexus-muted">
                    {acc?.accuracy != null ? (
                      <span className={acc.accuracy >= 0.55 ? "text-bull" : "text-bear"}>
                        {(acc.accuracy * 100).toFixed(0)}%
                        <span className="ml-1 text-[10px]">n={acc.evaluated}</span>
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="px-3 py-2.5">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] uppercase tracking-widest ${
                        q?.source === "mt5"
                          ? "bg-bull/10 text-bull"
                          : "bg-nexus-border/60 text-nexus-muted"
                      }`}
                    >
                      {q?.source ?? "—"}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="text-xs text-nexus-muted">
        Quotes stream live from the MT5 bridge (broker feed) with Twelve Data as
        reference. M5 change and trend cover the latest {SPARK_BARS} stored candles.
        AI Signal and Accuracy reflect the latest stored prediction and its
        evaluated hit-rate — not a guarantee of future performance.
      </p>
    </div>
  );
}
