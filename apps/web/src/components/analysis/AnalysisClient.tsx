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

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

interface AssistantReply {
  reply: string;
  provider: string | null;
  model: string | null;
}

export default function AnalysisClient() {
  const params = useSearchParams();
  const symbol = params.get("symbol") ?? "EUR/USD";
  const [data, setData] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);

  useEffect(() => {
    api<Analysis>(`/analysis/${symbol.replace("/", "")}?timeframe=M5`)
      .then(setData)
      .catch((e) => setError(e.message));
  }, [symbol]);

  async function sendMessage() {
    const text = input.trim();
    if (!text || sending) return;
    setInput("");
    setSending(true);
    setMessages((m) => [...m, { role: "user", content: text }]);
    try {
      const res = await api<AssistantReply>("/assistant/chat", {
        method: "POST",
        body: JSON.stringify({ message: text, symbol, timeframe: "M5" }),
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

      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Market Assistant — {symbol} M5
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
          {sending && (
            <p className="text-sm text-nexus-muted">Assistant is thinking…</p>
          )}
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
    </div>
  );
}
