from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI
from sqlalchemy import text

from app.config import get_settings
from app.daraja import DarajaClient
from app.db import SessionLocal, create_tables
from app.routes import callbacks, payments


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    await create_tables()
    pool = await create_pool(RedisSettings.from_dsn(s.redis_url))
    app.state.redis = pool          # arq's pool is a full Redis client too
    app.state.queue = pool
    app.state.daraja = DarajaClient(s, pool)
    yield
    await app.state.daraja.http.aclose()
    await pool.aclose()


app = FastAPI(
    title="PayGate",
    version="0.1.0",
    description="A payments gateway for M-Pesa STK Push: API keys, idempotency, signed webhooks, "
                "rate limiting, reconciliation and an audit trail.",
    lifespan=lifespan,
)
app.include_router(payments.router)
app.include_router(callbacks.router)


@app.get("/health", tags=["ops"])
async def health():
    async with SessionLocal() as session:
        await session.execute(text("SELECT 1"))
    await app.state.redis.ping()
    return {"status": "ok"}
