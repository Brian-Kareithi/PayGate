import os

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test.db"
os.environ["CALLBACK_TOKEN"] = "test-callback-token"
os.environ["DARAJA_CONSUMER_KEY"] = "ck"
os.environ["DARAJA_CONSUMER_SECRET"] = "cs"
os.environ["DARAJA_PASSKEY"] = "pk"
os.environ["PUBLIC_BASE_URL"] = "https://pay.example.test"

import fakeredis
import httpx
import pytest
import respx

from app.config import get_settings
from app.daraja import DarajaClient
from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import ApiKey, Client
from app.security import generate_api_key

SANDBOX = "https://sandbox.safaricom.co.ke"


class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue_job(self, name, *args, **kwargs):
        self.jobs.append((name, args))


@pytest.fixture(autouse=True)
async def fresh_db():
    from app import models  # noqa: F401
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield


@pytest.fixture
def daraja_mock():
    with respx.mock(base_url=SANDBOX, assert_all_called=False) as m:
        m.get("/oauth/v1/generate").respond(200, json={"access_token": "tok", "expires_in": "3599"})
        n = {"i": 0}

        def stk(request):   # first push gets ws_CO_1, then ws_CO_2, ...
            n["i"] += 1
            return httpx.Response(200, json={
                "MerchantRequestID": f"m-{n['i']}", "CheckoutRequestID": f"ws_CO_{n['i']}", "ResponseCode": "0",
                "ResponseDescription": "Success. Request accepted for processing", "CustomerMessage": "Success"})

        m.post("/mpesa/stkpush/v1/processrequest", name="stk").mock(side_effect=stk)
        yield m


@pytest.fixture
async def ctx(daraja_mock):
    redis = fakeredis.FakeAsyncRedis()
    queue = FakeQueue()
    app.state.redis = redis
    app.state.queue = queue
    app.state.daraja = DarajaClient(get_settings(), redis, http=httpx.AsyncClient(base_url=SANDBOX))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        yield {"http": http, "redis": redis, "queue": queue, "daraja": app.state.daraja, "mock": daraja_mock}


async def make_client(name="Shop", rate=60, webhook_url="https://shop.example.test/hook"):
    async with SessionLocal() as s:
        c = Client(name=name, webhook_url=webhook_url, webhook_secret="whsec_test", rate_limit_per_min=rate)
        s.add(c)
        await s.flush()
        key, prefix, h = generate_api_key()
        s.add(ApiKey(client_id=c.id, prefix=prefix, key_hash=h))
        await s.commit()
        return c, {"Authorization": f"Bearer {key}"}
