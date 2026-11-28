"""Signed webhook delivery with retries and backoff."""

import json
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Client, WebhookDelivery, utcnow
from app.security import sign_payload

# Wait this long before each retry: 30 s, 2 min, 10 min, 1 h, 6 h. Then give up.
BACKOFF_SECONDS = [30, 120, 600, 3600, 21600]
MAX_ATTEMPTS = len(BACKOFF_SECONDS) + 1


async def deliver(session: AsyncSession, delivery_id: str, http: httpx.AsyncClient) -> str:
    """Attempts one delivery. Returns 'delivered', 'retry', 'gave_up', 'skipped' or 'not_due'."""
    d = await session.get(WebhookDelivery, delivery_id, with_for_update=True)
    if d is None or d.delivered_at is not None or d.next_attempt_at is None:
        return "skipped"
    if d.next_attempt_at.replace(tzinfo=d.next_attempt_at.tzinfo or utcnow().tzinfo) > utcnow():
        return "not_due"
    client = await session.get(Client, d.client_id)
    if not client or not client.webhook_url:
        d.next_attempt_at = None
        d.last_error = "Client has no webhook URL"
        await session.commit()
        return "skipped"

    body = json.dumps(d.payload, separators=(",", ":")).encode()
    headers = {
        "Content-Type": "application/json",
        "PayGate-Signature": sign_payload(client.webhook_secret, body),
        "PayGate-Delivery": d.id,       # receivers can use this to ignore duplicates
        "PayGate-Event": d.event,
    }
    d.attempts += 1
    try:
        r = await http.post(client.webhook_url, content=body, headers=headers, timeout=10)
        d.last_status_code = r.status_code
        ok = 200 <= r.status_code < 300
        d.last_error = None if ok else r.text[:300]
    except httpx.HTTPError as e:
        ok, d.last_error = False, f"{type(e).__name__}: {e}"[:300]

    if ok:
        d.delivered_at, d.next_attempt_at, outcome = utcnow(), None, "delivered"
    elif d.attempts >= MAX_ATTEMPTS:
        d.next_attempt_at, outcome = None, "gave_up"
    else:
        d.next_attempt_at, outcome = utcnow() + timedelta(seconds=BACKOFF_SECONDS[d.attempts - 1]), "retry"
    await session.commit()
    return outcome


async def due_deliveries(session: AsyncSession, limit: int = 100) -> list[str]:
    rows = await session.scalars(
        select(WebhookDelivery.id)
        .where(WebhookDelivery.delivered_at.is_(None), WebhookDelivery.next_attempt_at.is_not(None),
               WebhookDelivery.next_attempt_at <= utcnow())
        .order_by(WebhookDelivery.next_attempt_at).limit(limit)
    )
    return list(rows)
