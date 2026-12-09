"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Signal } from "@/types";

interface Analysis {
  symbol: string;
  timeframe: string;
  direction: string;
  summary: string;
  indicators: Record<string, unknown>;
  signal: Signal | null;
}

export default function AnalysisClient() {
  const params = useSearchParams();
  const symbol = params.get("symbol") ?? "EUR/USD";
  const [data, setData] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Analysis>(`/analysis/${encodeURIComponent(symbol)}?timeframe=M5`)
      .then(setData)
      .catch((e) => setError(e.message));
  }, [symbol]);

  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return <p className="text-sm text-nexus-muted">Loading analysis…</p>;

  return (
    <div className="space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
        Analysis — {data.symbol} {data.timeframe}
      </h1>
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Direction</div>
          <div
            className={`mt-1 text-2xl font-bold ${
              data.direction === "BUY"
                ? "text-bull"
                : data.direction === "SELL"
                  ? "text-bear"
                  : "text-warn"
            }`}
          >
            {data.direction}
          </div>
          <p className="mt-3 text-sm text-nexus-muted">{data.summary}</p>
        </div>
        <div className="rounded border border-nexus-border bg-nexus-panel p-4 lg:col-span-2">
          <div className="mb-2 text-[10px] uppercase tracking-widest text-nexus-muted">
            Technical Indicators
          </div>
          {Object.keys(data.indicators).length === 0 ? (
            <p className="text-sm text-nexus-muted">
              Indicator calculations land with the AI engine in Sprint 3.
            </p>
          ) : (
            <pre className="font-mono text-xs text-nexus-text">
              {JSON.stringify(data.indicators, null, 2)}
            </pre>
          )}
        </div>
      </div>
    </div>
  );
}
