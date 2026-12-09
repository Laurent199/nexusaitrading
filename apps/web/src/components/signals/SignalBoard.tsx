"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useWsChannel } from "@/lib/ws";
import type { Signal } from "@/types";

function directionClass(dir: string) {
  if (dir === "BUY") return "text-bull";
  if (dir === "SELL") return "text-bear";
  return "text-warn";
}

export default function SignalBoard() {
  const [signals, setSignals] = useState<Signal[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(false);
  const wsSignals = useWsChannel<Signal[]>("signals");

  useEffect(() => {
    api<Signal[]>("/signals?limit=50")
      .then(setSignals)
      .catch((e) => setError(e.message));
  }, []);

  useEffect(() => {
    if (wsSignals && Array.isArray(wsSignals)) {
      setSignals(wsSignals);
      setLive(true);
    }
  }, [wsSignals]);

  if (error) return <p className="text-sm text-bear">{error}</p>;

  return (
    <div>
      {live && (
        <div className="mb-1 flex items-center gap-1.5 text-[10px] uppercase tracking-widest text-bull">
          <span className="inline-block h-1.5 w-1.5 animate-pulse rounded-full bg-bull" />
          Live
        </div>
      )}
      {signals.length === 0 ? (
        <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
          No active signals right now. The predictor writes a new prediction
          roughly every minute per trained model.
        </div>
      ) : (
        <div className="overflow-x-auto rounded border border-nexus-border">
          <table className="w-full text-left text-sm">
            <thead className="bg-nexus-panel text-[10px] uppercase tracking-widest text-nexus-muted">
              <tr>
                <th className="px-3 py-2">Instrument</th>
                <th className="px-3 py-2">TF</th>
                <th className="px-3 py-2">Direction</th>
                <th className="px-3 py-2">P(up)</th>
                <th className="px-3 py-2">Entry</th>
                <th className="px-3 py-2">SL</th>
                <th className="px-3 py-2">TP</th>
                <th className="px-3 py-2">Target</th>
              </tr>
            </thead>
            <tbody>
              {signals.map((s) => (
                <tr key={s.id} className="border-t border-nexus-border bg-nexus-bg/50">
                  <td className="px-3 py-2 font-mono">{s.symbol ?? s.instrument_id.slice(0, 8)}</td>
                  <td className="px-3 py-2">{s.timeframe}</td>
                  <td className={`px-3 py-2 font-semibold ${directionClass(s.direction)}`}>{s.direction}</td>
                  <td className="px-3 py-2 font-mono">{s.probability_up?.toFixed(2) ?? "—"}</td>
                  <td className="px-3 py-2 font-mono">{s.entry_reference ?? "—"}</td>
                  <td className="px-3 py-2 font-mono text-bear">{s.stop_loss ?? "—"}</td>
                  <td className="px-3 py-2 font-mono text-bull">{s.take_profit ?? "—"}</td>
                  <td className="px-3 py-2 text-xs text-nexus-muted">
                    {new Date(s.target_time).toLocaleTimeString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
