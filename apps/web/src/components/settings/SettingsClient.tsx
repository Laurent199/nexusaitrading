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

interface Subscription {
  plan: { slug: string; name: string; price_usd: number } | null;
  status: string;
  plan_slug: string;
  billing_cycle: string;
  expires_at: string | null;
  usage_credits: number;
  live_execution: boolean;
}

interface Referrals {
  referral_code: string | null;
  referral_url: string | null;
  count: number;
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
  const [sub, setSub] = useState<Subscription | null>(null);
  const [referrals, setReferrals] = useState<Referrals | null>(null);
  const [copied, setCopied] = useState(false);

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

    api<Subscription>("/billing/subscription")
      .then(setSub)
      .catch(() => setSub(null));

    api<Referrals>("/users/me/referrals")
      .then(setReferrals)
      .catch(() => setReferrals(null));
  }, []);

  const referralLink = referrals?.referral_url
    ? `${typeof window !== "undefined" ? window.location.origin : ""}${referrals.referral_url}`
    : "";

  const shareText = `Trade smarter with NEXUS — AI-powered automated trading. Sign up with my link: ${referralLink}`;

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(referralLink);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch { /* clipboard unavailable */ }
  };

  const nativeShare = async () => {
    if (navigator.share) {
      try {
        await navigator.share({ title: "NEXUS AutoTrading", text: shareText, url: referralLink });
      } catch { /* user cancelled */ }
    } else {
      void copyLink();
    }
  };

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
          {sub && (
            <div className="rounded border border-nexus-border bg-nexus-panel p-4">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Current plan</div>
                  <div className="mt-1 text-lg font-semibold text-nexus-text">
                    {sub.plan?.name ?? "Starter"}
                  </div>
                </div>
                <span
                  className={`rounded px-2 py-1 text-[10px] font-semibold uppercase tracking-widest ${
                    sub.status === "active"
                      ? "bg-bull/10 text-bull"
                      : "bg-nexus-border/40 text-nexus-muted"
                  }`}
                >
                  {sub.status}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-nexus-muted">
                <div>
                  <span className="uppercase tracking-widest text-[9px]">Billing</span>
                  <div className="text-nexus-text">{sub.billing_cycle === "none" ? "—" : sub.billing_cycle}</div>
                </div>
                <div>
                  <span className="uppercase tracking-widest text-[9px]">Expires</span>
                  <div className="text-nexus-text">
                    {sub.expires_at ? new Date(sub.expires_at).toLocaleDateString() : "—"}
                  </div>
                </div>
                <div>
                  <span className="uppercase tracking-widest text-[9px]">Usage credits</span>
                  <div className="text-nexus-text">{sub.usage_credits}</div>
                </div>
                <div>
                  <span className="uppercase tracking-widest text-[9px]">Live execution</span>
                  <div className={sub.live_execution ? "text-bull" : "text-nexus-text"}>
                    {sub.live_execution ? "Enabled" : "Disabled"}
                  </div>
                </div>
              </div>
              <Link
                href="/pricing"
                className="mt-3 inline-block text-xs text-nexus-text underline hover:text-nexus-muted"
              >
                {sub.plan_slug === "starter" ? "Upgrade plan" : "Manage / renew plan"} →
              </Link>
            </div>
          )}
          {referrals?.referral_code && (
            <div className="rounded border border-nexus-border bg-nexus-panel p-4">
              <div className="flex items-center justify-between">
                <div>
                  <div className="text-[10px] uppercase tracking-widest text-nexus-muted">Refer &amp; earn</div>
                  <div className="mt-1 font-mono text-sm text-nexus-text">{referrals.referral_code}</div>
                </div>
                <div className="text-right">
                  <div className="text-lg font-semibold text-nexus-text">{referrals.count}</div>
                  <div className="text-[10px] uppercase tracking-widest text-nexus-muted">friends joined</div>
                </div>
              </div>
              <div className="mt-3 truncate rounded border border-nexus-border bg-nexus-bg px-2 py-1.5 font-mono text-[11px] text-nexus-muted">
                {referralLink}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={() => void nativeShare()}
                  className="btn-primary min-h-10 flex-1 rounded px-3 text-xs"
                >
                  {copied ? "Copied!" : "Share link"}
                </button>
                <button
                  type="button"
                  onClick={() => void copyLink()}
                  className="min-h-10 rounded border border-nexus-border px-3 text-xs text-nexus-text hover:bg-nexus-bg"
                >
                  Copy
                </button>
                <a
                  href={`https://wa.me/?text=${encodeURIComponent(shareText)}`}
                  target="_blank"
                  rel="noreferrer"
                  className="flex min-h-10 items-center rounded border border-nexus-border px-3 text-xs text-nexus-text hover:bg-nexus-bg"
                >
                  WhatsApp
                </a>
                <a
                  href={`https://t.me/share/url?url=${encodeURIComponent(referralLink)}&text=${encodeURIComponent("Trade with NEXUS — AI auto-trading")}`}
                  target="_blank"
                  rel="noreferrer"
                  className="flex min-h-10 items-center rounded border border-nexus-border px-3 text-xs text-nexus-text hover:bg-nexus-bg"
                >
                  Telegram
                </a>
              </div>
              <p className="mt-2 text-[10px] leading-4 text-nexus-muted">
                Friends who sign up with your link are attributed to you. Their activity is tracked
                in your referral count.
              </p>
            </div>
          )}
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
                className="btn-primary min-h-11 w-full rounded px-4 text-sm"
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
