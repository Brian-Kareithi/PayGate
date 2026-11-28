import "server-only";
import { createHmac, timingSafeEqual } from "node:crypto";

// Server-side client for the PayGate API. The API key never reaches the browser.

export type PaymentStatus = "pending" | "succeeded" | "failed" | "expired";

export type Payment = {
  id: string;
  status: PaymentStatus;
  amount: number;
  phone: string;
  account_reference: string;
  description: string;
  mpesa_receipt: string | null;
  checkout_request_id: string | null;
  result_code: string | null;
  result_desc: string | null;
  metadata: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
};

export class PayGateError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function config() {
  const baseUrl = process.env.PAYGATE_URL;
  const apiKey = process.env.PAYGATE_API_KEY;
  if (!baseUrl) throw new PayGateError(500, "PAYGATE_URL is not set. Add it to shop/.env.local and restart.");
  if (!apiKey) throw new PayGateError(500, "PAYGATE_API_KEY is not set. Add it to shop/.env.local and restart.");
  return { baseUrl: baseUrl.replace(/\/$/, ""), apiKey };
}

// FastAPI errors look like {"detail": "..."} or, for validation, {"detail": [{"msg": "...", "loc": [...]}]}.
function errorMessage(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { msg?: string }) => (d.msg ?? "").replace(/^Value error, /, ""))
      .filter(Boolean)
      .join("; ");
  }
  return fallback;
}

async function call<T>(path: string, init: RequestInit = {}): Promise<{ data: T; headers: Headers; status: number }> {
  const { baseUrl, apiKey } = config();
  let res: Response;
  try {
    res = await fetch(`${baseUrl}${path}`, {
      ...init,
      cache: "no-store",
      headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json", ...init.headers },
    });
  } catch {
    throw new PayGateError(502, `Could not reach PayGate at ${baseUrl}. Is it running?`);
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const retry = res.headers.get("Retry-After");
    const msg = errorMessage(body, `PayGate returned ${res.status}`);
    throw new PayGateError(res.status, retry ? `${msg} (retry in ${retry}s)` : msg);
  }
  return { data: body as T, headers: res.headers, status: res.status };
}

export async function createPayment(
  input: { amount: number; phone: string; account_reference: string; description: string; metadata?: Record<string, unknown> },
  idempotencyKey: string,
) {
  const { data, headers, status } = await call<Payment>("/v1/payments", {
    method: "POST",
    body: JSON.stringify(input),
    headers: { "Idempotency-Key": idempotencyKey },
  });
  return { payment: data, replayed: headers.get("Idempotent-Replayed") === "true", status };
}

export async function getPayment(id: string) {
  return (await call<Payment>(`/v1/payments/${encodeURIComponent(id)}`)).data;
}

export async function listPayments(params: { status?: string; limit?: number } = {}) {
  const q = new URLSearchParams();
  if (params.status) q.set("status", params.status);
  q.set("limit", String(params.limit ?? 50));
  return (await call<Payment[]>(`/v1/payments?${q}`)).data;
}

// Same scheme as app/security.py: header "t=<unix>,v1=<hex HMAC-SHA256 of '<t>.' + body>".
export function verifyWebhookSignature(secret: string, rawBody: string, header: string, toleranceSec = 300): boolean {
  const fields = Object.fromEntries(
    header.split(",").map((part) => {
      const i = part.indexOf("=");
      return [part.slice(0, i).trim(), part.slice(i + 1).trim()];
    }),
  );
  const ts = Number(fields.t);
  if (!Number.isInteger(ts) || !fields.v1) return false;
  if (Math.abs(Date.now() / 1000 - ts) > toleranceSec) return false;
  const expected = createHmac("sha256", secret).update(`${ts}.${rawBody}`).digest("hex");
  const a = Buffer.from(expected, "utf8");
  const b = Buffer.from(String(fields.v1), "utf8");
  return a.length === b.length && timingSafeEqual(a, b);
}
