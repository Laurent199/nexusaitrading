"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useWsChannel } from "@/lib/ws";
import type { Quote } from "@/types";

const SYMBOLS = ["EUR/USD", "GBP/USD", "XAU/USD"];

export default function MarketBrowser() {
  const [quotes, setQuotes] = useState<Record<string, Quote>>({});
  const [loading, setLoading] = useState(true);
  const [live, setLive] = useState(false);
  const wsQuotes = useWsChannel<Quote[]>("markets");

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const results = await Promise.all(
          SYMBOLS.map((s) => api<Quote>(`/markets/${s.replace("/", "")}/quote`).catch(() => null)),
        );
        if (cancelled) return;
        const map: Record<string, Quote> = {};
        results.forEach((q, i) => {
          if (q) map[q.symbol] = q;
        });
        setQuotes(map);
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    load();
    const id = setInterval(load, 15000); // slow fallback poll; WS is primary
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

  if (loading) return <p className="text-sm text-nexus-muted">Loading quotes…</p>;

  return (
    <div>
      {live && (
        <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-bull">
          <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-bull" />
          Live
        </div>
      )}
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
                  </div>
                </>
              ) : (
                <div className="mt-2 text-xs text-warn">No live quote</div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
