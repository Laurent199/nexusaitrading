"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { api, getToken, hasToken, subscribeToToken } from "@/lib/api";
import RiskSettingsPanel from "./RiskSettingsPanel";

interface TradingAccount {
  id: string;
  platform: string;
  broker_name: string | null;
  account_reference: string | null;
  environment: string;
  connection_status: string;
  hosting_mode: "self-hosted" | "hosted";
  provisioning_status: string;
  provisioning_error: string | null;
  created_at: string;
}

type BrokerPlatform = "mt4" | "mt5" | "ctrader" | "ibkr" | "ftmo";
type HostingMode = "self-hosted" | "hosted";

const PLATFORM_HINT: Record<BrokerPlatform, string> = {
  mt5: "Recommended — choose NEXUS Cloud VPS for no local terminal, or My own PC/VPS agent to keep credentials and execution on infrastructure you control.",
  mt4: "MT4 uses an Expert Advisor pull model: attach NexusExecutor.mq4 to a chart, allow WebRequest for the NEXUS API, and enter the account bridge token.",
  ctrader: "cTrader uses the Open API bridge: run integrations/ctrader/bridge.py with your Spotware app credentials and access token, then enter this bridge URL and token.",
  ibkr: "IBKR uses TWS/IB Gateway: enable API access, run integrations/ibkr/bridge.py, then enter the Gateway address and bridge URL/token.",
  ftmo: "FTMO proprietary accounts connect through MetaTrader. Enter the FTMO account login, master password, and broker server.",
};

// Common retail brokers — picking one pre-fills the server field with the
// typical live server name. Server names vary per account (the trailing
// number especially), so the field stays editable and the hint tells the
// user where to find the exact one.
const BROKER_PRESETS: { label: string; broker: string; server: string }[] = [
  { label: "HFM (HF Markets)", broker: "HFM", server: "HFMarketsGlobal-Live20" },
  { label: "Exness", broker: "Exness", server: "Exness-MT5Real" },
  { label: "IC Markets", broker: "IC Markets", server: "ICMarketsSC-MT5-2" },
  { label: "XM", broker: "XM", server: "XMGlobal-MT5 2" },
  { label: "Pepperstone", broker: "Pepperstone", server: "Pepperstone-MT5-Live01" },
  { label: "FTMO", broker: "FTMO", server: "FTMO-Server3" },
  { label: "FxPro", broker: "FxPro", server: "Fxpro.com-MT5-Live04" },
  { label: "Admirals", broker: "Admirals", server: "AdmiralsGroup-MT5-Live" },
  { label: "RoboForex", broker: "RoboForex", server: "RoboForex-MT5" },
  { label: "Vantage", broker: "Vantage", server: "VantageInternational-Live" },
  { label: "Fusion Markets", broker: "Fusion Markets", server: "FusionMarkets-Live" },
  { label: "Eightcap", broker: "Eightcap", server: "Eightcap-Live" },
];

function friendlyProvisioningError(raw: string): string {
  const lower = raw.toLowerCase();
  if (lower.includes("logged into account"))
    return "The terminal logged into a different account number than expected — double-check the login you entered.";
  if (lower.includes("login/server/password") || lower.includes("authoriz") || lower.includes("invalid"))
    return "Login failed — the most common causes are a wrong master password (not the investor/read-only one) or an incorrect server name.";
  if (lower.includes("timeout") || lower.includes("timed out") || lower.includes("healthy"))
    return "The broker server did not respond in time — verify the server name exactly as it appears in your MT5 login window.";
  return raw;
}

interface ExecSettings {
  account_id: string;
  enabled: boolean;
  max_risk_percent: number;
  max_daily_loss_percent: number;
  max_open_positions: number;
  require_confirmation: boolean;
  probability_threshold: number;
}

interface Order {
  id: string;
  symbol: string | null;
  side: string;
  volume: number;
  order_type: string;
  status: string;
  error: string | null;
  created_at: string;
}

interface Position {
  ticket: number | string;
  account_id: string;
  platform: string;
  account_reference: string | null;
  symbol: string;
  type: string;
  volume: number;
  price_open: number;
  price_current: number;
  profit: number;
}

interface Instrument {
  id: string;
  symbol: string;
}

interface AccountInfo {
  login?: number;
  server?: string;
  name?: string;
  currency?: string;
  leverage?: number;
  balance?: number;
  credit?: number;
  equity?: number;
  margin?: number;
  margin_free?: number;
  margin_level?: number;
  profit?: number;
  trade_allowed?: boolean;
  terminal_trade_allowed?: boolean;
  terminal_tradeapi_disabled?: boolean;
}

interface AccountSummary {
  platform: string | null;
  account: AccountInfo | null;
  floating_pnl: number;
  open_positions: number;
  stats: {
    closed_trades: number;
    wins: number;
    losses: number;
    win_rate: number | null;
    gross_profit?: number;
    gross_loss?: number;
    win_profit_percent?: number | null;
    loss_percent?: number | null;
    total_pnl: number;
    today_pnl: number;
  };
  broker_stats: {
    closed_trades: number;
    wins: number;
    losses: number;
    win_rate: number | null;
    gross_profit?: number;
    gross_loss?: number;
    win_profit_percent?: number | null;
    loss_percent?: number | null;
    total_pnl: number;
  } | null;
  bridge_reachable: boolean;
}

const STATUS_COLOR: Record<string, string> = {
  filled: "text-bull",
  closed: "text-nexus-muted",
  rejected: "text-bear",
  pending: "text-amber",
  submitted: "text-amber",
};

const inputCls =
  "w-full rounded border border-nexus-border bg-nexus-bg px-2 py-1.5 font-mono text-xs text-nexus-text outline-none focus:border-nexus-muted";
const labelCls = "text-[10px] uppercase tracking-widest text-nexus-muted";

type TradingTab = "trading" | "account-settings";

function TradingTabs({
  activeTab,
  onChange,
}: {
  activeTab: TradingTab;
  onChange: (tab: TradingTab) => void;
}) {
  return (
    <nav aria-label="Trading sections" className="flex gap-1 border-b border-nexus-border">
      {([
        ["trading", "Trading"],
        ["account-settings", "Account Settings"],
      ] as const).map(([tab, label]) => (
        <button
          key={tab}
          type="button"
          role="tab"
          aria-selected={activeTab === tab}
          onClick={() => onChange(tab)}
          className={`min-h-11 border-b-2 px-4 text-sm transition ${
            activeTab === tab
              ? "border-bull text-nexus-text"
              : "border-transparent text-nexus-muted hover:text-nexus-text"
          }`}
        >
          {label}
        </button>
      ))}
    </nav>
  );
}

export default function TradingClient() {
  const [accounts, setAccounts] = useState<TradingAccount[]>([]);
  const [settings, setSettings] = useState<Record<string, ExecSettings>>({});
  const [orders, setOrders] = useState<Order[]>([]);
  const [positions, setPositions] = useState<Position[]>([]);
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [summary, setSummary] = useState<AccountSummary | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const authed = useSyncExternalStore(subscribeToToken, hasToken, () => false);
  const [activeTab, setActiveTab] = useState<TradingTab>("trading");
  const [settingsAccountId, setSettingsAccountId] = useState("");
  const [autoTradingRunning, setAutoTradingRunning] = useState(false);
  const [autoTradingAvailable, setAutoTradingAvailable] = useState(true);

  // connect form
  const [platform, setPlatform] = useState<BrokerPlatform>("mt5");
  const [hostingMode, setHostingMode] = useState<HostingMode>("hosted");
  const [broker, setBroker] = useState("");
  const [brokerPreset, setBrokerPreset] = useState("");
  const [login, setLogin] = useState("");
  const [server, setServer] = useState("");
  const [password, setPassword] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [accessToken, setAccessToken] = useState("");
  const [bridgeUrl, setBridgeUrl] = useState("");
  const [bridgeToken, setBridgeToken] = useState("");
  const [symbolIds, setSymbolIds] = useState("");
  const [env, setEnv] = useState("demo");

  // Fleet slots cost real infrastructure: hosted mode is live-only.
  useEffect(() => {
    if (env !== "live" && hostingMode === "hosted") setHostingMode("self-hosted");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [env]);

  // manual order form
  const [orderAccount, setOrderAccount] = useState("");
  const [orderSymbol, setOrderSymbol] = useState("");
  const [orderSide, setOrderSide] = useState("BUY");
  const [orderVol, setOrderVol] = useState("0.01");

  const load = useCallback(() => {
    if (!getToken()) return;
    api<TradingAccount[]>("/accounts")
      .then(async (list) => {
        setAccounts(list);
        setSettingsAccountId((current) =>
          list.some((account) => account.id === current) ? current : list[0]?.id ?? "",
        );
        const map: Record<string, ExecSettings> = {};
        await Promise.all(
          list.map((a) =>
            api<ExecSettings>(`/accounts/settings/${a.id}`)
              .then((s) => (map[a.id] = s))
              .catch(() => {}),
          ),
        );
        setSettings(map);
      })
      .catch((e) => setError(e.message));
    api<Order[]>("/trading/orders").then(setOrders).catch(() => {});
    api<{ positions: Position[] }>("/trading/positions")
      .then((d) => setPositions(d.positions))
      .catch(() => {});
    api<AccountSummary>("/trading/summary")
      .then(setSummary)
      .catch(() => {});
    api<Instrument[]>("/markets")
      .then((list) => {
        setInstruments(list);
        if (list.length && !orderSymbol) setOrderSymbol(list[0].symbol);
      })
      .catch(() => {});
  }, [orderSymbol]);

  useEffect(load, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!authed) return;
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [authed, load]);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(null), 4000);
  };

  const isMt5Family = platform === "mt5" || platform === "ftmo";

  const connect = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const credentials: Record<string, string> = {};
    if (platform === "mt4" || platform === "mt5") {
      credentials.account_number = login;
      credentials.server = server;
      credentials.password = password;
    } else if (platform === "ctrader") {
      credentials.ctid_trader_account_id = login;
      credentials.client_id = clientId;
      credentials.client_secret = clientSecret;
      credentials.access_token = accessToken;
      if (symbolIds.trim()) credentials.symbol_ids = symbolIds.trim();
    } else if (platform === "ftmo") {
      credentials.account_number = login;
      credentials.password = password;
      credentials.server = server;
    } else {
      credentials.account_id = login;
      credentials.username = clientId;
      credentials.password = password;
      credentials.server = server;
    }
    if (bridgeUrl.trim()) credentials.bridge_url = bridgeUrl.trim();
    if (bridgeToken.trim()) credentials.bridge_token = bridgeToken.trim();
    Object.keys(credentials).forEach((key) => {
      if (!credentials[key]) delete credentials[key];
    });
    try {
      await api("/accounts/connect", {
        method: "POST",
        body: JSON.stringify({
          platform,
          broker_name: broker || null,
          account_reference: login || null,
          environment: env,
          hosting_mode: isMt5Family ? hostingMode : "self-hosted",
          credentials,
        }),
      });
      setBroker("");
      setLogin("");
      setServer("");
      setPassword("");
      setClientId("");
      setClientSecret("");
      setAccessToken("");
      setBridgeUrl("");
      setBridgeToken("");
      setSymbolIds("");
      flash(
        isMt5Family && hostingMode === "hosted"
          ? `${platform.toUpperCase()} account registered — the hosted VPS fleet is provisioning it now.`
          : `${platform.toUpperCase()} account registered — click VERIFY to confirm its bridge session.`,
      );
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Connect failed");
    }
  };

  const verify = async (id: string, adopt = false) => {
    setError(null);
    try {
      const r = await api<{ balance: number; equity: number; adopted?: boolean }>(
        `/accounts/${id}/verify${adopt ? "?adopt=true" : ""}`,
        { method: "POST" },
      );
      flash(
        r.adopted
          ? "Connected — account reference updated to the terminal's login."
          : `Connected — equity ${r.equity?.toFixed(2)} ${env.toUpperCase()}`,
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Verify failed";
      // Terminal is on a different login — offer to adopt it in one click.
      if (!adopt && msg.includes("logged into account")) {
        if (window.confirm(`${msg}\n\nConnect this account instead?`)) {
          await verify(id, true);
          return;
        }
      }
      setError(msg);
    }
    load();
  };

  const downloadAgentConfig = async () => {
    setError(null);
    try {
      const cfg = await api<Record<string, unknown>>("/accounts/agent-config");
      const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "agent.json";
      a.click();
      URL.revokeObjectURL(url);
      flash("agent.json downloaded — place it next to agent.py and run start_agent.bat");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed");
    }
  };

  const disconnect = async (id: string) => {
    setError(null);
    try {
      await api(`/accounts/${id}`, { method: "DELETE" });
      load();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Remove failed";
      if (msg.includes("order(s)") && window.confirm(`${msg}\n\nDelete the order/trade history too?`)) {
        try {
          await api(`/accounts/${id}?force=true`, { method: "DELETE" });
          load();
          return;
        } catch (err2) {
          setError(err2 instanceof Error ? err2.message : "Remove failed");
          return;
        }
      }
      setError(msg);
    }
  };

  const patchSetting = async (id: string, patch: Partial<ExecSettings>) => {
    try {
      await api(`/accounts/settings/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Settings save failed");
    }
  };

  const placeManual = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const inst = instruments.find((i) => i.symbol === orderSymbol);
    if (!inst || !orderAccount) return;
    try {
      const o = await api<Order>("/trading/execute", {
        method: "POST",
        body: JSON.stringify({
          account_id: orderAccount,
          platform: accounts.find((account) => account.id === orderAccount)?.platform,
          instrument_id: inst.id,
          side: orderSide,
          volume: parseFloat(orderVol),
          order_type: "market",
          manual: true,
        }),
      });
      const rejection = o.error?.trim();
      flash(
        o.status === "rejected" && rejection
          ? `Order rejected: ${rejection.slice(0, 180)}`
          : `Order ${o.status.toUpperCase()} — ${orderSide} ${orderVol} ${orderSymbol}`,
      );
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Order failed");
    }
  };

  const startAutoTrading = async () => {
    setError(null);
    try {
      await api("/trading/auto-trading/start", { method: "POST" });
      setAutoTradingRunning(true);
      flash("Auto trading engine started");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start auto trading");
    }
  };

  const stopAutoTrading = async () => {
    setError(null);
    try {
      await api("/trading/auto-trading/stop", { method: "POST" });
      setAutoTradingRunning(false);
      flash("Auto trading engine stopped");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to stop auto trading");
    }
  };

  const checkAutoTradingStatus = async () => {
    try {
      const status = await api<{ running: boolean }>("/trading/auto-trading/status");
      setAutoTradingRunning(status.running);
      setAutoTradingAvailable(true);
    } catch (err) {
      // API endpoints not deployed yet - disable auto-trading buttons
      setAutoTradingAvailable(false);
    }
  };

  useEffect(() => {
    if (authed) {
      checkAutoTradingStatus();
      const interval = setInterval(checkAutoTradingStatus, 30000);
      return () => clearInterval(interval);
    }
  }, [authed]);

  if (!authed) {
    return (
      <div className="rounded border border-nexus-border bg-nexus-panel p-6 text-sm text-nexus-muted">
        <a href="/login" className="text-nexus-text underline">Sign in</a> to manage trading
        accounts and automation.
      </div>
    );
  }

  if (activeTab === "account-settings") {
    const selectedAccount = accounts.find((account) => account.id === settingsAccountId);
    return (
      <div className="space-y-4">
        <TradingTabs activeTab={activeTab} onChange={setActiveTab} />
        <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-2 text-xs text-nexus-muted">
          <button type="button" onClick={() => setActiveTab("trading")} className="min-h-11 text-nexus-muted hover:text-nexus-text">Trading</button>
          <span aria-hidden="true">/</span>
          <span>Account Settings</span>
          <span aria-hidden="true">/</span>
          <span className="text-nexus-text">Risk Management</span>
        </nav>
        <div className="flex flex-col gap-3 rounded border border-nexus-border bg-nexus-panel p-4 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <h1 className="text-base font-semibold text-nexus-text">Risk Management</h1>
            <p className="mt-1 text-sm text-nexus-muted">Configure limits separately for each connected account.</p>
          </div>
          {accounts.length > 0 && (
            <label className="w-full sm:max-w-sm">
              <span className={`${labelCls} mb-1 block`}>Trading account</span>
              <select
                value={settingsAccountId}
                onChange={(event) => setSettingsAccountId(event.target.value)}
                className={inputCls}
                aria-label="Select trading account for risk settings"
              >
                {accounts.map((account) => (
                  <option key={account.id} value={account.id}>
                    {[account.platform.toUpperCase(), account.broker_name, account.account_reference, account.environment]
                      .filter(Boolean)
                      .join(" · ")}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {selectedAccount ? (
          <RiskSettingsPanel key={selectedAccount.id} account={selectedAccount} />
        ) : (
          <div className="rounded border border-nexus-border bg-nexus-panel p-5 text-sm text-nexus-muted">
            No trading accounts are connected yet. Connect an account in Trading before configuring risk limits.
          </div>
        )}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <TradingTabs activeTab={activeTab} onChange={setActiveTab} />
      <div className="flex items-center justify-between">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">
          Trading
        </h1>
        <div className="flex items-center gap-2">
          {autoTradingAvailable ? (
            autoTradingRunning ? (
              <button
                onClick={stopAutoTrading}
                className="rounded border border-bear/50 px-3 py-1 text-xs font-semibold text-bear hover:bg-bear/10"
              >
                STOP AUTO-TRADING
              </button>
            ) : (
              <button
                onClick={startAutoTrading}
                className="rounded border border-bull/50 px-3 py-1 text-xs font-semibold text-bull hover:bg-bull/10"
              >
                START AUTO-TRADING
              </button>
            )
          ) : (
            <button
              disabled
              className="rounded border border-nexus-border px-3 py-1 text-xs font-semibold text-nexus-muted cursor-not-allowed"
              title="Auto-trading API not deployed yet"
            >
              AUTO-TRADING (Coming Soon)
            </button>
          )}
          <button
            onClick={async () => {
              setError(null);
              try {
                const r = await api<{ closed: { symbol: string }[] }>("/trading/close-all", {
                  method: "POST",
                });
                flash(`Closed ${r.closed.length} position(s)`);
              } catch (err) {
                setError(err instanceof Error ? err.message : "Close all failed");
              }
              load();
            }}
            className="rounded border border-amber/50 px-3 py-1 text-xs font-semibold text-amber hover:bg-amber/10"
          >
            CLOSE ALL
          </button>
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
      </div>

      {error && <p className="text-sm text-bear">{error}</p>}
      {notice && <p className="text-sm text-bull">{notice}</p>}

      {/* MT5 account summary */}
      {summary && (
        <div className="rounded border border-nexus-border bg-nexus-panel p-4">
          <div className="mb-3 flex items-center justify-between">
            <span className="text-[10px] uppercase tracking-widest text-nexus-muted">
              {summary.platform?.toUpperCase() ?? "Broker"} Account {summary.account?.login ? `· ${summary.account.login}` : ""}
            </span>
            <span className="text-[10px] text-nexus-muted">
              {summary.account?.server ?? ""} · {summary.account?.currency ?? ""} ·{" "}
              {summary.account?.trade_allowed === false ||
              summary.account?.terminal_trade_allowed === false ||
              summary.account?.terminal_tradeapi_disabled === true
                ? "trade disabled"
                : "trade allowed"}
            </span>
          </div>
          {!summary.bridge_reachable || !summary.account ? (
            <p className="text-sm text-nexus-muted">
              {summary.platform === "FTMO" ? "FTMO terminal bridge unreachable — account data unavailable." : "MT5 bridge unreachable — account data unavailable."}
            </p>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-8">
                {(
                  [
                    ["Balance", summary.account.balance],
                    ["Equity", summary.account.equity],
                    ["Floating P/L", summary.floating_pnl],
                    ["Margin", summary.account.margin],
                    ["Free Margin", summary.account.margin_free],
                    ["Margin Level", summary.account.margin_level != null ? `${summary.account.margin_level.toFixed(0)}%` : null],
                    ["Total P/L", (summary.broker_stats ?? summary.stats).total_pnl],
                    ["Today P/L", summary.stats.today_pnl],
                  ] as [string, number | string | null | undefined][]
                ).map(([label, value]) => {
                  const num = typeof value === "number" ? value : null;
                  const cls =
                    label.includes("P/L") || label === "Equity"
                      ? num == null
                        ? "text-nexus-text"
                        : num >= 0
                          ? "text-bull"
                          : "text-bear"
                      : "text-nexus-text";
                  return (
                    <div key={label} className="rounded border border-nexus-border/60 bg-nexus-bg px-3 py-2">
                      <div className="text-[9px] uppercase tracking-widest text-nexus-muted">{label}</div>
                      <div className={`mt-0.5 font-mono text-sm ${cls}`}>
                        {typeof value === "string"
                          ? value
                          : value == null
                            ? "—"
                            : label === "Margin Level"
                              ? value
                              : value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="mt-3 flex flex-wrap gap-4 border-t border-nexus-border/50 pt-3 font-mono text-xs text-nexus-muted">
                {(() => {
                  const s = summary.broker_stats ?? summary.stats;
                  return (
                    <>
                      <span>
                        {summary.broker_stats ? "Broker trades" : "Trades"}:{" "}
                        <span className="text-nexus-text">{s.closed_trades}</span>
                      </span>
                      <span>
                        Wins: <span className="text-bull">{s.wins}</span>
                      </span>
                      <span>
                        Losses: <span className="text-bear">{s.losses}</span>
                      </span>
                      <span>
                        Win rate:{" "}
                        <span className="text-nexus-text">
                          {s.win_rate != null ? `${(s.win_rate * 100).toFixed(1)}%` : "—"}
                        </span>
                      </span>
                      <span>
                        Win P/L share:{" "}
                        <span className="text-bull">
                          {s.win_profit_percent != null
                            ? `${s.win_profit_percent.toFixed(1)}% (${summary.account?.currency ?? ""} ${(s.gross_profit ?? 0).toFixed(2)})`
                            : "—"}
                        </span>
                      </span>
                      <span>
                        Loss P/L share:{" "}
                        <span className="text-bear">
                          {s.loss_percent != null
                            ? `${s.loss_percent.toFixed(1)}% (${summary.account?.currency ?? ""} -${(s.gross_loss ?? 0).toFixed(2)})`
                            : "—"}
                        </span>
                      </span>
                      <span>
                        Realized P/L:{" "}
                        <span className={s.total_pnl >= 0 ? "text-bull" : "text-bear"}>
                          {s.total_pnl.toFixed(2)}
                        </span>
                      </span>
                    </>
                  );
                })()}
                <span>
                  Today P/L:{" "}
                  <span className={summary.stats.today_pnl >= 0 ? "text-bull" : "text-bear"}>
                    {summary.stats.today_pnl.toFixed(2)}
                  </span>
                </span>
                <span>
                  Open positions:{" "}
                  <span className="text-nexus-text">{summary.open_positions}</span>
                </span>
                {summary.account.leverage != null && (
                  <span>
                    Leverage: <span className="text-nexus-text">1:{summary.account.leverage}</span>
                  </span>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* Connect account */}
      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Add Trading Account
        </div>
        <form onSubmit={connect} className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <div>
            <label htmlFor="broker-platform" className={labelCls}>Broker / Platform</label>
            <select
              id="broker-platform"
              value={platform}
              onChange={(event) => {
                setPlatform(event.target.value as BrokerPlatform);
                setLogin("");
                setServer("");
                setPassword("");
                setClientId("");
                setClientSecret("");
                setAccessToken("");
                setBridgeUrl("");
                setBridgeToken("");
                setSymbolIds("");
              }}
              className={inputCls}
            >
              <option value="mt5">MetaTrader 5</option>
              <option value="mt4">MetaTrader 4</option>
              <option value="ctrader">cTrader</option>
              <option value="ibkr">Interactive Brokers</option>
              <option value="ftmo">FTMO</option>
            </select>
          </div>
          {isMt5Family && (
            <div>
              <label htmlFor="hosting-mode" className={labelCls}>MT5 hosting</label>
              <select
                id="hosting-mode"
                value={hostingMode}
                onChange={(event) => setHostingMode(event.target.value as HostingMode)}
                className={inputCls}
              >
                <option value="hosted" disabled={env !== "live"}>
                  NEXUS Cloud VPS — no local MT5{env !== "live" ? " (live accounts only)" : ""}
                </option>
                <option value="self-hosted">My own PC/VPS agent</option>
              </select>
              {env !== "live" && (
                <p className="mt-1 text-[10px] text-nexus-muted">
                  Cloud VPS hosting is reserved for live trading accounts — demo accounts use the free self-hosted agent.
                </p>
              )}
            </div>
          )}
          {(platform === "mt4" || platform === "mt5" || platform === "ftmo") && (
            <div>
              <label htmlFor="broker-preset" className={labelCls}>Quick setup — pick your broker</label>
              <select
                id="broker-preset"
                value={brokerPreset}
                onChange={(e) => {
                  setBrokerPreset(e.target.value);
                  const preset = BROKER_PRESETS.find((p) => p.label === e.target.value);
                  if (preset) {
                    setBroker(preset.broker);
                    setServer(preset.server);
                  }
                }}
                className={inputCls}
              >
                <option value="">Choose to auto-fill server…</option>
                {BROKER_PRESETS.map((p) => (
                  <option key={p.label} value={p.label}>{p.label}</option>
                ))}
              </select>
            </div>
          )}
          <div>
            <label htmlFor="broker-name" className={labelCls}>Broker name</label>
            <input id="broker-name" value={broker} onChange={(e) => setBroker(e.target.value)} placeholder="Optional" className={inputCls} />
          </div>
          <div>
            <label htmlFor="broker-account-id" className={labelCls}>
              {platform === "mt4" || platform === "mt5" || platform === "ftmo"
                ? "Login / account number"
                : platform === "ctrader"
                  ? "cTrader account ID (ctID)"
                  : "Account ID"}
            </label>
            <input
              id="broker-account-id"
              value={login}
              onChange={(e) => setLogin(e.target.value)}
              required
              placeholder={platform === "ftmo" ? "FTMO account login" : platform === "ctrader" ? "e.g. 12345678" : "Account identifier"}
              className={inputCls}
            />
          </div>
          {(platform === "mt4" || platform === "mt5" || platform === "ftmo" || platform === "ibkr") && (
            <div>
              <label htmlFor="broker-server" className={labelCls}>{platform === "ibkr" ? "Gateway / Server" : platform === "ftmo" ? "FTMO MetaTrader server" : "Broker server"}</label>
              <input id="broker-server" value={server} onChange={(e) => setServer(e.target.value)} required={platform !== "ibkr"} placeholder={platform === "ibkr" ? "127.0.0.1:7497" : "Broker server name"} className={inputCls} />
              {platform !== "ibkr" && (
                <p className="mt-1 text-[10px] text-nexus-muted">
                  Must match exactly — find it in MT5 under File → Login to Trade Account (server dropdown) or in your broker&apos;s welcome email. Pre-filled values are the common ones but the trailing number often varies per account.
                </p>
              )}
            </div>
          )}
          {(platform === "mt4" || platform === "mt5" || platform === "ftmo" || platform === "ibkr") && (
            <div>
              <label htmlFor="broker-password" className={labelCls}>{platform === "ibkr" ? "Password" : platform === "ftmo" ? "FTMO master password" : "Trading password"}</label>
              <input id="broker-password" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} required className={inputCls} />
            </div>
          )}
          {platform === "ctrader" && (
            <>
              <div>
                <label htmlFor="ctrader-client-id" className={labelCls}>Client ID</label>
                <input id="ctrader-client-id" value={clientId} onChange={(e) => setClientId(e.target.value)} required className={inputCls} />
              </div>
              <div>
                <label htmlFor="ctrader-client-secret" className={labelCls}>Client secret</label>
                <input id="ctrader-client-secret" type="password" autoComplete="new-password" value={clientSecret} onChange={(e) => setClientSecret(e.target.value)} required className={inputCls} />
              </div>
            </>
          )}
          {platform === "ctrader" && (
            <div>
              <label htmlFor="broker-access-token" className={labelCls}>Access token</label>
              <input
                id="broker-access-token"
                type="password"
                autoComplete="new-password"
                value={accessToken}
                onChange={(e) => setAccessToken(e.target.value)}
                required
                placeholder="OAuth access token"
                className={inputCls}
              />
            </div>
          )}
          {(!isMt5Family || hostingMode === "self-hosted") && (
            <>
              <div>
                <label htmlFor="broker-bridge-url" className={labelCls}>{platform === "ftmo" ? "FTMO MT5 bridge URL" : platform === "ctrader" ? "cTrader bridge URL" : "Bridge URL (optional)"}</label>
                <input id="broker-bridge-url" value={bridgeUrl} onChange={(e) => setBridgeUrl(e.target.value)} placeholder={platform === "ctrader" ? "https://your-ctrader.example.com" : "https://your-bridge.example.com"} required={(platform === "ftmo" && hostingMode === "self-hosted") || platform === "ctrader"} className={inputCls} />
              </div>
              <div>
                <label htmlFor="broker-bridge-token" className={labelCls}>{platform === "ftmo" ? "FTMO bridge token" : platform === "ctrader" ? "cTrader bridge token" : "Bridge token (optional)"}</label>
                <input id="broker-bridge-token" type="password" autoComplete="new-password" value={bridgeToken} onChange={(e) => setBridgeToken(e.target.value)} required={(platform === "ftmo" && hostingMode === "self-hosted") || platform === "ctrader"} className={inputCls} />
              </div>
            </>
          )}
          {platform === "ctrader" && (
            <div>
              <label htmlFor="ctrader-symbol-map" className={labelCls}>Symbol ID map (optional JSON)</label>
              <input
                id="ctrader-symbol-map"
                value={symbolIds}
                onChange={(e) => setSymbolIds(e.target.value)}
                placeholder={'{"EURUSD":1,"GBPUSD":2}'}
                className={inputCls}
              />
            </div>
          )}
          <div>
            <label htmlFor="broker-environment" className={labelCls}>{platform === "ctrader" ? "cTrader environment" : "Environment"}</label>
            <select id="broker-environment" value={env} onChange={(e) => setEnv(e.target.value)} className={inputCls}>
              <option value="demo">Demo</option>
              <option value="live">Live</option>
            </select>
          </div>
          <div className="flex items-end">
            <button className="w-full rounded border border-nexus-border px-3 py-1.5 text-xs font-semibold text-nexus-text hover:border-bull">
              ADD ACCOUNT
            </button>
          </div>
        </form>
        <p className="mt-2 text-[11px] text-nexus-muted">
          {PLATFORM_HINT[platform] ?? PLATFORM_HINT.mt5}{" "}
          Credentials are encrypted and never displayed again.
        </p>
        {isMt5Family && hostingMode === "hosted" && (
          <p className="mt-2 rounded border border-amber/40 bg-amber/10 p-2 text-[11px] text-amber">
            Hosted mode authorizes NEXUS to store these encrypted broker credentials and use them to log into a dedicated MT5 terminal on the managed VPS fleet. Use the master/trading password, and confirm your broker or prop firm allows hosted automation.
          </p>
        )}
        {platform === "ftmo" && (
          <p className="mt-2 text-[11px] text-nexus-muted">
            FTMO proprietary accounts use your FTMO trading login, master password, and assigned MetaTrader server.
          </p>
        )}
      </div>

      {/* One-click MT5 Agent setup */}
      {platform === "mt5" && hostingMode === "self-hosted" && (
      <div className="rounded border border-bull/30 bg-bull/5 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="text-[10px] uppercase tracking-widest text-bull">
            Easy connect — MT5 Agent Launcher (No Programming Required)
          </div>
          <div className="flex gap-2">
            <button
              onClick={() => void downloadAgentConfig()}
              className="rounded border border-bull/50 px-3 py-1 text-[11px] font-semibold text-bull hover:bg-bull/10"
            >
              ⬇ Download agent.json
            </button>
            <a
              href="https://github.com/Laurent199/nexusaitrading/tree/main/integrations/mt5/agent"
              target="_blank"
              rel="noreferrer"
              className="rounded bg-bull px-3 py-1 text-[11px] font-semibold text-[#04120b] hover:brightness-110"
            >
              ⬇ Download Launcher
            </a>
          </div>
        </div>
        <ol className="list-decimal space-y-1 pl-4 text-[11px] text-nexus-muted">
          <li><strong>Option 1 (Recommended - No Programming):</strong> Click &quot;Download Launcher&quot; to get the MT5 Agent Launcher.</li>
          <li>Extract the downloaded files and double-click <code className="font-mono">launcher.bat</code>.</li>
          <li>A simple window will open - enter your NEXUS email/password and MT5 credentials.</li>
          <li>Click &quot;Start Agent&quot; - it will automatically connect your MT5 account to NEXUS.</li>
          <li>Keep the launcher window open while trading. No command line needed!</li>
        </ol>
        <div className="mt-3 pt-3 border-t border-bull/20">
          <p className="text-[11px] text-nexus-muted">
            <strong>Mobile Users:</strong> Run the agent on your PC/VPS, then control trading from your phone.{" "}
            <a className="text-nexus-text underline" href="https://github.com/Laurent199/nexusaitrading/blob/main/docs/MOBILE_SETUP.md" target="_blank" rel="noreferrer">
              See Mobile Setup Guide
            </a>
          </p>
        </div>
        <div className="mt-2 pt-2 border-t border-bull/20">
          <p className="text-[11px] text-nexus-muted">
            <strong>Option 2 (Advanced):</strong> For developers, download the agent folder from{" "}
            <a className="text-nexus-text underline" href="https://github.com/Laurent199/nexusaitrading/tree/main/integrations/mt5/agent" target="_blank" rel="noreferrer">
              GitHub
            </a>
            {" "}and run with Python manually.
          </p>
        </div>
      </div>
      )}

      {platform === "mt4" && (
      <div className="rounded border border-bull/30 bg-bull/5 p-4">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="text-[10px] uppercase tracking-widest text-bull">
            MT4 pull-model setup
          </div>
        </div>
        <ol className="list-decimal space-y-1 pl-4 text-[11px] text-nexus-muted">
          <li>Copy <code className="font-mono">NexusExecutor.mq4</code> into the MT4 <code className="font-mono">MQL4/Experts</code> folder and attach it to a chart.</li>
          <li>In Tools &gt; Options &gt; Expert Advisors, allow WebRequest and add this API origin: <code className="font-mono">https://api.nexustradingsignals.com</code>.</li>
          <li>Set the EA gateway URL and the Bridge token from the account above. Keep Dry Run enabled until demo execution is confirmed.</li>
          <li>Set symbol prefix/suffix inputs if the broker uses names such as <code className="font-mono">EURUSD.a</code> instead of <code className="font-mono">EURUSD</code>.</li>
        </ol>
      </div>
      )}

      {platform === "ctrader" && (
      <div className="rounded border border-bull/30 bg-bull/5 p-4">
        <div className="mb-2 text-[10px] uppercase tracking-widest text-bull">cTrader bridge setup</div>
        <ol className="list-decimal space-y-1 pl-4 text-[11px] text-nexus-muted">
          <li>Create a Spotware Open API app and copy its client ID and secret.</li>
          <li>Authorize the cTrader account and obtain an OAuth access token, cTrader account ID (ctID), and environment.</li>
          <li>Run <code className="font-mono">integrations/ctrader/bridge.py</code>, set <code className="font-mono">CTRADER_BRIDGE_TOKEN</code>, and enter the bridge URL/token above.</li>
          <li>For non-obvious symbols, provide a <code className="font-mono">symbol_ids</code> map such as <code className="font-mono">{"{\"EURUSD\": 1}"}</code>.</li>
        </ol>
      </div>
      )}

      {platform === "ibkr" && (
      <div className="rounded border border-bull/30 bg-bull/5 p-4">
        <div className="mb-2 text-[10px] uppercase tracking-widest text-bull">IBKR bridge setup</div>
        <ol className="list-decimal space-y-1 pl-4 text-[11px] text-nexus-muted">
          <li>Start TWS or IB Gateway and enable socket API connections for the configured host/client ID.</li>
          <li>Run <code className="font-mono">integrations/ibkr/bridge.py</code> beside TWS/Gateway and set the same bridge token.</li>
          <li>Enter the bridge URL above. Use IBKR port <code className="font-mono">7497</code> for TWS paper, <code className="font-mono">7496</code> for live, or <code className="font-mono">4002/4001</code> for Gateway paper/live.</li>
          <li>Use a demo/paper account before enabling live execution.</li>
        </ol>
      </div>
      )}

      {/* Accounts + automation controls */}
      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Accounts &amp; Automation
        </div>
        {platform === "ibkr" && (
          <div>
            <label htmlFor="broker-username" className={labelCls}>Username</label>
            <input id="broker-username" value={clientId} onChange={(e) => setClientId(e.target.value)} required className={inputCls} />
          </div>
        )}
        {accounts.length === 0 ? (
          <p className="text-sm text-nexus-muted">No accounts connected yet.</p>
        ) : (
          <ul className="space-y-3">
            {accounts.map((a) => {
              const s = settings[a.id];
              return (
                <li key={a.id} className="rounded border border-nexus-border p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-mono text-sm">
                      {a.platform.toUpperCase()} · {a.broker_name ?? "—"} ·{" "}
                      {a.account_reference ?? "—"} · {a.environment}
                    </span>
                    <span className="flex items-center gap-2">
                      <span
                        className={`text-xs ${
                          a.connection_status === "connected"
                            ? "text-bull"
                            : a.connection_status === "mismatch"
                              ? "text-bear"
                              : "text-nexus-muted"
                        }`}
                      >
                        {a.connection_status}
                        {a.hosting_mode === "hosted" && a.provisioning_status === "ready" && (
                          <span className="text-bull"> · cloud ready</span>
                        )}
                        {a.hosting_mode === "hosted" && a.provisioning_status !== "ready" && a.provisioning_status !== "error" && (
                          <span className="animate-pulse text-amber"> · setting up cloud terminal…</span>
                        )}
                        {a.hosting_mode === "hosted" && a.provisioning_status === "error" && (
                          <span className="text-bear"> · cloud setup failed</span>
                        )}
                      </span>
                      <button
                        onClick={() => verify(a.id)}
                        className="rounded border border-nexus-border px-2 py-0.5 text-[10px] text-nexus-muted hover:text-bull"
                      >
                        VERIFY
                      </button>
                      <button
                        onClick={() => disconnect(a.id)}
                        className="rounded border border-nexus-border px-2 py-0.5 text-[10px] text-nexus-muted hover:text-bear"
                      >
                        REMOVE
                      </button>
                    </span>
                  </div>
                  {a.provisioning_error && (
                    <div className="mt-2 rounded border border-bear/40 bg-bear/10 p-2">
                      <p className="text-[11px] font-semibold text-bear">{friendlyProvisioningError(a.provisioning_error)}</p>
                      <p className="mt-1 text-[10px] text-nexus-muted">Technical detail: {a.provisioning_error}</p>
                      <p className="mt-1 text-[10px] text-nexus-muted">Fix the credential fields by removing and re-adding the account, or contact support if the problem persists.</p>
                    </div>
                  )}
                  {s && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-3 border-t border-nexus-border/50 pt-3">
                      <label className="flex items-center gap-2 text-xs text-nexus-text">
                        <input
                          type="checkbox"
                          checked={s.enabled}
                          onChange={(e) => patchSetting(a.id, { enabled: e.target.checked })}
                          className="accent-[#34D399]"
                        />
                        Auto-trade
                      </label>
                      <p className="text-xs text-nexus-muted">
                        Risk {s.max_risk_percent}% · Daily stop {s.max_daily_loss_percent}% · Max {s.max_open_positions} positions · Prob threshold {s.probability_threshold}%
                      </p>
                      <button
                        type="button"
                        onClick={() => {
                          setSettingsAccountId(a.id);
                          setActiveTab("account-settings");
                        }}
                        className="min-h-11 rounded border border-bull/50 px-3 text-xs font-semibold text-bull transition hover:bg-bull/10"
                      >
                        Account Settings
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {/* Manual order ticket */}
      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Manual Order
        </div>
        <form onSubmit={placeManual} className="grid gap-3 sm:grid-cols-5">
          <div>
            <label className={labelCls}>Account</label>
            <select value={orderAccount} onChange={(e) => setOrderAccount(e.target.value)} className={inputCls}>
              <option value="">—</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.account_reference ?? a.id.slice(0, 8)} ({a.environment})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className={labelCls}>Symbol</label>
            <select value={orderSymbol} onChange={(e) => setOrderSymbol(e.target.value)} className={inputCls}>
              {instruments.map((i) => (
                <option key={i.id} value={i.symbol}>{i.symbol}</option>
              ))}
            </select>
          </div>
          <div>
            <label className={labelCls}>Side</label>
            <select value={orderSide} onChange={(e) => setOrderSide(e.target.value)} className={inputCls}>
              <option value="BUY">BUY</option>
              <option value="SELL">SELL</option>
            </select>
          </div>
          <div>
            <label className={labelCls}>Volume (lots)</label>
            <input type="number" step="0.01" min="0.01" value={orderVol} onChange={(e) => setOrderVol(e.target.value)} className={inputCls} />
          </div>
          <div className="flex items-end gap-2">
            <button className="btn-primary flex-1 rounded px-4 py-2 text-xs">
              PLACE ORDER
            </button>
          </div>
        </form>
        <p className="mt-2 text-[11px] text-nexus-muted">
          Manual orders bypass automation flags but still respect the daily loss
          limit and are dispatched to the broker immediately.
        </p>
      </div>

      {/* Open positions */}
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
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] font-mono text-xs">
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
                  <td className="py-1.5">
                    <div>{p.symbol}</div>
                    <div className="text-[10px] uppercase text-nexus-muted">
                      {p.platform} · {p.account_reference ?? p.account_id.slice(0, 8)}
                    </div>
                  </td>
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
                        setError(null);
                        try {
                          await api(`/trading/close-position/${p.ticket}?account_id=${p.account_id}`, { method: "POST" });
                        } catch (err) {
                          setError(err instanceof Error ? err.message : "Close failed");
                        }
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
          </div>
        )}
      </div>

      {/* Order history */}
      <div className="rounded border border-nexus-border bg-nexus-panel p-4">
        <div className="mb-3 text-[10px] uppercase tracking-widest text-nexus-muted">
          Order History
        </div>
        {orders.length === 0 ? (
          <p className="text-sm text-nexus-muted">No orders yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] font-mono text-xs">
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
                    {o.status === "rejected" && o.error && (
                      <div className="mt-1 max-w-[260px] whitespace-normal break-words text-right text-[10px] leading-4 text-bear">
                        {o.error}
                      </div>
                    )}
                  </td>
                  <td className="py-1.5 text-right">
                    {o.status === "filled" && (
                      <button
                        onClick={async () => {
                          setError(null);
                          try {
                            await api(`/trading/close/${o.id}`, { method: "POST" });
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "Close failed");
                          }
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
          </div>
        )}
      </div>
    </div>
  );
}
