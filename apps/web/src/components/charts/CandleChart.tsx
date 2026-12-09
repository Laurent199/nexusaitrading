"use client";

import { useEffect, useRef } from "react";
import type { Candle } from "@/types";

/** Minimal SVG candlestick renderer — replace with a charting library later. */
export default function CandleChart({ candles }: { candles: Candle[] }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = ref.current;
    if (!el || candles.length === 0) return;

    const W = el.clientWidth || 800;
    const H = 320;
    const pad = 8;
    const highs = candles.map((c) => Number(c.high));
    const lows = candles.map((c) => Number(c.low));
    const max = Math.max(...highs);
    const min = Math.min(...lows);
    const range = max - min || 1;
    const step = (W - pad * 2) / candles.length;
    const bodyW = Math.max(1, step * 0.6);

    const y = (p: number) => pad + (1 - (p - min) / range) * (H - pad * 2);

    const parts: string[] = [];
    candles.forEach((c, i) => {
      const x = pad + i * step + step / 2;
      const o = Number(c.open);
      const cl = Number(c.close);
      const up = cl >= o;
      const color = up ? "#16a36a" : "#dc5353";
      const top = y(Math.max(o, cl));
      const h = Math.max(1, Math.abs(y(o) - y(cl)));
      parts.push(
        `<line x1="${x}" y1="${y(Number(c.high))}" x2="${x}" y2="${y(Number(c.low))}" stroke="${color}" stroke-width="1"/>`,
        `<rect x="${x - bodyW / 2}" y="${top}" width="${bodyW}" height="${h}" fill="${color}"/>`,
      );
    });

    el.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">${parts.join("")}</svg>`;
  }, [candles]);

  if (candles.length === 0) {
    return (
      <div className="flex h-80 items-center justify-center rounded border border-nexus-border bg-nexus-panel text-sm text-nexus-muted">
        No candle data — connect a market data source (Sprint 2)
      </div>
    );
  }

  return <div ref={ref} className="rounded border border-nexus-border bg-nexus-panel" />;
}
