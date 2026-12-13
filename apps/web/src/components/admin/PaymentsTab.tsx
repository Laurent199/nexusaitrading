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
  created_at: string | null;
  paid_at: string | null;
}

export default function PaymentsTab({ flash, run, busy }: TabProps) {
  const addresses = useAdminData<PaymentAddressRow[]>("/admin/payment-addresses");
  const payments = useAdminData<PaymentRow[]>("/admin/payments?status=pending");
  const allPayments = useAdminData<PaymentRow[]>("/admin/payments?limit=100");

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

  const inputCls =
    "w-full rounded border border-nexus-border bg-nexus-bg px-2 py-1.5 text-xs text-nexus-text";

  return (
    <div className="space-y-4">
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
