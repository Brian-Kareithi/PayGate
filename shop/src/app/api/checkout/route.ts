import { getProduct } from "@/lib/products";
import { createPayment, PayGateError } from "@/lib/paygate";

type Body = { orderId?: string; phone?: string; items?: { id: string; qty: number }[] };

export async function POST(req: Request) {
  const body = (await req.json().catch(() => ({}))) as Body;
  const { orderId, phone, items } = body;

  // orderId comes from the browser and is reused on retries, so it doubles as the Idempotency-Key.
  if (!orderId || !/^[A-Z0-9]{6,12}$/.test(orderId)) return Response.json({ error: "Bad order id" }, { status: 400 });
  if (!phone) return Response.json({ error: "Enter your M-Pesa phone number" }, { status: 400 });
  if (!items?.length) return Response.json({ error: "Your cart is empty" }, { status: 400 });

  // Price on the server from the catalogue. Never trust amounts sent by the browser.
  let amount = 0;
  const lines: { id: string; qty: number; price: number }[] = [];
  for (const { id, qty } of items) {
    const p = getProduct(id);
    if (!p || !Number.isInteger(qty) || qty < 1 || qty > 99) {
      return Response.json({ error: `Invalid cart item: ${id}` }, { status: 400 });
    }
    amount += p.price * qty;
    lines.push({ id, qty, price: p.price });
  }

  try {
    const { payment, replayed } = await createPayment(
      {
        amount,
        phone,
        account_reference: orderId, // max 12 chars
        description: "Duka order", // max 13 chars
        metadata: { orderId, items: lines },
      },
      `shop-${orderId}`,
    );
    return Response.json({ payment, replayed }, { status: 201 });
  } catch (e) {
    const err = e instanceof PayGateError ? e : new PayGateError(500, "Unexpected error");
    return Response.json({ error: err.message }, { status: err.status });
  }
}
