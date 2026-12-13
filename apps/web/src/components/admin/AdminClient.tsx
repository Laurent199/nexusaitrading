"use client";

import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { api, getToken, hasToken, subscribeToToken } from "@/lib/api";
import PaymentsTab from "./PaymentsTab";

/* ---------------------------------- types --------------------------------- */

interface Overview {
  users: number;
  orders: number;
  trades: number;
  instruments: number;
  instruments_enabled: number;
  data_sources: { name: string; type: string; enabled: boolean }[];
  ai_models: { name: string; version: string; status: string }[];
  models_by_status: { testing: number; active: number; retired: number };
}

interface SystemStatus {
  api: { env: string; trading_enabled: boolean; execution_mode: string };
  bridge: { reachable: boolean; account: Record<string, unknown> | null };
  database: { latest_candle_age_seconds: number | null };
  trading: {
    open_positions_in_db: number;
    automation_accounts_enabled: number;
    active_predictions: number;
  };
}

interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
  status: string;
  created_at: string;
}

interface AiModelRow {
  id: string;
  name: string;
  version: string;
  status: string;
  artifact_uri: string | null;
  created_at: string | null;
}

interface DataSource {
  id: string;
  name: string;
  provider_type: string;
  enabled: boolean;
  created_at: string;
}

interface Instrument {
  id: string;
  symbol: string;
  base_currency: string | null;
  quote_currency: string | null;
  category: string;
  enabled: boolean;
}

interface TradingAccountRow {
  id: string;
  user_id: string;
  user_email: string | null;
  platform: string;
  environment: string;
  connection_status: string;
  automation_enabled: boolean;
  max_open_positions: number | null;
  created_at: string;
}

interface AuditRow {
  id: number;
  user_id: string | null;
  user_email: string | null;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

interface PaymentAddressRow {
  id: string;
  currency: string;
  network: string;
  address: string;
  label: string | null;
  enabled: boolean;
  sort_order: number;
}

interface PaymentRow {
  id: string;
  user_id: string;
  user_email: string | null;
  plan_slug: string;
  billing_cycle: string;
  amount_usd: number;
  currency: string | null;
  network: string | null;
  method: string;
  pay_address: string | null;
  tx_hash: string | null;
  status: string;
  order_id: string;
  created_at: string | null;
  paid_at: string | null;
}

type Tab = "overview" | "users" | "models" | "market" | "trading" | "payments" | "audit";

const TABS: { id: Tab; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "users", label: "Users" },
  { id: "models", label: "AI Models" },
  { id: "market", label: "Market Data" },
  { id: "trading", label: "Trading" },
  { id: "payments", label: "Payments" },
  { id: "audit", label: "Audit Log" },
];

/* --------------------------------- helpers -------------------------------- */

export function Badge({ tone, children }: { tone: "bull" | "bear" | "warn" | "muted"; children: React.ReactNode }) {
  const cls = {
    bull: "border-bull/50 text-bull",
    bear: "border-bear/50 text-bear",
    warn: "border-warn/50 text-warn",
    muted: "border-nexus-border text-nexus-muted",
  }[tone];
  return (
    <span className={`inline-block rounded border px-1.5 py-0.5 text-[10px] uppercase tracking-widest ${cls}`}>
      {children}
    </span>
  );
}

export function statusTone(status: string): "bull" | "bear" | "warn" | "muted" {
  if (["active", "enabled", "connected", "filled"].includes(status)) return "bull";
  if (["suspended", "retired", "rejected", "disconnected"].includes(status)) return "bear";
  if (["testing", "pending", "mismatch"].includes(status)) return "warn";
  return "muted";
}

export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toISOString().slice(0, 19).replace("T", " ") + "Z";
}

export function Card({ title, children, action }: { title: string; children: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="rounded border border-nexus-border bg-nexus-panel">
      <div className="flex items-center justify-between border-b border-nexus-border px-3 py-2">
        <h2 className="text-[10px] font-semibold uppercase tracking-widest text-nexus-muted">{title}</h2>
        {action}
      </div>
      <div className="p-3">{children}</div>
    </div>
  );
}

export function Th({ children, right }: { children?: React.ReactNode; right?: boolean }) {
  return (
    <th className={`px-3 py-2 text-[10px] font-semibold uppercase tracking-widest text-nexus-muted ${right ? "text-right" : "text-left"}`}>
      {children}
    </th>
  );
}

export function Td({
  children,
  right,
  mono,
  className = "",
}: {
  children?: React.ReactNode;
  right?: boolean;
  mono?: boolean;
  className?: string;
}) {
  return (
    <td className={`px-3 py-2 text-xs ${right ? "text-right" : "text-left"} ${mono ? "font-mono" : ""} ${className}`}>
      {children}
    </td>
  );
}

export function ActionBtn({
  children,
  onClick,
  type = "button",
  tone = "default",
  disabled,
}: {
  children: React.ReactNode;
  onClick?: () => void;
  type?: "button" | "submit";
  tone?: "default" | "bull" | "bear" | "warn";
  disabled?: boolean;
}) {
  const cls = {
    default: "border-nexus-border text-nexus-text hover:border-bull",
    bull: "border-bull/50 text-bull hover:bg-bull/10",
    bear: "border-bear/50 text-bear hover:bg-bear/10",
    warn: "border-warn/50 text-warn hover:bg-warn/10",
  }[tone];
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`min-h-9 rounded border px-2.5 text-[11px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${cls}`}
    >
      {children}
    </button>
  );
}

export function useAdminData<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(path));

  const reload = useCallback(async () => {
    if (!path) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const result = await api<T>(path);
      setData(result);
      setError(null);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Request failed");
    } finally {
      setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    const timer = window.setTimeout(() => void reload(), 0);
    return () => window.clearTimeout(timer);
  }, [reload]);

  return { data, error, loading, reload };
}

/* --------------------------------- component ------------------------------- */

export default function AdminClient() {
  const authed = useSyncExternalStore(subscribeToToken, hasToken, () => false);
  const [tab, setTab] = useState<Tab>("overview");
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [globalError, setErrorGlobal] = useState<string | null>(null);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(null), 4000);
  };

  const run = async (fn: () => Promise<unknown>, okMsg: string) => {
    setBusy(true);
    try {
      await fn();
      flash(okMsg);
    } catch (e) {
      setErrorGlobal(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  if (!authed || !getToken()) {
    return <p className="text-sm text-bear">Sign in required</p>;
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Admin</h1>
        {notice && <span className="text-xs text-bull">{notice}</span>}
        {globalError && <span className="text-xs text-bear">{globalError}</span>}
      </div>

      <div className="scrollbar-none flex gap-1 overflow-x-auto border-b border-nexus-border">
        {TABS.map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id)}
            className={`min-h-11 shrink-0 border-b-2 px-3 text-xs font-medium transition ${
              tab === t.id
                ? "border-bull text-nexus-text"
                : "border-transparent text-nexus-muted hover:text-nexus-text"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "overview" && <OverviewTab flash={flash} run={run} busy={busy} />}
      {tab === "users" && <UsersTab flash={flash} run={run} busy={busy} />}
      {tab === "models" && <ModelsTab flash={flash} run={run} busy={busy} />}
      {tab === "market" && <MarketTab flash={flash} run={run} busy={busy} />}
      {tab === "trading" && <TradingTab flash={flash} run={run} busy={busy} />}
      {tab === "payments" && <PaymentsTab flash={flash} run={run} busy={busy} />}
      {tab === "audit" && <AuditTab />}
    </div>
  );
}

export type TabProps = {
  flash: (msg: string) => void;
  run: (fn: () => Promise<unknown>, okMsg: string) => Promise<void>;
  busy: boolean;
};

/* ---------------------------------- tabs ----------------------------------- */

function OverviewTab({ busy }: TabProps) {
  const { data, error, reload } = useAdminData<Overview>("/admin/overview");
  const { data: sys } = useAdminData<SystemStatus>("/admin/system");

  if (!data) return <p className={`text-sm ${error ? "text-bear" : "text-nexus-muted"}`}>{error ?? "Loading…"}</p>;
  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return null;

  const cards: [string, React.ReactNode][] = [
    ["Users", data.users],
    ["Orders", data.orders],
    ["Closed Trades", data.trades],
    ["Instruments", `${data.instruments_enabled}/${data.instruments} enabled`],
    ["AI Models", `${data.models_by_status.active} active · ${data.models_by_status.testing} testing`],
    ["Active Predictions", sys?.trading.active_predictions ?? "—"],
  ];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {cards.map(([label, value]) => (
          <div key={label} className="rounded border border-nexus-border bg-nexus-panel p-3">
            <div className="text-[10px] uppercase tracking-widest text-nexus-muted">{label}</div>
            <div className="mt-1 font-mono text-xl">{value}</div>
          </div>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="System Status">
          {!sys ? (
            <p className="text-xs text-nexus-muted">Loading…</p>
          ) : (
            <ul className="space-y-2 text-xs">
              <li className="flex justify-between">
                <span className="text-nexus-muted">API environment</span>
                <span className="font-mono">{sys.api.env}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-nexus-muted">Automation master switch</span>
                <Badge tone={sys.api.trading_enabled ? "bull" : "bear"}>
                  {sys.api.trading_enabled ? "ENABLED" : "DISABLED"}
                </Badge>
              </li>
              <li className="flex justify-between">
                <span className="text-nexus-muted">Execution mode</span>
                <span className="font-mono uppercase">{sys.api.execution_mode}</span>
              </li>
              <li className="flex justify-between">
                <span className="text-nexus-muted">MT5 bridge</span>
                {sys.bridge.reachable ? (
                  <Badge tone="bull">reachable</Badge>
                ) : (
                  <Badge tone="bear">unreachable</Badge>
                )}
              </li>
              {sys.bridge.account && (
                <>
                  <li className="flex justify-between">
                    <span className="text-nexus-muted">Broker account</span>
                    <span className="font-mono">
                      {String(sys.bridge.account.login ?? "—")} · {String(sys.bridge.account.server ?? "—")}
                    </span>
                  </li>
                  <li className="flex justify-between">
                    <span className="text-nexus-muted">Equity</span>
                    <span className="font-mono">
                      {Number(sys.bridge.account.equity ?? 0).toFixed(2)}{" "}
                      {String(sys.bridge.account.currency ?? "")}
                    </span>
                  </li>
                </>
              )}
              <li className="flex justify-between">
                <span className="text-nexus-muted">Latest candle age</span>
                <span className="font-mono">
                  {sys.database.latest_candle_age_seconds != null
                    ? `${Math.round(sys.database.latest_candle_age_seconds / 60)} min`
                    : "—"}
                </span>
              </li>
              <li className="flex justify-between">
                <span className="text-nexus-muted">Accounts with automation on</span>
                <span className="font-mono">{sys.trading.automation_accounts_enabled}</span>
              </li>
            </ul>
          )}
        </Card>

        <Card
          title="Data Sources"
          action={
            <ActionBtn onClick={() => void reload()} disabled={busy}>
              Refresh
            </ActionBtn>
          }
        >
          <ul className="space-y-2">
            {data.data_sources.map((s) => (
              <li key={s.name} className="flex items-center justify-between text-xs">
                <span className="font-mono">
                  {s.name} <span className="text-nexus-muted">({s.type})</span>
                </span>
                <Badge tone={s.enabled ? "bull" : "bear"}>{s.enabled ? "enabled" : "disabled"}</Badge>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] text-nexus-muted">
            Toggle sources and instruments under the Market Data tab.
          </p>
        </Card>
      </div>
    </div>
  );
}

function UsersTab({ run, busy }: TabProps) {
  const { data, error, reload } = useAdminData<AdminUser[]>("/admin/users");

  if (!data) return <p className={`text-sm ${error ? "text-bear" : "text-nexus-muted"}`}>{error ?? "Loading…"}</p>;
  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return null;

  const patch = (id: string, body: Record<string, unknown>, msg: string) =>
    run(async () => {
      await api(`/admin/users/${id}`, { method: "PATCH", body: JSON.stringify(body) });
      await reload();
    }, msg);

  const remove = (u: AdminUser) => {
    if (!window.confirm(`Delete ${u.email}? This cannot be undone.`)) return;
    void run(async () => {
      await api(`/admin/users/${u.id}`, { method: "DELETE" });
      await reload();
    }, `Deleted ${u.email}`);
  };

  return (
    <Card title={`Users (${data.length})`}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[720px]">
          <thead>
            <tr className="border-b border-nexus-border">
              <Th>Email</Th>
              <Th>Name</Th>
              <Th>Role</Th>
              <Th>Status</Th>
              <Th>Joined</Th>
              <Th right>Actions</Th>
            </tr>
          </thead>
          <tbody>
            {data.map((u) => (
              <tr key={u.id} className="border-b border-nexus-border/50 last:border-0">
                <Td mono>{u.email}</Td>
                <Td>{u.full_name ?? "—"}</Td>
                <Td><Badge tone={u.role === "admin" ? "warn" : "muted"}>{u.role}</Badge></Td>
                <Td><Badge tone={statusTone(u.status)}>{u.status}</Badge></Td>
                <Td mono>{fmtTime(u.created_at)}</Td>
                <Td right>
                  <div className="flex justify-end gap-1.5">
                    {u.role === "admin" ? (
                      <ActionBtn
                        tone="warn"
                        disabled={busy}
                        onClick={() => void patch(u.id, { role: "user" }, `${u.email} is now a user`)}
                      >
                        Make user
                      </ActionBtn>
                    ) : (
                      <ActionBtn
                        tone="bull"
                        disabled={busy}
                        onClick={() => void patch(u.id, { role: "admin" }, `${u.email} is now an admin`)}
                      >
                        Make admin
                      </ActionBtn>
                    )}
                    {u.status === "active" ? (
                      <ActionBtn
                        tone="bear"
                        disabled={busy}
                        onClick={() => void patch(u.id, { status: "suspended" }, `${u.email} suspended`)}
                      >
                        Suspend
                      </ActionBtn>
                    ) : (
                      <ActionBtn
                        tone="bull"
                        disabled={busy}
                        onClick={() => void patch(u.id, { status: "active" }, `${u.email} reactivated`)}
                      >
                        Reactivate
                      </ActionBtn>
                    )}
                    <ActionBtn tone="bear" disabled={busy} onClick={() => remove(u)}>
                      Delete
                    </ActionBtn>
                  </div>
                </Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function ModelsTab({ run, busy }: TabProps) {
  const { data, error, reload } = useAdminData<AiModelRow[]>("/admin/models");

  if (!data) return <p className={`text-sm ${error ? "text-bear" : "text-nexus-muted"}`}>{error ?? "Loading…"}</p>;
  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return null;

  const setStatus = (m: AiModelRow, status: string, label: string) =>
    run(async () => {
      await api(`/admin/models/${m.id}/status`, {
        method: "POST",
        body: JSON.stringify({ status }),
      });
      await reload();
    }, `${m.name} v${m.version} → ${label}`);

  return (
    <Card title={`AI Models (${data.length})`}>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[760px]">
          <thead>
            <tr className="border-b border-nexus-border">
              <Th>Model</Th>
              <Th>Version</Th>
              <Th>Status</Th>
              <Th>Created</Th>
              <Th right>Actions</Th>
            </tr>
          </thead>
          <tbody>
            {data.map((m) => (
              <tr key={m.id} className="border-b border-nexus-border/50 last:border-0">
                <Td mono>{m.name}</Td>
                <Td mono>{m.version}</Td>
                <Td><Badge tone={statusTone(m.status)}>{m.status}</Badge></Td>
                <Td mono>{fmtTime(m.created_at)}</Td>
                <Td right>
                  <div className="flex justify-end gap-1.5">
                    {m.status !== "active" && (
                      <ActionBtn tone="bull" disabled={busy} onClick={() => void setStatus(m, "active", "active")}>
                        Activate
                      </ActionBtn>
                    )}
                    {m.status !== "testing" && (
                      <ActionBtn disabled={busy} onClick={() => void setStatus(m, "testing", "testing")}>
                        To testing
                      </ActionBtn>
                    )}
                    {m.status !== "retired" && (
                      <ActionBtn tone="bear" disabled={busy} onClick={() => void setStatus(m, "retired", "retired")}>
                        Retire
                      </ActionBtn>
                    )}
                  </div>
                </Td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[11px] text-nexus-muted">
        Only <span className="text-bull">active</span> models can feed automated execution.
      </p>
    </Card>
  );
}

function MarketTab({ run, busy }: TabProps) {
  const sources = useAdminData<DataSource[]>("/admin/data-sources");
  const instruments = useAdminData<Instrument[]>("/admin/instruments");
  const [newSymbol, setNewSymbol] = useState("");
  const [newCategory, setNewCategory] = useState("forex");

  const toggleSource = (s: DataSource) =>
    run(async () => {
      await api(`/admin/data-sources/${s.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !s.enabled }),
      });
      await sources.reload();
    }, `${s.name} ${s.enabled ? "disabled" : "enabled"}`);

  const toggleInstrument = (i: Instrument) =>
    run(async () => {
      await api(`/admin/instruments/${i.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !i.enabled }),
      });
      await instruments.reload();
    }, `${i.symbol} ${i.enabled ? "disabled" : "enabled"}`);

  const addInstrument = () =>
    run(async () => {
      await api("/admin/instruments", {
        method: "POST",
        body: JSON.stringify({ symbol: newSymbol.trim(), category: newCategory }),
      });
      setNewSymbol("");
      await instruments.reload();
    }, `${newSymbol.trim().toUpperCase()} added`);

  return (
    <div className="space-y-4">
      <Card title="Data Sources">
        {!sources.data ? (
          <p className="text-xs text-nexus-muted">{sources.error ?? "Loading…"}</p>
        ) : (
          <ul className="space-y-2">
            {sources.data.map((s) => (
              <li key={s.id} className="flex items-center justify-between text-xs">
                <span className="font-mono">
                  {s.name} <span className="text-nexus-muted">({s.provider_type})</span>
                </span>
                <ActionBtn
                  tone={s.enabled ? "bear" : "bull"}
                  disabled={busy}
                  onClick={() => void toggleSource(s)}
                >
                  {s.enabled ? "Disable" : "Enable"}
                </ActionBtn>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title={`Instruments (${instruments.data?.length ?? 0})`}>
        <form
          className="mb-3 flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (newSymbol.trim()) void addInstrument();
          }}
        >
          <input
            value={newSymbol}
            onChange={(e) => setNewSymbol(e.target.value)}
            placeholder="EUR/USD"
            className="min-h-11 w-32 rounded border border-nexus-border bg-nexus-bg px-3 font-mono text-xs text-nexus-text"
          />
          <select
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value)}
            className="min-h-11 rounded border border-nexus-border bg-nexus-bg px-2 text-xs text-nexus-text"
          >
            <option value="forex">forex</option>
            <option value="metal">metal</option>
            <option value="crypto">crypto</option>
            <option value="index">index</option>
          </select>
          <ActionBtn type="submit" tone="bull" disabled={busy || !newSymbol.trim()}>
            Add instrument
          </ActionBtn>
        </form>
        {!instruments.data ? (
          <p className="text-xs text-nexus-muted">{instruments.error ?? "Loading…"}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[480px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>Symbol</Th>
                  <Th>Pair</Th>
                  <Th>Category</Th>
                  <Th>Status</Th>
                  <Th right>Action</Th>
                </tr>
              </thead>
              <tbody>
                {instruments.data.map((i) => (
                  <tr key={i.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td mono>{i.symbol}</Td>
                    <Td mono className="text-nexus-muted">
                      {i.base_currency ?? "—"}/{i.quote_currency ?? "—"}
                    </Td>
                    <Td>{i.category}</Td>
                    <Td><Badge tone={i.enabled ? "bull" : "bear"}>{i.enabled ? "enabled" : "disabled"}</Badge></Td>
                    <Td right>
                      <ActionBtn
                        tone={i.enabled ? "bear" : "bull"}
                        disabled={busy}
                        onClick={() => void toggleInstrument(i)}
                      >
                        {i.enabled ? "Disable" : "Enable"}
                      </ActionBtn>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function TradingTab({ run, busy }: TabProps) {
  const accounts = useAdminData<TradingAccountRow[]>("/admin/trading/accounts");
  const [confirmKill, setConfirmKill] = useState(false);

  const kill = () =>
    run(async () => {
      await api("/admin/trading/kill-switch", { method: "POST" });
      await accounts.reload();
      setConfirmKill(false);
    }, "Automation disabled on all accounts");

  return (
    <div className="space-y-4">
      <Card title="Global Controls">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-md text-xs text-nexus-muted">
            The kill switch disables automated execution on <strong>every</strong> trading account
            across all users. Manual orders are unaffected. The master switch
            (<span className="font-mono">TRADING_ENABLED</span>) is an environment variable and can
            only be changed in deployment settings.
          </p>
          {confirmKill ? (
            <div className="flex gap-2">
              <ActionBtn tone="bear" disabled={busy} onClick={() => void kill()}>
                Confirm kill switch
              </ActionBtn>
              <ActionBtn disabled={busy} onClick={() => setConfirmKill(false)}>
                Cancel
              </ActionBtn>
            </div>
          ) : (
            <ActionBtn tone="bear" disabled={busy} onClick={() => setConfirmKill(true)}>
              Kill switch — disable all automation
            </ActionBtn>
          )}
        </div>
      </Card>

      <Card title={`Trading Accounts (${accounts.data?.length ?? 0})`}>
        {!accounts.data ? (
          <p className="text-xs text-nexus-muted">{accounts.error ?? "Loading…"}</p>
        ) : accounts.data.length === 0 ? (
          <p className="text-xs text-nexus-muted">No trading accounts registered.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[680px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>User</Th>
                  <Th>Platform</Th>
                  <Th>Env</Th>
                  <Th>Connection</Th>
                  <Th>Automation</Th>
                  <Th>Max Pos</Th>
                  <Th>Connected</Th>
                </tr>
              </thead>
              <tbody>
                {accounts.data.map((a) => (
                  <tr key={a.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td mono>{a.user_email ?? a.user_id.slice(0, 8)}</Td>
                    <Td>{a.platform.toUpperCase()}</Td>
                    <Td><Badge tone={a.environment === "live" ? "warn" : "muted"}>{a.environment}</Badge></Td>
                    <Td><Badge tone={statusTone(a.connection_status)}>{a.connection_status}</Badge></Td>
                    <Td><Badge tone={a.automation_enabled ? "bull" : "muted"}>{a.automation_enabled ? "on" : "off"}</Badge></Td>
                    <Td mono>{a.max_open_positions ?? "—"}</Td>
                    <Td mono>{fmtTime(a.created_at)}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function AuditTab() {
  const { data, error } = useAdminData<AuditRow[]>("/admin/audit-logs?limit=200");

  if (!data) return <p className={`text-sm ${error ? "text-bear" : "text-nexus-muted"}`}>{error ?? "Loading…"}</p>;
  if (error) return <p className="text-sm text-bear">{error}</p>;
  if (!data) return null;

  return (
    <Card title={`Audit Log (${data.length})`}>
      {data.length === 0 ? (
        <p className="text-xs text-nexus-muted">No admin actions recorded yet.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px]">
            <thead>
              <tr className="border-b border-nexus-border">
                <Th>Time</Th>
                <Th>Actor</Th>
                <Th>Action</Th>
                <Th>Details</Th>
              </tr>
            </thead>
            <tbody>
              {data.map((l) => (
                <tr key={l.id} className="border-b border-nexus-border/50 last:border-0">
                  <Td mono>{fmtTime(l.created_at)}</Td>
                  <Td mono>{l.user_email ?? (l.user_id ? l.user_id.slice(0, 8) : "system")}</Td>
                  <Td mono>{l.action}</Td>
                  <Td mono className="max-w-[280px] truncate text-nexus-muted">
                    {JSON.stringify(l.details)}
                  </Td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
