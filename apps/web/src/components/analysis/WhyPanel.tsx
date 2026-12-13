"use client";

import { useEffect } from "react";
import type { HistoryRow } from "./whyTypes";
import type { IndicatorSnapshot } from "@/components/charts/indicators";

function fmt(n: number | null | undefined, digits = 5): string {
  return n != null && Number.isFinite(n) ? n.toFixed(digits) : "—";
}

function Bullet({ ok, text }: { ok: boolean | null; text: string }) {
  return (
    <li className="flex items-start gap-2 text-xs leading-5">
      <span className={`mt-0.5 ${ok == null ? "text-nexus-muted" : ok ? "text-bull" : "text-bear"}`}>
        {ok == null ? "•" : ok ? "✓" : "✗"}
      </span>
      <span className="text-nexus-text/90">{text}</span>
    </li>
  );
}

/** Slide-out panel explaining why the AI fired a given signal. */
export default function WhyPanel({
  row,
  snap,
  digits,
  onClose,
}: {
  row: HistoryRow | null;
  snap: IndicatorSnapshot | null;
  digits: number;
  onClose: () => void;
}) {
  useEffect(() => {
    if (!row) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [row, onClose]);

  if (!row) return null;
  const s = row.signal;
  const conf =
    s.direction === "BUY"
      ? s.probability_up
      : s.direction === "SELL"
        ? s.probability_down
        : null;
  const r = row.result;

  // tactic bullets derived from the indicator snapshot at signal time
  const bullets: { ok: boolean | null; text: string }[] = [];
  if (snap?.rsi != null) {
    const zone =
      snap.rsi <= 30 ? "oversold" : snap.rsi >= 70 ? "overbought" : snap.rsi < 45 ? "bearish-leaning" : snap.rsi > 55 ? "bullish-leaning" : "neutral";
    bullets.push({
      ok: s.direction === "BUY" ? snap.rsi <= 45 : s.direction === "SELL" ? snap.rsi >= 55 : null,
      text: `RSI-14 at ${snap.rsi.toFixed(1)} — ${zone} zone`,
    });
  }
  if (snap?.bbPosition != null) {
    const pos = snap.bbPosition;
    const where = pos < 0.2 ? "lower Bollinger Band" : pos > 0.8 ? "upper Bollinger Band" : "inside Bollinger Bands";
    bullets.push({
      ok: s.direction === "BUY" ? pos < 0.5 : s.direction === "SELL" ? pos > 0.5 : null,
      text: `Price at ${(pos * 100).toFixed(0)}% of Bollinger range — ${where}`,
    });
  }
  if (snap?.emaStack) {
    bullets.push({
      ok: s.direction === "BUY" ? snap.emaStack === "bullish" : s.direction === "SELL" ? snap.emaStack === "bearish" : null,
      text: `EMA stack ${snap.emaStack} (20 ${snap.ema20 != null && snap.ema50 != null ? (snap.ema20 > snap.ema50 ? ">" : "<") : ""} 50${snap.ema200 != null ? `, 50 ${snap.ema50! > snap.ema200 ? ">" : "<"} 200` : ""})`,
    });
  }
  if (snap?.aboveEma20 != null && snap?.aboveEma50 != null) {
    bullets.push({
      ok: s.direction === "BUY" ? snap.aboveEma20 && snap.aboveEma50 : s.direction === "SELL" ? !snap.aboveEma20 && !snap.aboveEma50 : null,
      text: `Close ${snap.aboveEma20 && snap.aboveEma50 ? "above" : snap.aboveEma20 || snap.aboveEma50 ? "mixed vs" : "below"} EMA-20/50`,
    });
  }
  if (s.stop_loss != null && s.take_profit != null && s.entry_reference != null) {
    const risk = Math.abs(s.entry_reference - s.stop_loss);
    const reward = Math.abs(s.take_profit - s.entry_reference);
    bullets.push({ ok: null, text: `Risk plan: entry ${fmt(s.entry_reference, digits)}, stop ${fmt(s.stop_loss, digits)}, target ${fmt(s.take_profit, digits)} — R:R ${(reward / (risk || 1)).toFixed(2)}` });
  }

  return (
    <div className="fixed inset-0 z-50" role="dialog" aria-modal="true" aria-label="Signal reasoning">
      <div className="absolute inset-0 bg-black/60 backdrop-blur-sm" onClick={onClose} />
      <aside className="auth-slide-right absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-nexus-border bg-nexus-panel shadow-2xl">
        <div className="flex items-center justify-between border-b border-nexus-border px-5 py-4">
          <div>
            <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Why this signal</div>
            <div className="mt-0.5 font-mono text-sm text-nexus-text">
              {s.symbol ?? ""} {s.timeframe} · {new Date(s.generated_at).toLocaleString()}
            </div>
          </div>
          <button
            onClick={onClose}
            className="flex h-9 w-9 items-center justify-center rounded border border-nexus-border text-nexus-muted transition hover:text-nexus-text"
            aria-label="Close panel"
          >
            ✕
          </button>
        </div>

        <div className="scrollbar-none flex-1 overflow-y-auto p-5">
          <div
            className={`text-3xl font-bold ${
              s.direction === "BUY" ? "text-bull" : s.direction === "SELL" ? "text-bear" : "text-warn"
            }`}
          >
            {s.direction}
          </div>
          <div className="mt-1 font-mono text-xs text-nexus-muted">
            {conf != null ? `model confidence ${(conf * 100).toFixed(0)}%` : "no directional probability"}
            {" · "}target {new Date(s.target_time).toLocaleString()}
          </div>

          <div className="mt-4 grid grid-cols-3 gap-2 font-mono text-xs">
            <div className="rounded border border-nexus-border/60 p-2">
              <div className="text-[9px] uppercase text-nexus-muted">Entry</div>
              <div className="text-nexus-text">{fmt(s.entry_reference, digits)}</div>
            </div>
            <div className="rounded border border-nexus-border/60 p-2">
              <div className="text-[9px] uppercase text-nexus-muted">Stop</div>
              <div className="text-bear">{fmt(s.stop_loss, digits)}</div>
            </div>
            <div className="rounded border border-nexus-border/60 p-2">
              <div className="text-[9px] uppercase text-nexus-muted">Target</div>
              <div className="text-bull">{fmt(s.take_profit ?? s.target_price, digits)}</div>
            </div>
          </div>

          {r && (
            <div className="mt-4 rounded border border-nexus-border/60 p-3">
              <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Outcome</div>
              <div className="mt-1 text-sm">
                {r.directional_correct == null ? (
                  <span className="text-nexus-muted">Not yet evaluated</span>
                ) : r.directional_correct ? (
                  <span className="font-semibold text-bull">✓ Correct call</span>
                ) : (
                  <span className="font-semibold text-bear">✗ Wrong call</span>
                )}
                {r.actual_close != null && (
                  <span className="ml-2 font-mono text-xs text-nexus-muted">
                    close {fmt(r.actual_close, digits)}
                  </span>
                )}
              </div>
            </div>
          )}

          <div className="mt-5">
            <div className="mb-2 text-[10px] uppercase tracking-widest text-nexus-muted">
              Tactics the model weighed
            </div>
            {bullets.length === 0 ? (
              <p className="text-xs text-nexus-muted">
                Indicator snapshot unavailable for this candle — not enough history at signal time.
              </p>
            ) : (
              <ul className="space-y-2">
                {bullets.map((b, i) => (
                  <Bullet key={i} ok={b.ok} text={b.text} />
                ))}
              </ul>
            )}
            {snap && (
              <p className="mt-3 font-mono text-[10px] text-nexus-muted">
                close {fmt(snap.close, digits)} · EMA20 {fmt(snap.ema20, digits)} · EMA50 {fmt(snap.ema50, digits)}
                {snap.ema200 != null ? ` · EMA200 ${fmt(snap.ema200, digits)}` : ""}
              </p>
            )}
          </div>
        </div>
      </aside>
    </div>
  );
}
