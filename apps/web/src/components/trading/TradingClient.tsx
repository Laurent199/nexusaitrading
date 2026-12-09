"use client";

import { useCallback, useEffect, useState } from "react";
import { api, getToken } from "@/lib/api";
import type { TradingAccount } from "@/types";

interface Order {
  id: string;
  symbol: string | null;
  side: string;
  volume: number;
  order_type: string;
  status: string;
  created_at: string;
}

interface Position {
  ticket: number;
  symbol: string;
  type: string;
  volume: number;
  price_open: number;
  price_current: number;
  profit: number;
}

const STATUS_COLOR: Record<string, string> = {
  filled: "text-bull",
  closed: "text-nexus-muted",
  rejected: "text-bear",
  pending: "text-amber",
  submitted: "text-amber",
};

export default function TradingClient() {
  const [accounts, setAccounts] = useState<TradingAccount[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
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
    api<{ positions: Position[] }>("/trading/positions")
      .then((d) => setPositions(d.positions))
      .catch(() => {});
  }, []);

  useEffect(load, [load]);
  useEffect(() => {
    if (!authed) return;
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [authed, load]);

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
        <div className="mb-3 flex items-center justify-between">
          <span className="text-[10px] uppercase tracking-widest text-nexus-muted">
            Open Positions
          </span>
          <span className="text-[10px] text-nexus-muted">{positions.length} live</span>
        </div>
        {positions.length === 0 ? (
          <p className="text-sm text-nexus-muted">No open positions at the broker.</p>
        ) : (
          <table className="w-full font-mono text-xs">
            <thead>
              <tr className="text-left text-nexus-muted">
                <th className="pb-2">Symbol</th>
                <th className="pb-2">Side</th>
                <th className="pb-2 text-right">Vol</th>
                <th className="pb-2 text-right">Open</th>
                <th className="pb-2 text-right">Now</th>
                <th className="pb-2 text-right">P/L</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody>
              {positions.map((p) => (
                <tr key={p.ticket} className="border-t border-nexus-border/50">
                  <td className="py-1.5">{p.symbol}</td>
                  <td className={p.type === "BUY" ? "text-bull" : "text-bear"}>{p.type}</td>
                  <td className="py-1.5 text-right">{p.volume}</td>
                  <td className="py-1.5 text-right">{p.price_open}</td>
                  <td className="py-1.5 text-right">{p.price_current}</td>
                  <td className={`py-1.5 text-right ${p.profit >= 0 ? "text-bull" : "text-bear"}`}>
                    {p.profit.toFixed(2)}
                  </td>
                  <td className="py-1.5 text-right">
                    <button
                      onClick={async () => {
                        await api(`/trading/close-position/${p.ticket}`, { method: "POST" }).catch(() => {});
                        load();
                      }}
                      className="rounded border border-nexus-border px-2 py-0.5 text-[10px] text-nexus-muted hover:text-bear"
                    >
                      CLOSE
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Connected Accounts
        </div>
        {accounts.length === 0 ? (
          <p className="text-sm text-nexus-muted">
            No accounts connected. Connect an MT5 account to enable automated execution.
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
          <table className="w-full font-mono text-xs">
            <thead>
              <tr className="text-left text-nexus-muted">
                <th className="pb-2">Time</th>
                <th className="pb-2">Symbol</th>
                <th className="pb-2">Side</th>
                <th className="pb-2 text-right">Vol</th>
                <th className="pb-2 text-right">Status</th>
                <th className="pb-2" />
              </tr>
            </thead>
            <tbody>
              {orders.map((o) => (
                <tr key={o.id} className="border-t border-nexus-border/50">
                  <td className="py-1.5 text-nexus-muted">
                    {new Date(o.created_at).toLocaleString()}
                  </td>
                  <td>{o.symbol ?? "—"}</td>
                  <td className={o.side === "BUY" ? "text-bull" : "text-bear"}>{o.side}</td>
                  <td className="py-1.5 text-right">{o.volume}</td>
                  <td className={`py-1.5 text-right ${STATUS_COLOR[o.status] ?? ""}`}>
                    {o.status}
                  </td>
                  <td className="py-1.5 text-right">
                    {o.status === "filled" && (
                      <button
                        onClick={async () => {
                          await api(`/trading/close/${o.id}`, { method: "POST" }).catch(() => {});
                          load();
                        }}
                        className="rounded border border-nexus-border px-2 py-0.5 text-[10px] text-nexus-muted hover:text-bear"
                      >
                        CLOSE
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
