"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Signal } from "@/types";

function directionClass(dir: string) {
  if (dir === "BUY") return "text-bull";
  if (dir === "SELL") return "text-bear";
  return "text-warn";
}

export default function SignalBoard() {
  const [signals, setSignals] = useState<Signal[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<Signal[]>("/signals?limit=50")
      .then(setSignals)
      .catch((e) => setError(e.message));
  }, []);

  if (error) return <p className="text-sm text-bear">{error}</p>;

  if (signals.length === 0) {
    return (
      <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
        No signals yet. The AI engine (Sprint 3) will publish predictions here
        once trained and validated.
      </div>
    );
  }

  return (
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
            <th className="px-3 py-2">Generated</th>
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
                {new Date(s.generated_at).toLocaleString()}
              </td>
              <td className="px-3 py-2 text-xs text-nexus-muted">
                {new Date(s.target_time).toLocaleString()}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
