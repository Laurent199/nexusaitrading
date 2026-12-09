"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import CandleChart from "@/components/charts/CandleChart";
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

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

interface AssistantReply {
  reply: string;
  provider: string | null;
  model: string | null;
}

interface PerfRow {
  symbol: string;
  timeframe: string;
  evaluated: number;
  accuracy: number | null;
}

const TIMEFRAMES = ["M5", "H1"];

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
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [now, setNow] = useState(() => Date.now());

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
    setLoading(true);
    setError(null);
    const sym = symbol.replace("/", "");
    Promise.all([
      api<Analysis>(`/analysis/${sym}?timeframe=${timeframe}`).catch((e) => {
        throw e;
      }),
      api<Candle[]>(`/markets/${sym}/candles?timeframe=${timeframe}&limit=300`).catch(
        () => [] as Candle[],
      ),
      api<HistoryRow[]>(`/signals/history?symbol=${encodeURIComponent(symbol)}&limit=20`).catch(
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

  async function sendMessage() {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    setSending(true);
    setMessages((m) => [...m, { role: "user", content: text }]);
    try {
      const res = await api<AssistantReply>("/assistant/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, symbol, timeframe }),
      });
      setMessages((m) => [...m, { role: "assistant", content: res.reply }]);
    } catch (e) {
      setMessages((m) => [
        ...m,
        { role: "assistant", content: e instanceof Error ? e.message : "Request failed" },
      ]);
    } finally {
      setSending(false);
    }
  }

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

  const digits = symbol.includes("JPY") ? 3 : symbol.includes("XAU") ? 2 : 5;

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
            onChange={(e) => setSymbol(e.target.value)}
            className="rounded border border-nexus-border bg-nexus-panel px-2 py-1 font-mono text-sm text-nexus-text"
          >
            {instruments.map((i) => (
              <option key={i.id} value={i.symbol}>
                {i.symbol}
              </option>
            ))}
            {instruments.length === 0 && <option value={symbol}>{symbol}</option>}
          </select>
          <div className="flex rounded border border-nexus-border">
            {TIMEFRAMES.map((tf) => (
              <button
                key={tf}
                onClick={() => setTimeframe(tf)}
                className={`px-3 py-1 font-mono text-xs ${
                  timeframe === tf
                    ? "bg-nexus-border/60 text-nexus-text"
                    : "text-nexus-muted hover:text-nexus-text"
                }`}
              >
                {tf}
              </button>
            ))}
          </div>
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

          {/* Chart */}
          <div>
            <div className="mb-1 text-[10px] uppercase tracking-widest text-nexus-muted">
              {data.symbol} {data.timeframe} candles
            </div>
            <CandleChart candles={candles} />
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

          {/* Assistant */}
          <div className="rounded border border-nexus-border bg-nexus-panel p-4">
            <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
              Market Assistant — {symbol} {timeframe}
            </div>
            <div className="max-h-80 space-y-3 overflow-y-auto">
              {messages.length === 0 && (
                <p className="text-sm text-nexus-muted">
                  Ask about market structure, indicators, or the stored signal. The
                  assistant only reasons over stored candles and signals.
                </p>
              )}
              {messages.map((m, i) => (
                <div
                  key={i}
                  className={`rounded px-3 py-2 text-sm ${
                    m.role === "user"
                      ? "ml-8 bg-nexus-border/40 text-nexus-text"
                      : "mr-8 bg-nexus-panel text-nexus-text"
                  }`}
                >
                  <div className="mb-1 text-[10px] uppercase tracking-widest text-nexus-muted">
                    {m.role === "user" ? "You" : "Assistant"}
                  </div>
                  <div className="whitespace-pre-wrap">{m.content}</div>
                </div>
              ))}
              {sending && <p className="text-sm text-nexus-muted">Assistant is thinking…</p>}
            </div>
            <div className="mt-3 flex gap-2">
              <input
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && sendMessage()}
                placeholder="e.g. Is this a trend or range? What invalidates the signal?"
                className="flex-1 rounded border border-nexus-border bg-nexus-panel px-3 py-2 text-sm text-nexus-text placeholder:text-nexus-muted focus:outline-none"
              />
              <button
                onClick={sendMessage}
                disabled={sending || !input.trim()}
                className="rounded border border-nexus-border bg-nexus-panel px-4 py-2 text-sm text-nexus-text hover:border-bull disabled:opacity-50"
              >
                Send
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
