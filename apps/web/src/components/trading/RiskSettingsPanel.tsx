"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

interface AccountSummary {
  id: string;
  platform: string;
  broker_name: string | null;
  account_reference: string | null;
  environment: string;
}

interface RiskSettings {
  account_id: string;
  enabled: boolean;
  max_risk_percent: number;
  max_daily_loss_percent: number;
  max_open_positions: number;
  require_confirmation: boolean;
  probability_threshold: number;
}

interface RiskFormValues {
  maxRiskPercent: string;
  dailyLossLimitPercent: string;
  maxOpenPositions: string;
  requireConfirmation: boolean;
  probabilityThreshold: string;
}

const DEFAULTS: RiskFormValues = {
  maxRiskPercent: "0.5",
  dailyLossLimitPercent: "2",
  maxOpenPositions: "3",
  requireConfirmation: true,
  probabilityThreshold: "75",
};

const formFromSettings = (settings: RiskSettings): RiskFormValues => ({
  maxRiskPercent: String(settings.max_risk_percent),
  dailyLossLimitPercent: String(settings.max_daily_loss_percent),
  maxOpenPositions: String(settings.max_open_positions),
  requireConfirmation: settings.require_confirmation,
  probabilityThreshold: String(settings.probability_threshold),
});

export default function RiskSettingsPanel({ account }: { account: AccountSummary }) {
  const [values, setValues] = useState<RiskFormValues | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api<RiskSettings>(`/accounts/settings/${account.id}`)
      .then((settings) => {
        if (active) setValues(formFromSettings(settings));
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(requestError instanceof Error ? requestError.message : "Could not load risk settings");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [account.id]);

  const accountName = [
    account.platform.toUpperCase(),
    account.broker_name,
    account.account_reference,
    account.environment,
  ]
    .filter(Boolean)
    .join(" · ");

  const save = async (nextValues: RiskFormValues | null = values, reset = false) => {
    if (!nextValues) return;
    const maxRisk = Number(nextValues.maxRiskPercent);
    const dailyLoss = Number(nextValues.dailyLossLimitPercent);
    const maxPositions = Number(nextValues.maxOpenPositions);
    const probThreshold = Number(nextValues.probabilityThreshold);

    if (!nextValues.maxRiskPercent.trim() || !Number.isFinite(maxRisk) || maxRisk < 0.1 || maxRisk > 100) {
      setError("Max risk per trade must be between 0.1% and 100%.");
      return;
    }
    if (!nextValues.dailyLossLimitPercent.trim() || !Number.isFinite(dailyLoss) || dailyLoss < 0 || dailyLoss > 100) {
      setError("Daily loss limit must be between 0% and 100%.");
      return;
    }
    if (!nextValues.maxOpenPositions.trim() || !Number.isInteger(maxPositions) || maxPositions < 1 || maxPositions > 100) {
      setError("Max open positions must be a whole number between 1 and 100.");
      return;
    }
    if (!nextValues.probabilityThreshold.trim() || !Number.isFinite(probThreshold) || probThreshold < 0 || probThreshold > 100) {
      setError("Probability threshold must be between 0% and 100%.");
      return;
    }

    setSaving(true);
    setError(null);
    try {
      const saved = await api<RiskSettings>(`/accounts/settings/${account.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          max_risk_percent: maxRisk,
          max_daily_loss_percent: dailyLoss,
          max_open_positions: maxPositions,
          require_confirmation: nextValues.requireConfirmation,
          probability_threshold: probThreshold,
        }),
      });
      setValues(formFromSettings(saved));
      setToast(`Risk settings updated for ${accountName}`);
      window.setTimeout(() => setToast(null), 3500);
      setResetOpen(false);
      if (reset) setError(null);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save risk settings");
    } finally {
      setSaving(false);
    }
  };

  const update = (patch: Partial<RiskFormValues>) => {
    setValues((current) => (current ? { ...current, ...patch } : current));
    setError(null);
  };

  const confirmReset = () => {
    void save(DEFAULTS, true);
  };

  if (loading) {
    return <p className="py-8 text-center text-sm text-nexus-muted">Loading risk settings…</p>;
  }

  if (!values) {
    return <p role="alert" className="rounded border border-bear/40 bg-bear/5 p-4 text-sm text-bear">{error ?? "Risk settings are unavailable."}</p>;
  }

  return (
    <section className="relative space-y-4" aria-labelledby="risk-settings-title">
      {toast && (
        <div role="status" aria-live="polite" className="fixed right-4 top-16 z-50 max-w-[calc(100vw-2rem)] rounded border border-bull/50 bg-nexus-panel px-4 py-3 text-sm text-bull shadow-xl">
          {toast}
        </div>
      )}

      <div className="rounded border border-nexus-border bg-nexus-panel p-4 sm:p-5">
        <div className="border-b border-nexus-border pb-4">
          <h2 id="risk-settings-title" className="text-base font-semibold text-nexus-text">Risk Management</h2>
          <p className="mt-1 text-sm text-nexus-muted">Limits apply to this trading account.</p>
          <div className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs">
            <span className="text-nexus-muted">Editing account</span>
            <span className="font-mono font-semibold text-nexus-text">{accountName || account.id}</span>
            <span className="font-mono text-[10px] text-nexus-muted">ID {account.id}</span>
          </div>
        </div>

        {error && <p role="alert" className="mt-4 rounded border border-bear/40 bg-bear/5 p-3 text-sm text-bear">{error}</p>}

        <div className="mt-4 grid gap-4 md:grid-cols-2">
          <label className="block rounded border border-nexus-border/70 bg-nexus-bg p-4" htmlFor="max-risk-percent">
            <span className="text-sm font-medium text-nexus-text">Max Risk % (Per Trade)</span>
            <input
              id="max-risk-percent"
              type="number"
              min="0.1"
              max="100"
              step="0.1"
              required
              value={values.maxRiskPercent}
              onChange={(event) => update({ maxRiskPercent: event.target.value })}
              className="mt-2 w-full rounded border border-nexus-border bg-nexus-panel px-3 font-mono text-sm text-nexus-text outline-none focus:border-bull"
            />
            <span className="mt-2 block text-xs leading-5 text-nexus-muted">The maximum percentage of account equity risked on a single trade.</span>
          </label>

          <label className="block rounded border border-nexus-border/70 bg-nexus-bg p-4" htmlFor="daily-loss-limit">
            <span className="text-sm font-medium text-nexus-text">Daily Loss Limit %</span>
            <input
              id="daily-loss-limit"
              type="number"
              min="0"
              max="100"
              step="0.1"
              required
              value={values.dailyLossLimitPercent}
              onChange={(event) => update({ dailyLossLimitPercent: event.target.value })}
              className="mt-2 w-full rounded border border-nexus-border bg-nexus-panel px-3 font-mono text-sm text-nexus-text outline-none focus:border-bull"
            />
            <span className="mt-2 block text-xs leading-5 text-nexus-muted">Trading halts for the day when realized losses reach this percentage of account equity. Set 0 to disable the limit.</span>
          </label>

          <label className="block rounded border border-nexus-border/70 bg-nexus-bg p-4" htmlFor="max-open-positions">
            <span className="text-sm font-medium text-nexus-text">Max Open Positions</span>
            <input
              id="max-open-positions"
              type="number"
              min="1"
              max="100"
              step="1"
              required
              value={values.maxOpenPositions}
              onChange={(event) => update({ maxOpenPositions: event.target.value })}
              className="mt-2 w-full rounded border border-nexus-border bg-nexus-panel px-3 font-mono text-sm text-nexus-text outline-none focus:border-bull"
            />
            <span className="mt-2 block text-xs leading-5 text-nexus-muted">The maximum number of simultaneous filled trades allowed on this account.</span>
          </label>

          <label className="block rounded border border-nexus-border/70 bg-nexus-bg p-4" htmlFor="probability-threshold">
            <span className="text-sm font-medium text-nexus-text">Probability Threshold %</span>
            <input
              id="probability-threshold"
              type="number"
              min="0"
              max="100"
              step="1"
              required
              value={values.probabilityThreshold}
              onChange={(event) => update({ probabilityThreshold: event.target.value })}
              className="mt-2 w-full rounded border border-nexus-border bg-nexus-panel px-3 font-mono text-sm text-nexus-text outline-none focus:border-bull"
            />
            <span className="mt-2 block text-xs leading-5 text-nexus-muted">Minimum win probability score required for auto-execution. Only pairs scoring above this threshold will trigger automated trades.</span>
          </label>

          <div className="rounded border border-nexus-border/70 bg-nexus-bg p-4">
            <span className="text-sm font-medium text-nexus-text">Confirmation Mode</span>
            <button
              type="button"
              role="switch"
              aria-checked={values.requireConfirmation}
              onClick={() => update({ requireConfirmation: !values.requireConfirmation })}
              className="mt-2 flex min-h-11 w-full items-center justify-between gap-3 rounded border border-nexus-border bg-nexus-panel px-3 text-left"
            >
              <span className="text-sm text-nexus-text">Require manual confirmation</span>
              <span className={`relative h-6 w-11 shrink-0 rounded-full transition-colors ${values.requireConfirmation ? "bg-bull" : "bg-nexus-border"}`}>
                <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white transition-transform ${values.requireConfirmation ? "translate-x-5" : "translate-x-0.5"}`} />
              </span>
            </button>
            <span className="mt-2 block text-xs leading-5 text-nexus-muted">When enabled, automated orders are blocked until a person confirms them. Manual orders remain user-initiated.</span>
          </div>
        </div>

        <div className="mt-5 flex flex-col-reverse gap-2 border-t border-nexus-border pt-4 sm:flex-row sm:justify-between">
          <button
            type="button"
            onClick={() => setResetOpen(true)}
            disabled={saving}
            className="min-h-11 rounded border border-nexus-border px-4 text-sm text-nexus-muted transition hover:border-warn hover:text-nexus-text disabled:opacity-50"
          >
            Reset to Defaults
          </button>
          <button
            type="button"
            onClick={() => void save()}
            disabled={saving}
            className="btn-primary flex min-h-11 items-center justify-center gap-2 rounded px-5 text-sm disabled:cursor-wait"
          >
            {saving && <span aria-hidden="true" className="h-4 w-4 animate-spin rounded-full border-2 border-white/40 border-t-white" />}
            {saving ? "Saving Settings…" : "Save Settings"}
          </button>
        </div>
      </div>

      {resetOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => setResetOpen(false)}>
          <section role="dialog" aria-modal="true" aria-labelledby="reset-title" className="w-full max-w-sm rounded border border-nexus-border bg-nexus-panel p-5 shadow-2xl" onClick={(event) => event.stopPropagation()}>
            <h3 id="reset-title" className="text-base font-semibold text-nexus-text">Reset risk settings?</h3>
            <p className="mt-2 text-sm leading-5 text-nexus-muted">This restores the default risk limits for {accountName || "this account"}.</p>
            <div className="mt-5 flex gap-2">
              <button type="button" onClick={() => setResetOpen(false)} className="min-h-11 flex-1 rounded border border-nexus-border px-3 text-sm text-nexus-text">Cancel</button>
              <button type="button" onClick={confirmReset} disabled={saving} className="min-h-11 flex-1 rounded bg-warn px-3 text-sm font-semibold text-nexus-bg disabled:opacity-50">Reset Settings</button>
            </div>
          </section>
        </div>
      )}
    </section>
  );
}
