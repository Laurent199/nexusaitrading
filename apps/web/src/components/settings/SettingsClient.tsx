"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, getToken } from "@/lib/api";
import RiskSettingsPanel from "@/components/trading/RiskSettingsPanel";

interface Me {
  id: string;
  email: string;
  full_name: string | null;
  role: string;
}

interface TradingAccount {
  id: string;
  platform: string;
  broker_name: string | null;
  account_reference: string | null;
  environment: string;
}

export default function SettingsClient() {
  const [me, setMe] = useState<Me | null>(null);
  const [fullName, setFullName] = useState("");
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<TradingAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState("");
  const [accountsLoading, setAccountsLoading] = useState(true);
  const [accountsError, setAccountsError] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"profile" | "risk">("profile");

  useEffect(() => {
    if (!getToken()) return;
    api<Me>("/users/me")
      .then((u) => {
        setMe(u);
        setFullName(u.full_name ?? "");
      })
      .catch((e) => setError(e.message));

    api<TradingAccount[]>("/accounts")
      .then((list) => {
        setAccounts(list);
        setSelectedAccountId(list[0]?.id ?? "");
      })
      .catch((e) => setAccountsError(e instanceof Error ? e.message : "Could not load accounts"))
      .finally(() => setAccountsLoading(false));
  }, []);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSaved(false);
    try {
      await api("/users/me", {
        method: "PATCH",
        body: JSON.stringify({ full_name: fullName }),
      });
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Save failed");
    }
  };

  const selectedAccount = accounts.find((account) => account.id === selectedAccountId);

  return (
    <div className="max-w-3xl space-y-4">
      <h1 className="text-sm font-semibold uppercase tracking-widest text-nexus-muted">Settings</h1>
      <nav aria-label="Settings sections" className="flex gap-1 border-b border-nexus-border">
        {([
          ["profile", "Profile"],
          ["risk", "Risk Management"],
        ] as const).map(([tab, label]) => (
          <button
            key={tab}
            type="button"
            role="tab"
            aria-selected={activeTab === tab}
            onClick={() => setActiveTab(tab)}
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

      {activeTab === "profile" ? (
        <div className="max-w-md space-y-4">
          {!me && !error && <p className="text-sm text-nexus-muted">Loading…</p>}
          {error && <p role="alert" className="text-sm text-bear">{error}</p>}
          {me && (
            <form onSubmit={save} className="space-y-4 rounded border border-nexus-border bg-nexus-panel p-4">
              <div>
                <label className="text-[10px] uppercase tracking-widest text-nexus-muted">Email</label>
                <div className="mt-1 font-mono text-sm text-nexus-text">{me.email}</div>
              </div>
              <div>
                <label className="text-[10px] uppercase tracking-widest text-nexus-muted">Role</label>
                <div className="mt-1 font-mono text-sm text-nexus-text">{me.role}</div>
              </div>
              <div>
                <label htmlFor="profile-full-name" className="text-[10px] uppercase tracking-widest text-nexus-muted">Full name</label>
                <input
                  id="profile-full-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  className="mt-1 w-full rounded border border-nexus-border bg-nexus-bg px-3 py-2 text-sm text-nexus-text outline-none focus:border-nexus-muted"
                />
              </div>
              {saved && <p role="status" className="text-xs text-bull">Saved.</p>}
              <button
                type="submit"
                className="min-h-11 w-full rounded bg-nexus-text px-4 text-sm font-semibold text-nexus-bg hover:opacity-90"
              >
                Save Profile
              </button>
            </form>
          )}
        </div>
      ) : (
        <section className="space-y-4" aria-label="Account risk settings">
          <div className="flex flex-col gap-3 rounded border border-nexus-border bg-nexus-panel p-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <h2 className="text-base font-semibold text-nexus-text">Account Risk Settings</h2>
              <p className="mt-1 text-sm text-nexus-muted">Select an account to view and update its trading limits.</p>
            </div>
            {accounts.length > 0 && (
              <label className="w-full sm:max-w-sm">
                <span className="mb-1 block text-[10px] uppercase tracking-widest text-nexus-muted">Trading account</span>
                <select
                  value={selectedAccountId}
                  onChange={(event) => setSelectedAccountId(event.target.value)}
                  className="min-h-11 w-full rounded border border-nexus-border bg-nexus-bg px-3 text-sm text-nexus-text"
                  aria-label="Select account for risk settings"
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
          {accountsLoading ? (
            <p className="text-sm text-nexus-muted">Loading accounts…</p>
          ) : accountsError ? (
            <p role="alert" className="rounded border border-bear/40 bg-bear/5 p-3 text-sm text-bear">{accountsError}</p>
          ) : selectedAccount ? (
            <RiskSettingsPanel key={selectedAccount.id} account={selectedAccount} />
          ) : (
            <div className="rounded border border-nexus-border bg-nexus-panel p-4 text-sm text-nexus-muted">
              No trading accounts are connected. <Link href="/trading" className="text-nexus-text underline">Connect an account in Trading.</Link>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
