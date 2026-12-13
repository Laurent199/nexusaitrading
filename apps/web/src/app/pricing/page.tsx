"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { api, getToken } from "@/lib/api";
import { useWsChannel } from "@/lib/ws";

interface Plan {
  slug: string;
  name: string;
  price_usd: number;
  interval: string;
  yearly_price_usd: number | null;
  yearly_discount_pct: number;
  live_accounts: number;
  demo_accounts: number;
  max_sessions: number;
  ai_tier: string;
  live_execution: boolean;
  priority_exec: boolean;
  telegram_alerts: boolean;
  api_access: boolean;
  support_level: string;
  features: string[];
}

interface TopupInfo {
  unit_price_usd: number;
  max_units: number;
  currency: string;
  network_warning: string;
}

interface PayAddress {
  id: string;
  currency: string;
  network: string;
  address: string;
  label: string | null;
}

interface Checkout {
  order_id: string;
  plan: string;
  amount_usd: number;
  crypto_amount: number | null;
  currency: string;
  pay_address: string;
  qr_svg: string;
  network_warning: string;
  expires_at: string | null;
  method?: string;
  note?: string;
  hosted_url?: string | null;
  provider?: string;
}

interface Subscription {
  plan_slug: string;
  status: string;
  expires_at: string | null;
  usage_credits: number;
}

const POPULAR = "elite";
const COUNTDOWN_SEC = 30 * 60;

const FAQ = [
  {
    q: "What happens if I cancel?",
    a: "Your plan stays active until the end of the paid period, then the account automatically downgrades to Starter. Live execution is disabled at expiry — demo analysis and paper trading remain free.",
  },
  {
    q: "Do you offer refunds?",
    a: "Crypto payments are final once confirmed on-chain. If a payment is still pending you can simply not send funds — the invoice expires automatically. Contact support for exceptional cases.",
  },
  {
    q: "Which networks do you support?",
    a: "USDT on the TRC-20 (Tron) network. Always verify the network shown at checkout — sending on the wrong network results in permanent loss of funds.",
  },
  {
    q: "How fast is activation?",
    a: "Fully automatic. Once the network confirms the payment, the webhook activates your plan within seconds — no approval needed.",
  },
  {
    q: "What is pay-per-usage?",
    a: "Top up execution credits anytime. Each automated trade consumes one credit. Credits never expire while your account is active.",
  },
];

function fmtLimit(n: number): string {
  return n < 0 ? "Unlimited" : String(n);
}

export default function PricingPage() {
  const [plans, setPlans] = useState<Plan[]>([]);
  const [addresses, setAddresses] = useState<PayAddress[]>([]);
  const [topup, setTopup] = useState<TopupInfo | null>(null);
  const [configured, setConfigured] = useState(true);
  const [yearly, setYearly] = useState(false);
  const [sub, setSub] = useState<Subscription | null>(null);
  const [checkout, setCheckout] = useState<Checkout | null>(null);
  const [payChoice, setPayChoice] = useState<{
    planSlug: string;
    cycle: "month" | "year";
    units: number;
  } | null>(null);
  const [topupUnits, setTopupUnits] = useState(10);
  const [secondsLeft, setSecondsLeft] = useState(COUNTDOWN_SEC);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [partnerCode, setPartnerCode] = useState<string | null>(null);
  const [partnerName, setPartnerName] = useState<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Partner referral code from ?ref=CODE — validate and show attribution
  useEffect(() => {
    const ref = new URLSearchParams(window.location.search).get("ref");
    if (!ref) return;
    const code = ref.trim().toLowerCase().slice(0, 40);
    api<{ name: string; code: string }>(`/billing/partner/${encodeURIComponent(code)}`)
      .then((p) => {
        setPartnerCode(p.code);
        setPartnerName(p.name);
      })
      .catch(() => {});
  }, []);

  const load = useCallback(async () => {
    try {
      const data = await api<{
        plans: Plan[];
        payment_addresses?: PayAddress[];
        topup: TopupInfo;
        configured: boolean;
      }>("/billing/plans");
      setPlans(data.plans);
      setAddresses(data.payment_addresses ?? []);
      setTopup(data.topup);
      setConfigured(data.configured);
    } catch {
      setError("Could not load plans");
    }
    if (getToken()) {
      api<Subscription>("/billing/subscription")
        .then(setSub)
        .catch(() => {});
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  // Real-time activation: refetch subscription when the webhook fires.
  const notif = useWsChannel<{ type?: string }>("notifications", Boolean(getToken()));
  useEffect(() => {
    if (notif?.type === "subscription_activated") load();
  }, [notif, load]);

  // Checkout countdown
  useEffect(() => {
    if (!checkout) return;
    setSecondsLeft(COUNTDOWN_SEC);
    timerRef.current = setInterval(() => {
      setSecondsLeft((s) => {
        if (s <= 1 && timerRef.current) clearInterval(timerRef.current);
        return s - 1;
      });
    }, 1000);
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
    };
  }, [checkout]);

  const startCheckout = async (
    planSlug: string,
    cycle: "month" | "year",
    units = 0,
    method: "auto" | "manual" = "auto",
    addressId?: string,
  ) => {
    setError(null);
    if (!getToken()) {
      window.location.href = "/login";
      return;
    }
    setBusy(planSlug);
    try {
      const res = await api<Checkout>("/billing/checkout", {
        method: "POST",
        body: JSON.stringify({
          plan_slug: planSlug,
          cycle,
          units,
          method,
          address_id: addressId ?? null,
          partner_code: partnerCode,
        }),
      });
      setCheckout(res);
      setPayChoice(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Checkout failed");
    } finally {
      setBusy(null);
    }
  };

  // If direct addresses exist, let the user pick the rail before checkout.
  const beginCheckout = (planSlug: string, cycle: "month" | "year", units = 0) => {
    if (addresses.length > 0) {
      setPayChoice({ planSlug, cycle, units });
    } else {
      void startCheckout(planSlug, cycle, units);
    }
  };

  const mm = String(Math.floor(secondsLeft / 60)).padStart(2, "0");
  const ss = String(secondsLeft % 60).padStart(2, "0");

  return (
    <div className="min-h-dvh bg-[#070b1f] px-4 py-10 text-white">
      <div className="mx-auto max-w-6xl">
        <div className="mb-2 flex items-center justify-between">
          <Link href="/" className="text-xs uppercase tracking-widest text-white/50 hover:text-white">
            ← NEXUS
          </Link>
          {sub && (
            <div className="rounded-full border border-emerald-400/30 bg-emerald-400/10 px-3 py-1 text-[11px] text-emerald-300">
              {sub.plan_slug.toUpperCase()}
              {sub.expires_at && sub.status === "active"
                ? ` · renews ${new Date(sub.expires_at).toLocaleDateString()}`
                : ""}
              {sub.usage_credits > 0 ? ` · ${sub.usage_credits} credits` : ""}
            </div>
          )}
        </div>

        <div className="mt-8 text-center">
          <h1 className="text-3xl font-bold sm:text-4xl">Choose your plan</h1>
          <p className="mt-2 text-sm text-white/60">
            Crypto payments only · instant automated activation · cancel anytime
          </p>

          {/* Monthly / Yearly toggle */}
          <div className="mt-6 inline-flex items-center gap-3 rounded-full border border-white/10 bg-white/5 p-1 backdrop-blur">
            <button
              onClick={() => setYearly(false)}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
                !yearly ? "bg-white text-[#070b1f]" : "text-white/60 hover:text-white"
              }`}
            >
              Monthly
            </button>
            <button
              onClick={() => setYearly(true)}
              className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
                yearly ? "bg-white text-[#070b1f]" : "text-white/60 hover:text-white"
              }`}
            >
              Yearly <span className="text-emerald-500">−20%</span>
            </button>
          </div>
        </div>

        {partnerName && (
          <div className="mx-auto mt-6 max-w-md rounded-lg border border-violet-400/30 bg-violet-400/10 px-4 py-2 text-center text-xs text-violet-300">
            Referred by <span className="font-semibold">{partnerName}</span>
          </div>
        )}

        {!configured && (
          <p className="mx-auto mt-6 max-w-md rounded-lg border border-amber-400/30 bg-amber-400/10 px-4 py-2 text-center text-xs text-amber-300">
            Payments are not configured on this deployment yet.
          </p>
        )}
        {error && (
          <p className="mx-auto mt-6 max-w-md rounded-lg border border-red-400/30 bg-red-400/10 px-4 py-2 text-center text-xs text-red-300">
            {error}
          </p>
        )}

        {/* Plan cards */}
        <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
          {plans.map((p) => {
            const popular = p.slug === POPULAR;
            const price = yearly && p.yearly_price_usd ? p.yearly_price_usd : p.price_usd;
            const perMonth = yearly && p.yearly_price_usd ? p.yearly_price_usd / 12 : p.price_usd;
            return (
              <div
                key={p.slug}
                className={`relative flex flex-col rounded-2xl border p-6 backdrop-blur-xl transition ${
                  popular
                    ? "border-cyan-400/60 bg-gradient-to-b from-cyan-400/10 to-transparent shadow-[0_0_40px_-8px_rgba(34,211,238,0.5)]"
                    : "border-white/10 bg-white/[0.04]"
                }`}
              >
                {popular && (
                  <span className="absolute -top-3 left-1/2 -translate-x-1/2 rounded-full bg-cyan-400 px-3 py-0.5 text-[10px] font-bold uppercase tracking-widest text-[#070b1f]">
                    Most Popular
                  </span>
                )}
                <div className="text-sm font-semibold uppercase tracking-widest text-white/70">
                  {p.name}
                </div>
                <div className="mt-3 flex items-baseline gap-1">
                  <span className="text-4xl font-bold">${price.toFixed(0)}</span>
                  <span className="text-xs text-white/50">
                    USDT/{yearly ? "yr" : "mo"}
                  </span>
                </div>
                {yearly && p.yearly_price_usd && (
                  <div className="text-[11px] text-emerald-400">
                    ${perMonth.toFixed(2)}/mo billed yearly
                  </div>
                )}
                <ul className="mt-5 flex-1 space-y-2 text-xs text-white/70">
                  {p.features.map((f) => (
                    <li key={f} className="flex gap-2">
                      <span className="text-emerald-400">✓</span> {f}
                    </li>
                  ))}
                  <li className="flex gap-2 text-white/40">
                    <span>·</span> {fmtLimit(p.live_accounts)} live ·{" "}
                    {fmtLimit(p.max_sessions)} sessions · {p.ai_tier} AI
                  </li>
                </ul>
                <button
                  disabled={!configured || busy !== null || p.slug === "starter"}
                  onClick={() =>
                    beginCheckout(p.slug, yearly ? "year" : "month")
                  }
                  className={`mt-6 w-full rounded-lg py-2 text-xs font-bold uppercase tracking-widest transition ${
                    popular
                      ? "bg-cyan-400 text-[#070b1f] hover:bg-cyan-300"
                      : "border border-white/20 text-white hover:border-white/50 hover:bg-white/5"
                  } disabled:cursor-not-allowed disabled:opacity-40`}
                >
                  {p.slug === "starter" ? "Current free tier" : busy === p.slug ? "…" : "Get Started"}
                </button>
              </div>
            );
          })}
        </div>

        {/* Top-up */}
        {topup && (
          <div className="mx-auto mt-8 max-w-2xl rounded-2xl border border-white/10 bg-white/[0.04] p-6 backdrop-blur-xl">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <div className="text-sm font-semibold uppercase tracking-widest text-white/80">
                  Pay-Per-Usage Top-Up
                </div>
                <p className="mt-1 text-xs text-white/50">
                  ${topup.unit_price_usd.toFixed(2)} USDT per automated execution · credits never expire
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={1}
                  max={topup.max_units}
                  value={topupUnits}
                  onChange={(e) => setTopupUnits(Math.max(1, Math.min(topup.max_units, +e.target.value || 1)))}
                  className="w-20 rounded-lg border border-white/15 bg-white/5 px-3 py-2 text-sm text-white"
                />
                <button
                  disabled={!configured || busy !== null}
                  onClick={() => beginCheckout("topup", "month", topupUnits)}
                  className="rounded-lg bg-emerald-400 px-5 py-2 text-xs font-bold uppercase tracking-widest text-[#070b1f] hover:bg-emerald-300 disabled:opacity-40"
                >
                  Buy {topupUnits} credits
                </button>
              </div>
            </div>
          </div>
        )}

        {/* FAQ */}
        <div className="mx-auto mt-14 max-w-3xl">
          <h2 className="text-center text-lg font-semibold">FAQ</h2>
          <div className="mt-6 space-y-3">
            {FAQ.map((f) => (
              <details
                key={f.q}
                className="group rounded-xl border border-white/10 bg-white/[0.03] px-5 py-4 backdrop-blur"
              >
                <summary className="cursor-pointer text-sm font-medium text-white/90">
                  {f.q}
                </summary>
                <p className="mt-2 text-xs leading-relaxed text-white/60">{f.a}</p>
              </details>
            ))}
          </div>
        </div>
      </div>

      {/* Payment method chooser */}
      {payChoice && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-white/10 bg-[#0b1026] p-6 shadow-2xl">
            <div className="text-lg font-bold">Choose payment method</div>
            <p className="mt-1 text-xs text-white/50">
              {payChoice.planSlug === "topup"
                ? `Usage top-up · ${payChoice.units} credits`
                : payChoice.planSlug}
            </p>
            <div className="mt-5 space-y-2">
              {configured && (
                <button
                  onClick={() =>
                    void startCheckout(payChoice.planSlug, payChoice.cycle, payChoice.units)
                  }
                  className="w-full rounded-lg border border-cyan-400/40 bg-cyan-400/10 px-4 py-3 text-left text-sm font-semibold text-cyan-300 hover:bg-cyan-400/20"
                >
                  Automatic crypto payment
                  <span className="block text-[11px] font-normal text-white/50">
                    Invoice with QR code · activates instantly on confirmation
                  </span>
                </button>
              )}
              {addresses.map((a) => (
                <button
                  key={a.id}
                  onClick={() =>
                    void startCheckout(
                      payChoice.planSlug,
                      payChoice.cycle,
                      payChoice.units,
                      "manual",
                      a.id,
                    )
                  }
                  className="w-full rounded-lg border border-white/15 bg-white/5 px-4 py-3 text-left text-sm font-semibold text-white hover:border-emerald-400/50 hover:bg-emerald-400/10"
                >
                  Direct transfer — {a.currency.toUpperCase()} ({a.network.toUpperCase()})
                  {a.label ? ` · ${a.label}` : ""}
                  <span className="block truncate font-mono text-[10px] font-normal text-white/40">
                    {a.address}
                  </span>
                </button>
              ))}
            </div>
            <button
              onClick={() => setPayChoice(null)}
              className="mt-4 w-full rounded-lg border border-white/15 py-2 text-xs text-white/70 hover:bg-white/5"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Checkout modal */}
      {checkout && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl border border-white/10 bg-[#0b1026] p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <div>
                <div className="text-lg font-bold">Complete payment</div>
                <div className="text-xs text-white/50">{checkout.plan}</div>
              </div>
              <div
                className={`rounded-lg px-2.5 py-1 font-mono text-sm font-bold ${
                  checkout.method === "manual"
                    ? "text-amber-400"
                    : secondsLeft < 300
                      ? "text-red-400"
                      : "text-emerald-400"
                }`}
              >
                {checkout.method === "manual" ? "MANUAL" : `${mm}:${ss}`}
              </div>
            </div>

            <div className="mt-4 rounded-xl border border-red-400/40 bg-red-400/10 p-3 text-[11px] font-semibold leading-relaxed text-red-300">
              ⚠ {checkout.network_warning}
            </div>

            <div className="mt-4 flex items-center gap-5">
              {checkout.qr_svg && (
                <div
                  className="shrink-0 rounded-lg bg-white p-2 [&>svg]:h-28 [&>svg]:w-28"
                  dangerouslySetInnerHTML={{ __html: checkout.qr_svg }}
                />
              )}
              <div className="min-w-0 flex-1 space-y-2 text-xs">
                <div>
                  <div className="text-white/50">Amount due</div>
                  <div className="font-mono text-lg font-bold text-white">
                    {checkout.method === "manual"
                      ? `≈ $${checkout.amount_usd.toFixed(2)} USD`
                      : `${checkout.crypto_amount ?? "—"} ${checkout.currency.toUpperCase()}`}
                  </div>
                  {checkout.method !== "manual" && (
                    <div className="text-white/40">${checkout.amount_usd.toFixed(2)} USD</div>
                  )}
                </div>
                <div>
                  <div className="text-white/50">Send to address</div>
                  <div className="break-all font-mono text-[11px] text-cyan-300">
                    {checkout.pay_address}
                  </div>
                </div>
              </div>
            </div>

            <p className="mt-4 text-[11px] leading-relaxed text-white/50">
              {checkout.method === "manual"
                ? checkout.note ??
                  "Send the payment, then wait — an admin will verify it on-chain and activate your plan. This page updates automatically."
                : "Activation is automatic — this page updates the moment the payment confirms. Do not close this window; the timer shows the invoice validity."}
            </p>
            {checkout.hosted_url && (
              <a
                href={checkout.hosted_url}
                target="_blank"
                rel="noreferrer"
                className="mt-4 block w-full rounded-lg bg-cyan-400 py-2.5 text-center text-xs font-bold uppercase tracking-widest text-[#070b1f] hover:bg-cyan-300"
              >
                Open secure checkout ↗
              </a>
            )}
            <button
              onClick={() => setCheckout(null)}
              className="mt-4 w-full rounded-lg border border-white/15 py-2 text-xs text-white/70 hover:bg-white/5"
            >
              I've sent the payment — keep waiting
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
