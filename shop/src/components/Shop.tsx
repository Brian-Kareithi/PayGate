"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { PRODUCTS, formatKes, getProduct } from "@/lib/products";
import StatusBadge from "./StatusBadge";

type Cart = Record<string, number>;
type Payment = {
  id: string;
  status: "pending" | "succeeded" | "failed" | "expired";
  amount: number;
  phone: string;
  mpesa_receipt: string | null;
  result_desc: string | null;
};

const CART_KEY = "duka-cart";
const PHONE_KEY = "duka-phone";

function newOrderId() {
  const chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  let s = "ORD";
  for (let i = 0; i < 7; i++) s += chars[Math.floor(Math.random() * chars.length)];
  return s; // 10 chars, fits PayGate's 12-char account_reference
}

function load<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

function save(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {}
}

export default function Shop() {
  const [cart, setCart] = useState<Cart>({});
  const [phone, setPhone] = useState("");
  const [loaded, setLoaded] = useState(false);

  // One order id per checkout attempt. Retrying "Pay" reuses it, so PayGate's idempotency kicks in.
  const [orderId, setOrderId] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [payment, setPayment] = useState<Payment | null>(null);
  const [replayed, setReplayed] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    // Read browser storage after mount so server and client render the same HTML.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setCart(load<Cart>(CART_KEY, {}));
    setPhone(load<string>(PHONE_KEY, ""));
    setOrderId(newOrderId());
    setLoaded(true);
  }, []);

  useEffect(() => {
    if (loaded) save(CART_KEY, cart);
  }, [cart, loaded]);

  useEffect(() => () => stopPolling(), []);

  const lines = useMemo(
    () =>
      Object.entries(cart)
        .map(([id, qty]) => ({ product: getProduct(id), qty }))
        .filter((l): l is { product: NonNullable<typeof l.product>; qty: number } => !!l.product && l.qty > 0),
    [cart],
  );
  const total = lines.reduce((sum, l) => sum + l.product.price * l.qty, 0);
  const count = lines.reduce((n, l) => n + l.qty, 0);
  const locked = submitting || payment?.status === "pending";

  function setQty(id: string, qty: number) {
    if (locked) return;
    setCart((c) => {
      const next = { ...c };
      if (qty <= 0) delete next[id];
      else next[id] = Math.min(qty, 99);
      return next;
    });
  }

  function stopPolling() {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = null;
  }

  function startPolling(id: string) {
    stopPolling();
    pollRef.current = setInterval(async () => {
      try {
        const res = await fetch(`/api/payments/${id}`);
        if (!res.ok) return;
        const p = (await res.json()) as Payment;
        setPayment(p);
        if (p.status !== "pending") {
          stopPolling();
          if (p.status === "succeeded") setCart({});
        }
      } catch {}
    }, 3000);
  }

  async function checkout() {
    setSubmitting(true);
    setError(null);
    save(PHONE_KEY, phone);
    try {
      const res = await fetch("/api/checkout", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ orderId, phone, items: lines.map((l) => ({ id: l.product.id, qty: l.qty })) }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error ?? `Checkout failed (${res.status})`);
      setPayment(data.payment);
      setReplayed(!!data.replayed);
      if (data.payment.status === "pending") startPolling(data.payment.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Checkout failed");
    } finally {
      setSubmitting(false);
    }
  }

  function startOver() {
    stopPolling();
    setPayment(null);
    setReplayed(false);
    setError(null);
    setOrderId(newOrderId());
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px] fit:min-h-0 fit:flex-1 fit:grid-rows-[auto_minmax(0,1fr)]">
      <section className="rounded-3xl bg-card px-6 py-5 shadow-float sm:px-7 sm:py-6">
        <h1 className="text-3xl leading-[1.05] font-extrabold tracking-tight sm:text-4xl">
          Small things from Kenyan makers.
        </h1>
        <p className="mt-2 max-w-xl text-muted">
          Add a few items and pay with M-Pesa. The prompt goes to your phone, and your order updates here when you
          enter your PIN.
        </p>
      </section>

      <aside className="receipt-float order-last flex flex-col lg:order-none lg:row-span-2 fit:min-h-0">
        <div className="flex flex-col rounded-t-3xl bg-card px-5 pt-5 pb-6 fit:min-h-0 fit:flex-1">
          <div className="flex items-baseline justify-between">
            <h2 className="text-xl font-extrabold tracking-tight">Your order</h2>
            {count > 0 && <span className="text-sm text-muted">{count} {count === 1 ? "item" : "items"}</span>}
          </div>

          {lines.length === 0 && !payment && (
            <div className="mt-4 flex flex-1 flex-col items-center justify-center rounded-2xl border-2 border-dashed border-line px-4 py-10 text-center fit:py-4">
              <span aria-hidden className="text-3xl">🛍️</span>
              <p className="mt-2 text-sm text-muted">Nothing here yet. Tap a product to add it.</p>
            </div>
          )}

          {lines.length > 0 && (
            <ul className="-mx-1 mt-4 space-y-3 overflow-y-auto px-1 fit:min-h-0 fit:flex-1">
              {lines.map(({ product, qty }) => (
                <li key={product.id} className="flex items-center gap-3 text-sm">
                  <span
                    aria-hidden
                    className="grid h-10 w-10 shrink-0 place-items-center rounded-xl text-lg"
                    style={{ background: product.tint }}
                  >
                    {product.emoji}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium">{product.name}</span>
                    <span className="text-muted">{formatKes(product.price * qty)}</span>
                  </span>
                  <span className="flex items-center rounded-lg bg-background">
                    <QtyButton label={`Remove one ${product.name}`} onClick={() => setQty(product.id, qty - 1)} disabled={locked}>
                      −
                    </QtyButton>
                    <span className="w-6 text-center font-semibold">{qty}</span>
                    <QtyButton label={`Add one ${product.name}`} onClick={() => setQty(product.id, qty + 1)} disabled={locked}>
                      +
                    </QtyButton>
                  </span>
                </li>
              ))}
            </ul>
          )}

          <div className="shrink-0">
            {lines.length > 0 && (
              <div className="mt-5 flex items-baseline justify-between border-t-2 border-dashed border-line pt-4">
                <span className="font-medium">Total</span>
                <span className="text-2xl font-extrabold tracking-tight">{formatKes(total)}</span>
              </div>
            )}

            {!payment && lines.length > 0 && (
              <form
                className="mt-4"
                onSubmit={(e) => {
                  e.preventDefault();
                  checkout();
                }}
              >
                <label htmlFor="phone" className="text-sm font-medium">
                  M-Pesa number
                </label>
                <input
                  id="phone"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="0712 345 678"
                  inputMode="tel"
                  autoComplete="tel"
                  required
                  className="mt-1.5 w-full rounded-xl border-2 border-line bg-background px-3 py-2.5 text-base outline-none focus:border-indigo"
                />
                <button
                  disabled={submitting}
                  className="mt-3 w-full rounded-xl bg-pay py-3 font-bold text-pay-ink shadow-float hover:brightness-110 disabled:opacity-60"
                >
                  {submitting ? "Sending the prompt…" : `Pay ${formatKes(total)}`}
                </button>
                <p className="mt-2.5 text-xs text-muted">
                  Order <span className="font-mono">{orderId}</span>. Pressing Pay again after an error reuses it, so
                  you are never charged twice.
                </p>
              </form>
            )}

            {error && (
              <p role="alert" className="mt-4 rounded-xl bg-danger-soft p-3 text-sm text-danger">
                {error}
              </p>
            )}

            {payment && <PaymentPanel payment={payment} replayed={replayed} onDone={startOver} />}
          </div>
        </div>
        <div className="receipt-edge" aria-hidden />
      </aside>

      {/* On a locked screen the grid fills the leftover height and each product image stretches to fit. */}
      <section
        aria-label="Products"
        className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 fit:min-h-0 fit:grid-rows-2"
      >
        {PRODUCTS.map((p, i) => {
          const inCart = cart[p.id] ?? 0;
          return (
            <article
              key={p.id}
              className="tile-in group flex flex-col rounded-2xl bg-card p-2 shadow-float transition-shadow hover:shadow-lift fit:min-h-0"
              style={{ animationDelay: `${i * 45}ms` }}
            >
              <button
                type="button"
                onClick={() => setQty(p.id, inCart + 1)}
                disabled={locked}
                aria-label={`Add ${p.name} to cart`}
                className="relative block aspect-[4/3] w-full overflow-hidden rounded-xl disabled:cursor-not-allowed fit:aspect-auto fit:min-h-0 fit:flex-1"
                style={{ background: p.tint }}
              >
                <span
                  aria-hidden
                  className="absolute inset-0 grid place-items-center text-5xl transition-transform duration-300 group-hover:scale-110 sm:text-6xl"
                >
                  {p.emoji}
                </span>
                <span className="absolute bottom-2 left-2 rounded-full bg-white px-2.5 py-1 text-sm font-bold text-[#1b2340] shadow-float">
                  {formatKes(p.price)}
                </span>
                {inCart > 0 && (
                  <span className="absolute top-2 right-2 grid h-7 min-w-7 place-items-center rounded-full bg-white px-2 text-sm font-bold text-[#1b2340] shadow-float">
                    {inCart}
                  </span>
                )}
              </button>
              <div className="shrink-0 px-1.5 pt-2.5 pb-1">
                <h2 className="leading-tight font-semibold">{p.name}</h2>
                <p className="mt-0.5 line-clamp-2 min-h-[2lh] text-sm leading-snug text-muted">{p.blurb}</p>
              </div>
            </article>
          );
        })}
      </section>
    </div>
  );
}

function QtyButton({
  label,
  onClick,
  disabled,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      disabled={disabled}
      className="h-8 w-8 text-base leading-none text-muted hover:text-indigo disabled:opacity-40"
    >
      {children}
    </button>
  );
}

function PaymentPanel({ payment, replayed, onDone }: { payment: Payment; replayed: boolean; onDone: () => void }) {
  const heading = {
    pending: "Check your phone",
    succeeded: "Payment received",
    failed: "Payment didn't go through",
    expired: "The prompt timed out",
  }[payment.status];
  const message = {
    pending: `Enter your M-Pesa PIN on ${payment.phone} to pay ${formatKes(payment.amount)}. This updates on its own.`,
    succeeded: "Thanks for your order. Your M-Pesa receipt is below.",
    failed: payment.result_desc ?? "M-Pesa declined the payment. Check your balance and try again.",
    expired: "No PIN was entered within 15 minutes. Start a new order to try again.",
  }[payment.status];

  return (
    <div className="mt-5 border-t-2 border-dashed border-line pt-5" aria-live="polite">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-lg font-bold">{heading}</h3>
        <StatusBadge status={payment.status} />
      </div>
      {payment.status === "pending" && (
        <div className="mt-3 h-1 overflow-hidden rounded-full bg-marigold-soft">
          <div className="h-full w-1/3 animate-[pending_1.4s_ease-in-out_infinite] rounded-full bg-marigold motion-reduce:animate-none" />
        </div>
      )}
      <p className="mt-3 text-sm text-muted">{message}</p>
      {payment.mpesa_receipt && (
        <p className="mt-3 rounded-lg bg-pay-soft px-3 py-2 text-sm">
          Receipt <span className="font-mono font-semibold text-pay">{payment.mpesa_receipt}</span>
        </p>
      )}
      <p className="mt-3 text-xs text-muted">
        Payment <span className="font-mono">{payment.id}</span>
        {replayed && ". This was a repeat request, so PayGate returned the existing payment."}
      </p>
      {payment.status !== "pending" && (
        <button
          onClick={onDone}
          className="mt-4 w-full rounded-lg border-2 border-foreground py-2.5 font-semibold hover:bg-foreground hover:text-background"
        >
          {payment.status === "succeeded" ? "Start a new order" : "Try again"}
        </button>
      )}
    </div>
  );
}
