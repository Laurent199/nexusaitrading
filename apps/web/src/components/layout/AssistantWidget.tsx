"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import Markdown from "@/components/Markdown";
import type { Instrument } from "@/types";

interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

interface AssistantReply {
  reply: string;
  provider: string | null;
  model: string | null;
}

export default function AssistantWidget() {
  const [open, setOpen] = useState(false);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [symbol, setSymbol] = useState("EUR/USD");
  const [timeframe, setTimeframe] = useState("M5");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<Instrument[]>("/markets")
      .then((inst) => {
        const enabled = inst.filter((i) => i.enabled);
        setInstruments(enabled);
        if (enabled.length && !enabled.some((i) => i.symbol === symbol)) {
          setSymbol(enabled[0].symbol);
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, sending, open]);

  async function send() {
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

  return (
    <>
      {/* Floating toggle */}
      <button
        onClick={() => setOpen((o) => !o)}
        className="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] right-3 z-30 flex h-12 w-12 min-h-11 min-w-11 items-center justify-center rounded-full border border-bull/40 bg-nexus-panel text-lg text-bull shadow-lg shadow-black/40 transition hover:border-bull md:bottom-4 md:right-4"
        title="Market Assistant"
        aria-label="Market Assistant"
      >
        {open ? "×" : "✦"}
      </button>

      {open && (
        <div className="fixed bottom-[calc(9rem+env(safe-area-inset-bottom))] right-3 z-30 flex h-[min(60dvh,480px)] w-[min(380px,calc(100vw-1.5rem))] flex-col rounded-lg border border-nexus-border bg-nexus-panel shadow-2xl shadow-black/60 md:bottom-20 md:right-4 md:h-[480px] md:w-[380px]">
          {/* Header */}
          <div className="flex items-center justify-between border-b border-nexus-border px-3 py-2">
            <div className="text-[10px] font-semibold uppercase tracking-widest text-nexus-muted">
              Market Assistant
            </div>
            <div className="flex items-center gap-1.5">
              <select
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
                className="rounded border border-nexus-border bg-nexus-bg px-1.5 py-0.5 font-mono text-[11px] text-nexus-text"
              >
                {instruments.map((i) => (
                  <option key={i.id} value={i.symbol}>
                    {i.symbol}
                  </option>
                ))}
              </select>
              <select
                value={timeframe}
                onChange={(e) => setTimeframe(e.target.value)}
                className="rounded border border-nexus-border bg-nexus-bg px-1.5 py-0.5 font-mono text-[11px] text-nexus-text"
              >
                <option value="M5">M5</option>
                <option value="H1">H1</option>
              </select>
            </div>
          </div>

          {/* Messages */}
          <div className="flex-1 space-y-2 overflow-y-auto p-3">
            {messages.length === 0 && (
              <p className="text-xs text-nexus-muted">
                Ask about {symbol} {timeframe} — structure, indicators, or the stored
                signal. Answers are grounded in stored candles and predictions only.
              </p>
            )}
            {messages.map((m, i) => (
              <div
                key={i}
                className={`rounded px-2.5 py-1.5 text-xs ${
                  m.role === "user"
                    ? "ml-6 bg-nexus-border/50 text-nexus-text"
                    : "mr-6 bg-nexus-border/20 text-nexus-text"
                }`}
              >
                <div className="mb-0.5 text-[9px] uppercase tracking-widest text-nexus-muted">
                  {m.role === "user" ? "You" : "Assistant"}
                </div>
                {m.role === "assistant" ? (
                  <Markdown content={m.content} />
                ) : (
                  <div className="whitespace-pre-wrap">{m.content}</div>
                )}
              </div>
            ))}
            {sending && <p className="text-xs text-nexus-muted">Assistant is thinking…</p>}
            <div ref={bottomRef} />
          </div>

          {/* Input */}
          <div className="flex gap-2 border-t border-nexus-border p-2">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && send()}
              placeholder={`Ask about ${symbol}…`}
              className="flex-1 rounded border border-nexus-border bg-nexus-bg px-2 py-1.5 text-xs text-nexus-text placeholder:text-nexus-muted focus:outline-none"
            />
            <button
              onClick={send}
              disabled={sending || !input.trim()}
              className="rounded border border-nexus-border bg-nexus-bg px-3 py-1.5 text-xs text-nexus-text hover:border-bull disabled:opacity-50"
            >
              Send
            </button>
          </div>
        </div>
      )}
    </>
  );
}
