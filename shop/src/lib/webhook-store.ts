import "server-only";

// In-memory log of received webhooks. Good enough for a test shop: it resets when the dev server restarts.
// Kept on globalThis so hot reloads in `next dev` don't wipe it.

export type WebhookEvent = {
  deliveryId: string;
  event: string;
  receivedAt: string;
  signatureValid: boolean;
  duplicate: boolean;
  payload: unknown;
};

const store = globalThis as unknown as { __paygateWebhooks?: WebhookEvent[] };
const events = (store.__paygateWebhooks ??= []);

export function recordWebhook(e: Omit<WebhookEvent, "duplicate" | "receivedAt">): WebhookEvent {
  const duplicate = e.signatureValid && events.some((x) => x.signatureValid && x.deliveryId === e.deliveryId);
  const entry = { ...e, duplicate, receivedAt: new Date().toISOString() };
  events.unshift(entry);
  if (events.length > 200) events.length = 200;
  return entry;
}

export function listWebhooks(): WebhookEvent[] {
  return events;
}
