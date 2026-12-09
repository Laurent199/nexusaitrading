"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import type { TradingAccount } from "@/types";

interface Order {
  id: string;
  side: string;
  volume: number;
  order_type: string;
  status: string;
  created_at: string;
}

export default function TradingClient() {
  const [accounts, setAccounts] = useState<TradingAccount[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [authed, setAuthed] = useState(false);

  const load = useCallback(() => {
    if (!getToken()) return;
    setAuthed(true);
    api<TradingAccount[]>("/accounts")
      .then(setAccounts)
      .catch((e) => setError(e.message));
    api<Order[]>("/trading/orders")
      .then(setOrders)
      .catch(() => {});
  }, []);

  useEffect(load, [load]);

  if (!authed) {
    return (
      <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
        <a href="/login" className="text-nexus-text underline">Sign in</a> to manage trading
        accounts and automation.
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Trading
        </h1>
        <button
          onClick={async () => {
            await api("/trading/kill-switch", { method: "POST" }).catch(() => {});
            load();
          }}
          className="rounded border border-bear/50 px-3 py-1 text-xs font-semibold text-bear hover:bg-bear/10"
        >
          KILL SWITCH
        </button>
      </div>

      {error && <p className="text-sm text-bear">{error}</p>}

      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Connected Accounts
        </div>
        {accounts.length === 0 ? (
          <p className="text-sm text-nexus-muted">
            No accounts connected. Account authorization and the MT5 execution
            bridge arrive in Sprint 5. Automated trading stays disabled until then.
          </p>
        ) : (
          <ul className="space-y-2 text-sm">
            {accounts.map((a) => (
              <li key={a.id} className="flex items-center justify-between rounded border border-nexus-border px-3 py-2">
                <span className="font-mono">
                  {a.platform.toUpperCase()} · {a.broker_name ?? "—"} · {a.environment}
                </span>
                <span className="text-xs text-nexus-muted">{a.connection_status}</span>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Order History
        </div>
        {orders.length === 0 ? (
          <p className="text-sm text-nexus-muted">No orders yet.</p>
        ) : (
          <ul className="space-y-1 font-mono text-xs">
            {orders.map((o) => (
              <li key={o.id} className="flex justify-between border-b border-nexus-border/50 py-1">
                <span className={o.side === "BUY" ? "text-bull" : "text-bear"}>
                  {o.side} {o.volume}
                </span>
                <span className="text-nexus-muted">{o.status}</span>
                <span className="text-nexus-muted">{new Date(o.created_at).toLocaleString()}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
