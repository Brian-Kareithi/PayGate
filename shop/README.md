# Duka: PayGate test shop

A small Next.js (TypeScript) shop for testing PayGate end to end: cart → STK Push → status polling → signed webhook.

## Run it

1. Start PayGate (`docker compose up` in the repo root; API on http://localhost:8010).
2. Create a client for the shop. The worker runs in Docker, so it reaches the shop via `host.docker.internal`:

   ```bash
   docker compose exec api python -m app.cli create-client "Duka" \
     --webhook-url http://host.docker.internal:3000/api/webhooks/paygate
   ```

3. `cp .env.example .env.local` and paste in the API key and webhook secret it printed.
4. `npm install` (already done) and `npm run dev`, then open http://localhost:3000.

## What's where

| Path | What it does |
| --- | --- |
| `/` | Products, cart, checkout with an M-Pesa number, live payment status |
| `/orders` | Payments from `GET /v1/payments` (filter by status) and every webhook received |
| `POST /api/checkout` | Prices the cart on the server, calls `POST /v1/payments` with `Idempotency-Key: shop-<orderId>` |
| `GET /api/payments[/id]` | Proxies to PayGate (the API key stays on the server) |
| `POST /api/webhooks/paygate` | Verifies `PayGate-Signature`, flags duplicate `PayGate-Delivery` ids, returns 401 on a bad signature so PayGate retries |

## Things to try

- **Idempotency:** stop PayGate, press Pay (error), start it again, press Pay again. The same order id is reused, so you get one payment.
- **Failure states:** cancel the prompt on your phone, or ignore it and watch it go `expired` after 15 minutes.
- **Bad webhook secret:** put the wrong secret in `.env.local` and watch PayGate's retries show up as "signature INVALID".

Received webhooks are kept in memory, so they reset when the shop server restarts.
