"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Quote } from "@/types";

const SYMBOLS = ["EUR/USD", "GBP/USD", "XAU/USD"];

export default function MarketBrowser() {
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const results = await Promise.all(
          SYMBOLS.map((s) => api<Quote>(`/markets/${encodeURIComponent(s)}/quote`).catch(() => null)),
        );
        if (cancelled) return;
        const map: Record<string, Quote> = {};
        results.forEach((q, i) => {
          if (q) map[SYMBOLS[i]] = q;
        });
        setQuotes(map);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    const id = setInterval(load, 5000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  if (loading) return <p className="text-sm text-nexus-muted">Loading quotes…</p>;

  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {SYMBOLS.map((sym) => {
        const q = quotes[sym];
        return (
          <div key={sym} className="rounded border border-nexus-border bg-nexus-panel p-4">
            <div className="font-mono text-sm font-semibold text-nexus-text">{sym}</div>
            {q?.bid != null ? (
              <>
                <div className="mt-2 font-mono text-lg text-bull">
                  {Number(q.bid).toFixed(5)}
                </div>
                <div className="font-mono text-sm text-bear">
                  {q.ask != null ? Number(q.ask).toFixed(5) : "—"}
                </div>
                <div className="mt-2 text-[10px] uppercase tracking-widest text-nexus-muted">
                  src: {q.source}
                  {q.timestamp ? ` · ${new Date(q.timestamp).toLocaleTimeString()}` : ""}
                </div>
              </>
            ) : (
              <div className="mt-2 text-xs text-warn">No live quote — awaiting MT5 bridge (Sprint 2)</div>
            )}
          </div>
        );
      })}
    </div>
  );
}
