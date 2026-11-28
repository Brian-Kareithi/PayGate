"use client";

import { useCallback, useEffect, useState } from "react";
import { formatKes } from "@/lib/products";
import StatusBadge from "./StatusBadge";

type Payment = {
  id: string;
  status: string;
  amount: number;
  phone: string;
  account_reference: string;
  mpesa_receipt: string | null;
  result_desc: string | null;
  created_at: string;
};

type Webhook = {
  deliveryId: string;
  event: string;
  receivedAt: string;
  signatureValid: boolean;
  duplicate: boolean;
  payload: unknown;
};

const FILTERS = [
  { value: "all", label: "All" },
  { value: "pending", label: "Waiting" },
  { value: "succeeded", label: "Paid" },
  { value: "failed", label: "Failed" },
  { value: "expired", label: "Expired" },
];

export default function Orders() {
  const [filter, setFilter] = useState("all");
  const [payments, setPayments] = useState<Payment[]>([]);
  const [webhooks, setWebhooks] = useState<Webhook[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const q = filter === "all" ? "" : `?status=${filter}`;
      const [pRes, wRes] = await Promise.all([fetch(`/api/payments${q}`), fetch("/api/webhooks/paygate")]);
      const p = await pRes.json();
      if (!pRes.ok) throw new Error(p.error ?? `Couldn't load payments (${pRes.status})`);
      setPayments(p);
      setWebhooks(await wRes.json());
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't load payments");
    } finally {
      setLoading(false);
    }
  }, [filter]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    refresh();
    const t = setInterval(refresh, 5000);
    return () => clearInterval(t);
  }, [refresh]);

  const paidTotal = payments.filter((p) => p.status === "succeeded").reduce((s, p) => s + p.amount, 0);

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_380px] fit:min-h-0 fit:flex-1 fit:grid-rows-[auto_minmax(0,1fr)]">
      <section className="flex flex-wrap items-end justify-between gap-4 rounded-3xl bg-card px-6 py-5 shadow-float sm:px-7 sm:py-6 lg:col-span-2">
        <div>
          <h1 className="text-3xl leading-[1.05] font-extrabold tracking-tight sm:text-4xl">Payments</h1>
          <p className="mt-2 text-muted">
            {payments.length > 0
              ? `${payments.length} shown, ${formatKes(paidTotal)} paid. Updates every 5 seconds.`
              : "Everything PayGate has for this shop. Updates every 5 seconds."}
          </p>
        </div>
        <div role="group" aria-label="Filter by status" className="flex flex-wrap gap-1 rounded-xl bg-background p-1">
          {FILTERS.map((f) => (
            <button
              key={f.value}
              onClick={() => setFilter(f.value)}
              aria-pressed={filter === f.value}
              className={`rounded-lg px-3.5 py-1.5 text-sm font-semibold ${
                filter === f.value ? "bg-card text-indigo shadow-float" : "text-muted hover:text-foreground"
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>
      </section>

      <section aria-label="Payments" className="flex flex-col rounded-3xl bg-card shadow-float fit:min-h-0">
        {error && (
          <p role="alert" className="m-4 mb-0 rounded-xl bg-danger-soft p-3 text-sm text-danger">
            {error}
          </p>
        )}
        <div className="overflow-auto fit:min-h-0 fit:flex-1">
          <table className="w-full min-w-[640px] text-sm">
            <thead className="sticky top-0 bg-card">
              <tr className="text-left text-muted">
                <th className="border-b border-line px-5 py-3.5 font-medium">When</th>
                <th className="border-b border-line px-5 py-3.5 font-medium">Order</th>
                <th className="border-b border-line px-5 py-3.5 font-medium">Phone</th>
                <th className="border-b border-line px-5 py-3.5 text-right font-medium">Amount</th>
                <th className="border-b border-line px-5 py-3.5 font-medium">Status</th>
                <th className="border-b border-line px-5 py-3.5 font-medium">Receipt or reason</th>
              </tr>
            </thead>
            <tbody>
              {payments.map((p) => (
                <tr key={p.id} className="border-b border-line last:border-0 hover:bg-indigo-soft/50">
                  <td className="px-5 py-3.5 whitespace-nowrap text-muted">
                    {new Date(p.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
                  </td>
                  <td className="px-5 py-3.5 font-mono text-xs font-medium">{p.account_reference}</td>
                  <td className="px-5 py-3.5 font-mono text-xs">{p.phone}</td>
                  <td className="px-5 py-3.5 text-right font-semibold">{formatKes(p.amount)}</td>
                  <td className="px-5 py-3.5"><StatusBadge status={p.status} /></td>
                  <td className="px-5 py-3.5 text-muted">
                    {p.mpesa_receipt ? <span className="font-mono text-xs text-pay">{p.mpesa_receipt}</span> : p.result_desc ?? ""}
                  </td>
                </tr>
              ))}
              {payments.length === 0 && !error && (
                <tr>
                  <td colSpan={6} className="px-5 py-14 text-center text-muted">
                    {loading ? "Loading payments…" : "No payments yet. Place an order in the shop to see it here."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-label="Webhooks received" className="flex flex-col rounded-3xl bg-card p-5 shadow-float fit:min-h-0">
        <h2 className="text-xl font-extrabold tracking-tight">Webhooks received</h2>
        <p className="mt-1 text-sm text-muted">Results PayGate sent to this shop since it started. Open one to see the payload.</p>
        <div className="-mx-1 mt-4 space-y-2 overflow-y-auto px-1 pb-1 fit:min-h-0 fit:flex-1">
          {webhooks.length === 0 && (
            <p className="rounded-2xl border-2 border-dashed border-line px-5 py-10 text-center text-sm text-muted">
              None yet. They arrive a few seconds after a payment finishes.
            </p>
          )}
          {webhooks.map((w, i) => (
            <details key={`${w.deliveryId}-${i}`} className="group rounded-xl bg-background">
              <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3 text-sm">
                <span aria-hidden className={`h-2.5 w-2.5 rounded-full ${w.signatureValid ? "bg-pay" : "bg-danger"}`} />
                <span className="font-semibold">{w.event}</span>
                {w.duplicate && (
                  <span className="rounded-full bg-marigold-soft px-2 py-0.5 text-xs font-semibold">Duplicate</span>
                )}
                <span className="ml-auto text-xs text-muted">{new Date(w.receivedAt).toLocaleTimeString()}</span>
                <span aria-hidden className="text-muted transition-transform group-open:rotate-90">›</span>
                <span className={`basis-full pl-5.5 text-xs ${w.signatureValid ? "text-pay" : "font-semibold text-danger"}`}>
                  {w.signatureValid ? "Signature checks out" : "Signature didn't match"}
                </span>
              </summary>
              <div className="border-t border-line px-4 py-3">
                <p className="text-xs text-muted">
                  Delivery <span className="font-mono">{w.deliveryId}</span>
                </p>
                <pre className="mt-2 overflow-x-auto rounded-lg bg-card p-3 font-mono text-xs leading-relaxed">
                  {JSON.stringify(w.payload, null, 2)}
                </pre>
              </div>
            </details>
          ))}
        </div>
      </section>
    </div>
  );
}
