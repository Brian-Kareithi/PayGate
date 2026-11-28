"""Background worker (arq). Run with:  arq app.worker.WorkerSettings"""

import logging

import httpx
from arq import cron
from arq.connections import RedisSettings

from app.config import get_settings
from app.daraja import DarajaClient
from app.db import SessionLocal, create_tables
from app.reconcile import reconcile_pending
from app.webhooks import deliver, due_deliveries

log = logging.getLogger("paygate.worker")


async def startup(ctx):
    await create_tables()
    ctx["http"] = httpx.AsyncClient()
    ctx["daraja"] = DarajaClient(get_settings(), ctx["redis"])


async def shutdown(ctx):
    await ctx["http"].aclose()
    await ctx["daraja"].http.aclose()


async def deliver_webhook_job(ctx, delivery_id: str):
    async with SessionLocal() as session:
        outcome = await deliver(session, delivery_id, ctx["http"])
    log.info("webhook %s -> %s", delivery_id, outcome)
    return outcome


async def sweep_webhooks_job(ctx):
    """Retries failed deliveries when they're due, and catches any whose first nudge was lost."""
    async with SessionLocal() as session:
        ids = await due_deliveries(session)
    for delivery_id in ids:
        await deliver_webhook_job(ctx, delivery_id)
    return len(ids)


async def reconcile_job(ctx):
    async with SessionLocal() as session:
        stats = await reconcile_pending(session, ctx["daraja"], ctx["redis"], get_settings())
    log.info("reconcile %s", stats)
    return stats


class WorkerSettings:
    functions = [deliver_webhook_job]
    cron_jobs = [
        cron(sweep_webhooks_job, second={0, 30}),   # every 30 seconds
        cron(reconcile_job, second=15),             # every minute
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
