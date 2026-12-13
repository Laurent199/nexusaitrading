"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import {
  ActionBtn,
  Badge,
  Card,
  fmtTime,
  statusTone,
  Td,
  Th,
  useAdminData,
  type TabProps,
} from "./AdminClient";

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
  partner_code?: string | null;
  created_at: string | null;
  paid_at: string | null;
}

interface PartnerRow {
  id: string;
  name: string;
  code: string;
  contact_email: string | null;
  commission_pct: number;
  status: string;
  notes: string | null;
}

interface PartnerReport {
  partner: PartnerRow;
  payments_count: number;
  finished_count: number;
  gross_usd: number;
  pending_usd: number;
  commission_pct: number;
  commission_owed_usd: number;
  referral_url: string;
}

export default function PaymentsTab({ flash, run, busy }: TabProps) {
  const addresses = useAdminData<PaymentAddressRow[]>("/admin/payment-addresses");
  const payments = useAdminData<PaymentRow[]>("/admin/payments?status=pending");
  const allPayments = useAdminData<PaymentRow[]>("/admin/payments?limit=100");
  const partners = useAdminData<PartnerRow[]>("/admin/partners");
  const [partnerReport, setPartnerReport] = useState<PartnerReport | null>(null);
  const [pName, setPName] = useState("");
  const [pCode, setPCode] = useState("");
  const [pEmail, setPEmail] = useState("");
  const [pPct, setPPct] = useState("25");

  const [fCurrency, setFCurrency] = useState("usdt");
  const [fNetwork, setFNetwork] = useState("trc20");
  const [fAddress, setFAddress] = useState("");
  const [fLabel, setFLabel] = useState("");

  const addAddress = () =>
    run(async () => {
      await api("/admin/payment-addresses", {
        method: "POST",
        body: JSON.stringify({
          currency: fCurrency,
          network: fNetwork,
          address: fAddress,
          label: fLabel || null,
        }),
      });
      setFAddress("");
      setFLabel("");
      await addresses.reload();
    }, "Payment address added");

  const toggleAddress = (a: PaymentAddressRow) =>
    run(async () => {
      await api(`/admin/payment-addresses/${a.id}`, {
        method: "PATCH",
        body: JSON.stringify({ enabled: !a.enabled }),
      });
      await addresses.reload();
    }, `${a.currency.toUpperCase()} ${a.network.toUpperCase()} ${a.enabled ? "disabled" : "enabled"}`);

  const removeAddress = (a: PaymentAddressRow) => {
    if (!window.confirm(`Remove ${a.currency.toUpperCase()} ${a.network.toUpperCase()} address ${a.address.slice(0, 14)}…?`)) return;
    void run(async () => {
      await api(`/admin/payment-addresses/${a.id}`, { method: "DELETE" });
      await addresses.reload();
    }, "Address removed");
  };

  const confirmPayment = (p: PaymentRow) => {
    const tx = window.prompt(`Confirm payment ${p.order_id}?\nEnter tx hash (optional):`, "");
    if (tx === null) return;
    void run(async () => {
      await api(`/admin/payments/${p.id}/confirm`, {
        method: "POST",
        body: JSON.stringify({ tx_hash: tx || null }),
      });
      await payments.reload();
      await allPayments.reload();
    }, `Payment ${p.order_id} confirmed — plan activated`);
  };

  const rejectPayment = (p: PaymentRow) => {
    if (!window.confirm(`Reject payment ${p.order_id}?`)) return;
    void run(async () => {
      await api(`/admin/payments/${p.id}/reject`, { method: "POST" });
      await payments.reload();
      await allPayments.reload();
    }, "Payment rejected");
  };

  const addPartner = () =>
    run(async () => {
      await api("/admin/partners", {
        method: "POST",
        body: JSON.stringify({
          name: pName,
          code: pCode,
          contact_email: pEmail || null,
          commission_pct: parseFloat(pPct) || 25,
        }),
      });
      setPName(""); setPCode(""); setPEmail(""); setPPct("25");
      await partners.reload();
    }, "Partner created — share their referral link");

  const togglePartner = (p: PartnerRow) =>
    run(async () => {
      await api(`/admin/partners/${p.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status: p.status === "active" ? "disabled" : "active" }),
      });
      await partners.reload();
    }, `Partner ${p.code} ${p.status === "active" ? "disabled" : "enabled"}`);

  const viewReport = async (p: PartnerRow) => {
    try {
      setPartnerReport(await api<PartnerReport>(`/admin/partners/${p.id}/report`));
    } catch (e) {
      flash(e instanceof Error ? e.message : "Failed to load report");
    }
  };

  const removePartner = (p: PartnerRow) => {
    if (!window.confirm(`Delete partner "${p.name}" (${p.code})? Their past payments keep the attribution.`)) return;
    void run(async () => {
      await api(`/admin/partners/${p.id}`, { method: "DELETE" });
      await partners.reload();
    }, "Partner deleted");
  };

  const inputCls =
    "w-full rounded border border-nexus-border bg-nexus-bg px-2 py-1.5 text-xs text-nexus-text";

  return (
    <div className="space-y-4">
      <Card title="Partners & Referrals">
        <p className="mb-3 text-[11px] text-nexus-muted">
          Give each broker a unique code. Their referral link is{" "}
          <code className="text-nexus-text">/pricing?ref=CODE</code> — every payment made through
          it is attributed to them and accrues commission on finished payments.
        </p>
        {partners.data && partners.data.length > 0 && (
          <div className="mb-4 overflow-x-auto">
            <table className="w-full min-w-[640px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>Name</Th>
                  <Th>Code</Th>
                  <Th>Contact</Th>
                  <Th>Commission</Th>
                  <Th>Status</Th>
                  <Th right>Actions</Th>
                </tr>
              </thead>
              <tbody>
                {partners.data.map((p) => (
                  <tr key={p.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td>{p.name}</Td>
                    <Td mono>{p.code}</Td>
                    <Td>{p.contact_email ?? "—"}</Td>
                    <Td mono>{p.commission_pct}%</Td>
                    <Td><Badge tone={p.status === "active" ? "bull" : "bear"}>{p.status}</Badge></Td>
                    <Td right>
                      <div className="flex justify-end gap-1.5">
                        <ActionBtn onClick={() => void viewReport(p)}>Report</ActionBtn>
                        <ActionBtn tone={p.status === "active" ? "warn" : "bull"} disabled={busy} onClick={() => void togglePartner(p)}>
                          {p.status === "active" ? "Disable" : "Enable"}
                        </ActionBtn>
                        <ActionBtn tone="bear" disabled={busy} onClick={() => removePartner(p)}>
                          Delete
                        </ActionBtn>
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="grid gap-2 sm:grid-cols-[1fr_140px_180px_90px_auto]">
          <input className={inputCls} placeholder="Partner / broker name" value={pName} onChange={(e) => setPName(e.target.value)} />
          <input className={`${inputCls} font-mono`} placeholder="code" value={pCode} onChange={(e) => setPCode(e.target.value)} />
          <input className={inputCls} placeholder="Contact email (opt)" value={pEmail} onChange={(e) => setPEmail(e.target.value)} />
          <input className={inputCls} placeholder="%" value={pPct} onChange={(e) => setPPct(e.target.value)} />
          <ActionBtn tone="bull" disabled={busy || pName.trim().length < 2 || pCode.trim().length < 2} onClick={() => void addPartner()}>
            Add
          </ActionBtn>
        </div>
        {partnerReport && (
          <div className="mt-4 rounded border border-nexus-border bg-nexus-bg p-3">
            <div className="flex items-center justify-between">
              <div className="text-sm font-semibold text-nexus-text">
                {partnerReport.partner.name} <span className="font-mono text-nexus-muted">({partnerReport.partner.code})</span>
              </div>
              <button className="text-xs text-nexus-muted underline" onClick={() => setPartnerReport(null)}>Close</button>
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
              <div><div className="text-nexus-muted">Payments</div><div className="font-mono text-nexus-text">{partnerReport.payments_count}</div></div>
              <div><div className="text-nexus-muted">Finished</div><div className="font-mono text-nexus-text">{partnerReport.finished_count}</div></div>
              <div><div className="text-nexus-muted">Gross revenue</div><div className="font-mono text-nexus-text">${partnerReport.gross_usd.toFixed(2)}</div></div>
              <div><div className="text-nexus-muted">Commission owed ({partnerReport.commission_pct}%)</div><div className="font-mono text-bull">${partnerReport.commission_owed_usd.toFixed(2)}</div></div>
            </div>
            <div className="mt-2 font-mono text-[10px] text-nexus-muted">
              Referral link: /pricing?ref={partnerReport.partner.code}
            </div>
          </div>
        )}
      </Card>
      <Card title="Crypto Payment Addresses">
        <p className="mb-3 text-[11px] text-nexus-muted">
          Enabled addresses appear as direct-pay options on the pricing page. Users send crypto
          to these addresses; confirm their payment below once it lands on-chain.
        </p>
        {addresses.data && addresses.data.length > 0 && (
          <div className="mb-4 overflow-x-auto">
            <table className="w-full min-w-[640px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>Currency</Th>
                  <Th>Network</Th>
                  <Th>Address</Th>
                  <Th>Label</Th>
                  <Th>Status</Th>
                  <Th right>Actions</Th>
                </tr>
              </thead>
              <tbody>
                {addresses.data.map((a) => (
                  <tr key={a.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td mono className="uppercase">{a.currency}</Td>
                    <Td mono className="uppercase">{a.network}</Td>
                    <Td mono className="max-w-[220px] truncate">{a.address}</Td>
                    <Td>{a.label ?? "—"}</Td>
                    <Td><Badge tone={a.enabled ? "bull" : "bear"}>{a.enabled ? "enabled" : "disabled"}</Badge></Td>
                    <Td right>
                      <div className="flex justify-end gap-1.5">
                        <ActionBtn tone={a.enabled ? "warn" : "bull"} disabled={busy} onClick={() => void toggleAddress(a)}>
                          {a.enabled ? "Disable" : "Enable"}
                        </ActionBtn>
                        <ActionBtn tone="bear" disabled={busy} onClick={() => removeAddress(a)}>
                          Delete
                        </ActionBtn>
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="grid gap-2 sm:grid-cols-[110px_110px_1fr_140px_auto]">
          <input className={inputCls} placeholder="usdt" value={fCurrency} onChange={(e) => setFCurrency(e.target.value)} />
          <input className={inputCls} placeholder="trc20" value={fNetwork} onChange={(e) => setFNetwork(e.target.value)} />
          <input className={`${inputCls} font-mono`} placeholder="Wallet address" value={fAddress} onChange={(e) => setFAddress(e.target.value)} />
          <input className={inputCls} placeholder="Label (opt)" value={fLabel} onChange={(e) => setFLabel(e.target.value)} />
          <ActionBtn tone="bull" disabled={busy || fAddress.trim().length < 8} onClick={() => void addAddress()}>
            Add
          </ActionBtn>
        </div>
      </Card>

      <Card
        title={`Pending Payments (${payments.data?.length ?? 0})`}
        action={
          <ActionBtn onClick={() => { void payments.reload(); void allPayments.reload(); }} disabled={busy}>
            Refresh
          </ActionBtn>
        }
      >
        {!payments.data || payments.data.length === 0 ? (
          <p className="text-xs text-nexus-muted">No pending payments.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>User</Th>
                  <Th>Plan</Th>
                  <Th>Amount</Th>
                  <Th>Method</Th>
                  <Th>Address</Th>
                  <Th>Created</Th>
                  <Th right>Actions</Th>
                </tr>
              </thead>
              <tbody>
                {payments.data.map((p) => (
                  <tr key={p.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td mono>{p.user_email ?? p.user_id.slice(0, 8)}</Td>
                    <Td>{p.plan_slug} <span className="text-nexus-muted">({p.billing_cycle})</span></Td>
                    <Td mono>${p.amount_usd.toFixed(2)}</Td>
                    <Td><Badge tone={p.method === "manual" ? "warn" : "muted"}>{p.method}</Badge></Td>
                    <Td mono className="max-w-[160px] truncate">{p.pay_address ?? "—"}</Td>
                    <Td mono>{fmtTime(p.created_at)}</Td>
                    <Td right>
                      <div className="flex justify-end gap-1.5">
                        <ActionBtn tone="bull" disabled={busy} onClick={() => confirmPayment(p)}>
                          Confirm
                        </ActionBtn>
                        <ActionBtn tone="bear" disabled={busy} onClick={() => rejectPayment(p)}>
                          Reject
                        </ActionBtn>
                      </div>
                    </Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="mt-3 text-[11px] text-nexus-muted">
          Confirm only after verifying the transaction on-chain. Confirmation activates the
          user&apos;s plan instantly and sends them a notification.
        </p>
      </Card>

      <Card title="Recent Payments">
        {!allPayments.data || allPayments.data.length === 0 ? (
          <p className="text-xs text-nexus-muted">No payments yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead>
                <tr className="border-b border-nexus-border">
                  <Th>User</Th>
                  <Th>Plan</Th>
                  <Th>Amount</Th>
                  <Th>Method</Th>
                  <Th>Partner</Th>
                  <Th>Status</Th>
                  <Th>Tx</Th>
                  <Th>Time</Th>
                </tr>
              </thead>
              <tbody>
                {allPayments.data.slice(0, 25).map((p) => (
                  <tr key={p.id} className="border-b border-nexus-border/50 last:border-0">
                    <Td mono>{p.user_email ?? p.user_id.slice(0, 8)}</Td>
                    <Td>{p.plan_slug}</Td>
                    <Td mono>${p.amount_usd.toFixed(2)}</Td>
                    <Td>{p.method}</Td>
                    <Td mono>{p.partner_code ?? "—"}</Td>
                    <Td><Badge tone={statusTone(p.status)}>{p.status}</Badge></Td>
                    <Td mono className="max-w-[120px] truncate">{p.tx_hash ?? "—"}</Td>
                    <Td mono>{fmtTime(p.paid_at ?? p.created_at)}</Td>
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
