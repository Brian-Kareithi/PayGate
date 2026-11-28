import { verifyWebhookSignature } from "@/lib/paygate";
import { listWebhooks, recordWebhook } from "@/lib/webhook-store";

// PayGate POSTs here when a payment finishes. Register this URL on the client, e.g.
// http://host.docker.internal:3000/api/webhooks/paygate when PayGate runs in Docker on the same machine.
export async function POST(req: Request) {
  const raw = await req.text(); // verify against the exact bytes received
  const secret = process.env.PAYGATE_WEBHOOK_SECRET;
  const header = req.headers.get("PayGate-Signature") ?? "";
  const signatureValid = !!secret && verifyWebhookSignature(secret, raw, header);

  let payload: unknown = raw;
  try {
    payload = JSON.parse(raw);
  } catch {}

  const entry = recordWebhook({
    deliveryId: req.headers.get("PayGate-Delivery") ?? "unknown",
    event: req.headers.get("PayGate-Event") ?? "unknown",
    signatureValid,
    payload,
  });

  if (!signatureValid) {
    // A non-2xx makes PayGate retry, which is what you want if the secret is misconfigured.
    return Response.json({ error: secret ? "Invalid signature" : "PAYGATE_WEBHOOK_SECRET not set" }, { status: 401 });
  }
  // A real shop would mark the order paid here, skipping entries where entry.duplicate is true.
  return Response.json({ ok: true, duplicate: entry.duplicate });
}

export async function GET() {
  return Response.json(listWebhooks());
}
