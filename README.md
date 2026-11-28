# PayGate: an M-Pesa payments gateway

PayGate sits between your apps and Safaricom's Daraja API. Your shop, school portal or side project sends one
request, `POST /v1/payments`. PayGate then:

- sends the STK Push to the customer's phone
- takes Safaricom's callback
- double-checks payments that went quiet
- tells your app the result through a signed webhook

It also gives you:

- **API keys** for each client app. Only a hash of each key is stored.
- **Idempotency keys**, so a retried request never charges a customer twice.
- **Rate limits** for each client: 429 with `Retry-After`.
- **Signed webhooks** (HMAC-SHA256) that retry with backoff: 30 s, 2 min, 10 min, 1 h, 6 h.
- **A reconciliation job.** It asks Daraja about payments whose callback never came, and expires abandoned ones.
- **An audit trail.** Every state change is written in the same database transaction as the change itself.

Built with FastAPI (async), PostgreSQL, Redis, arq background workers, Docker Compose and pytest.

```
 your app ──POST /v1/payments──▶  API  ──STK Push──▶  Daraja  ──▶  customer's phone
    ▲                              │ ▲                    │
    │                              │ └──── callback ──────┘
    │                              ▼
    └──── signed webhook ◀──── worker (webhooks every 30 s, reconcile every 60 s)
                                   │
                          Postgres (payments, audit) + Redis (queue, rate limits, token cache)
```

## Project layout

```
app/
  main.py          FastAPI app, /health
  config.py        settings from environment variables
  models.py        tables: clients, api_keys, payments, idempotency_keys, webhook_deliveries, audit_log
  daraja.py        Daraja client: OAuth token (cached in Redis), STK Push, STK Query
  security.py      API key auth, rate limiting, webhook signing
  payments.py      create payment (idempotency), apply result, queue webhook
  webhooks.py      delivery with retries and backoff
  reconcile.py     settles payments whose callback never arrived
  routes/          /v1/payments and the Safaricom callback
  worker.py        arq worker: webhook delivery, sweeper, reconciler
  cli.py           admin: create clients, issue and revoke keys
tests/             17 tests (Daraja mocked, no network needed)
```

---

## 1. Run it on your laptop

You need Docker, and Python 3.12 or newer for the tests.

```bash
cp .env.example .env          # then fill it in (see step 2 for the Daraja values)
docker compose up --build     # API on http://localhost:8010, docs at http://localhost:8010/docs
```

Create your first client app. Copy the API key it prints: it can't be shown again.

```bash
docker compose exec api python -m app.cli create-client "My Shop" \
  --webhook-url https://myshop.example.com/webhooks/paygate --rate 60
```

Run the tests (no Docker or internet needed):

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

## 2. Get Daraja sandbox credentials

1. Sign up at <https://developer.safaricom.co.ke> and log in.
2. Go to **My Apps → Create new app**, tick **Lipa Na M-Pesa Sandbox**, and save.
3. Open the app and copy the **Consumer Key** and **Consumer Secret** into `.env`.
4. Open the **Lipa Na M-Pesa Online** API page and its simulator / test credentials. Copy the **passkey** for
   shortcode `174379` into `DARAJA_PASSKEY`.
5. Make a callback token and put it in `CALLBACK_TOKEN`:
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`

Safaricom has to reach your callback over **public HTTPS**, so `localhost` won't receive results. If no callback
arrives, the reconciler still settles the payment through STK Query within a few minutes. To get real callbacks,
deploy (step 3) or point a tunnel at your laptop. The sandbox can be slow or flaky at times. That's normal, and
it's exactly what the reconciler is for.

## 3. Deploy on your Ubuntu server with Coolify

### 3a. Free up ports 80 and 443 (CasaOS)

Coolify runs its own reverse proxy (Traefik), and that proxy needs ports **80 and 443**. CasaOS already uses
port 80 on your server, so move CasaOS first.

- **Easiest:** open CasaOS → **Settings** → change the **WebUI port** to something like `81`. After that,
  CasaOS lives at `http://<server-ip>:81`.
- **If the setting isn't there:** run `sudo nano /etc/casaos/gateway.ini`, change `port=80` to `port=81`, then
  run `sudo systemctl restart casaos-gateway`.

Check that port 80 is free:

```bash
sudo ss -ltnp | grep -E ':80 |:443 '
```

You should get no output. Your CasaOS apps (Homepage, Uptime Kuma, qBittorrent and so on) keep their own ports
and aren't affected. Anything that pointed at the CasaOS dashboard on port 80, like a Homepage link, now needs
`:81`.

Coolify's own dashboard uses port **8000**. If something else on the server already uses 8000, stop it or move it
first.

### 3b. Install Coolify

```bash
curl -fsSL https://cdn.coollabs.io/coolify/install.sh | sudo bash
```

Open `http://<server-ip>:8000` and create the admin account. Coolify will install its proxy on 80/443.

### 3c. Give it a public HTTPS address

Safaricom needs a URL it can reach. Pick one:

- **Option A: your own domain and port forwarding.**
  1. Add a DNS `A` record such as `pay.yourdomain.com` → your home's public IP.
  2. On the router, forward ports 80 and 443 to the server.
  3. Coolify gets a free Let's Encrypt certificate automatically.
- **Option B: Cloudflare Tunnel.** Use this if your ISP blocks ports or you're behind CGNAT, which is common on
  home fibre.
  1. Put the domain on Cloudflare.
  2. In Zero Trust → Networks → Tunnels, create a tunnel and run the connector on the server.
  3. Add a public hostname `pay.yourdomain.com` → `http://localhost:80`.
  4. In Coolify, set the domain as `http://pay.yourdomain.com`. Cloudflare handles HTTPS.

### 3d. Deploy

1. Push this folder to a GitHub repo. A private repo is fine. `.env` is git-ignored, so keep it that way.
2. In Coolify: **Projects → New → Add resource**. Choose your GitHub repo: a public repo, or connect the GitHub App
   for a private one.
3. Set **Build Pack** to **Docker Compose** and the compose file to `/docker-compose.yml`.
4. Under **Environment Variables**, fill in everything from `.env.example`:
   - `POSTGRES_PASSWORD`
   - `PUBLIC_BASE_URL=https://pay.yourdomain.com`
   - `CALLBACK_TOKEN`
   - the `DARAJA_*` values
5. On the **api** service, set the domain to `https://pay.yourdomain.com:8000`. The `:8000` tells Coolify which
   container port to route to; visitors still use plain `https://pay.yourdomain.com`.
6. Click **Deploy**. When it's green, open `https://pay.yourdomain.com/health`. It should return `{"status":"ok"}`.
7. Create a client: open the **api** container's **Terminal** in Coolify and run
   `python -m app.cli create-client "My Shop" --webhook-url https://...`

Set up backups under the **db** service → Backups. That database is your payment record.

## 4. Use the API

Every request needs the client's API key.

**Start a payment.**

```bash
curl -X POST https://pay.yourdomain.com/v1/payments \
  -H "Authorization: Bearer pg_xxxxxxxx_..." \
  -H "Idempotency-Key: order-1042" \
  -H "Content-Type: application/json" \
  -d '{"amount": 1, "phone": "0712345678", "account_reference": "ORDER1042", "description": "Order 1042"}'
```

You get back `201` with `"status": "pending"`, and the phone gets the M-Pesa prompt.

- If you send the same request again with the **same Idempotency-Key** (say, after a network timeout), you get the
  same payment back with `Idempotent-Replayed: true`. No second prompt is sent.
- If you reuse the key with a different body, you get a `409`.
- Use one key for each order or checkout attempt.

**Check a payment, or list payments.**

```bash
curl https://pay.yourdomain.com/v1/payments/pay_... -H "Authorization: Bearer pg_..."
curl "https://pay.yourdomain.com/v1/payments?status=succeeded&limit=20" -H "Authorization: Bearer pg_..."
```

Statuses: `pending`, `succeeded`, `failed` (including cancelled, wrong PIN, insufficient funds) and `expired`
(no answer after 15 minutes).

**Receive the result.** When a payment finishes, PayGate POSTs to the client's webhook URL. The body looks like
`{"event": "payment.succeeded", "data": {...payment...}}`, with these headers:

```
PayGate-Signature: t=1764320000,v1=5f2a...
PayGate-Event: payment.succeeded
PayGate-Delivery: whd_...
```

Always verify the signature with the client's `whsec_...` secret before trusting a webhook:

```python
import hashlib, hmac, time

def verify(secret: str, body: bytes, header: str, tolerance: int = 300) -> bool:
    parts = dict(p.split("=", 1) for p in header.split(","))
    ts, sig = int(parts["t"]), parts["v1"]
    if abs(time.time() - ts) > tolerance:          # stops old webhooks being replayed
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)
```

Reply with any `2xx` within 10 seconds. Anything else gets retried. Use `PayGate-Delivery` to ignore a webhook
you've already handled.

## 5. How the tricky parts work

- **Idempotency.** The key row (client + key) is saved before anything is sent to Safaricom, under a unique
  constraint. So two identical requests racing each other can't both send a push. The loser gets a `409`, or the
  saved result.
- **Callbacks.** Daraja doesn't sign its callbacks, so the URL contains a long secret token. Unknown payments and
  amount mismatches are written to the audit log for a human to look at. A second result for a payment that's
  already final is ignored and logged. The callback is always answered with `ResultCode 0`, so Safaricom stops
  retrying.
- **Webhooks: the outbox pattern.** The delivery row is committed first and the worker is nudged second. If Redis
  hiccups, the 30-second sweeper still finds the row. Nothing is lost.
- **Reconciliation.** Every minute the worker looks for payments still `pending` after 2 minutes and asks Daraja
  (STK Query).
  - Payments that never reached Safaricom are failed.
  - Payments Daraja says are still processing are left alone.
  - After 15 minutes, a payment is marked `expired`.
- **Audit log.** The audit log is append-only, and each entry is written in the same transaction as the change.
  So the log and the data can't disagree.

## 6. Going to production (real money)

1. Apply for **Go Live** on the Daraja portal with your Paybill or Till number.
2. Set `DARAJA_ENV=production`, plus the production key, secret, shortcode and passkey.
3. Make sure every client app verifies webhook signatures.

## 7. Ideas for next steps

- **Alembic migrations.** The app currently uses `create_all`, which is fine for a starter but can't change
  existing tables.
- **Statement reconciliation.** Compare against Safaricom's Transaction Status API or your M-Pesa statement, to
  catch money received that has no matching payment.
- **Refunds** with the B2C / Reversal APIs.
- **A small admin dashboard:** payments, failed webhooks with a "retry" button, and the audit log.
- **Prometheus metrics, and alerts** when webhooks keep failing.
- **Run the test suite against Postgres in CI** (GitHub Actions service container).
