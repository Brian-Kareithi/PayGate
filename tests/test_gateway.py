from datetime import timedelta

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.config import get_settings
from app.daraja import normalize_phone
from app.db import SessionLocal
from app.models import AuditLog, Payment, PaymentStatus, WebhookDelivery, utcnow
from app.reconcile import reconcile_pending
from app.security import verify_signature
from app.webhooks import deliver
from tests.conftest import make_client

BODY = {"amount": 100, "phone": "0712345678", "account_reference": "ORDER42", "description": "Order 42"}
CB = "/callbacks/stk/test-callback-token"


def callback(code=0, receipt="TKR1ABC2DE", amount=100, checkout="ws_CO_1"):
    cb = {"MerchantRequestID": "m-1", "CheckoutRequestID": checkout, "ResultCode": code,
          "ResultDesc": "The service request is processed successfully." if code == 0 else "Request cancelled by user"}
    if code == 0:
        cb["CallbackMetadata"] = {"Item": [{"Name": "Amount", "Value": amount},
                                           {"Name": "MpesaReceiptNumber", "Value": receipt},
                                           {"Name": "PhoneNumber", "Value": 254712345678}]}
    return {"Body": {"stkCallback": cb}}


async def count(model, *where):
    async with SessionLocal() as s:
        return await s.scalar(select(func.count()).select_from(model).where(*where))


# ---------------------------------------------------------------- auth and validation

async def test_requires_api_key(ctx):
    r = await ctx["http"].post("/v1/payments", json=BODY, headers={"Idempotency-Key": "order-42-a"})
    assert r.status_code == 401


async def test_requires_idempotency_key(ctx):
    _, auth = await make_client()
    r = await ctx["http"].post("/v1/payments", json=BODY, headers=auth)
    assert r.status_code == 422


def test_phone_normalisation():
    assert normalize_phone("0712345678") == "254712345678"
    assert normalize_phone("+254 112 345 678") == "254112345678"
    assert normalize_phone("712345678") == "254712345678"
    with pytest.raises(ValueError):
        normalize_phone("0812345678")


# ---------------------------------------------------------------- creating payments and idempotency

async def test_create_payment_sends_stk_push(ctx):
    _, auth = await make_client()
    r = await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["status"] == "pending" and data["checkout_request_id"] == "ws_CO_1"
    assert data["phone"] == "254712345678"
    sent = ctx["mock"]["stk"].calls.last.request
    assert b'"CallBackURL":"https://pay.example.test/callbacks/stk/test-callback-token"' in sent.content
    assert await count(AuditLog, AuditLog.entity_id == data["id"]) == 2   # created + stk_sent


async def test_same_key_replays_and_never_charges_twice(ctx):
    _, auth = await make_client()
    h = {**auth, "Idempotency-Key": "order-42-a"}
    first = await ctx["http"].post("/v1/payments", json=BODY, headers=h)
    second = await ctx["http"].post("/v1/payments", json=BODY, headers=h)
    assert second.status_code == 201 and second.headers.get("Idempotent-Replayed") == "true"
    assert first.json()["id"] == second.json()["id"]
    assert ctx["mock"]["stk"].call_count == 1
    assert await count(Payment) == 1


async def test_same_key_different_body_is_rejected(ctx):
    _, auth = await make_client()
    h = {**auth, "Idempotency-Key": "order-42-a"}
    await ctx["http"].post("/v1/payments", json=BODY, headers=h)
    r = await ctx["http"].post("/v1/payments", json={**BODY, "amount": 999}, headers=h)
    assert r.status_code == 409


async def test_keys_are_per_client(ctx):
    _, auth_a = await make_client("A")
    _, auth_b = await make_client("B")
    a = await ctx["http"].post("/v1/payments", json=BODY, headers={**auth_a, "Idempotency-Key": "shared-key-1"})
    b = await ctx["http"].post("/v1/payments", json=BODY, headers={**auth_b, "Idempotency-Key": "shared-key-1"})
    assert a.json()["id"] != b.json()["id"]
    other = await ctx["http"].get(f"/v1/payments/{a.json()['id']}", headers=auth_b)
    assert other.status_code == 404


async def test_daraja_rejection_fails_payment_and_queues_webhook(ctx):
    ctx["mock"]["stk"].respond(400, json={"errorCode": "400.002.02", "errorMessage": "Bad Request - Invalid Amount"})
    _, auth = await make_client()
    r = await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})
    assert r.status_code == 502
    assert r.json()["status"] == "failed" and "Invalid Amount" in r.json()["result_desc"]
    assert ctx["queue"].jobs and ctx["queue"].jobs[0][0] == "deliver_webhook_job"


# ---------------------------------------------------------------- callbacks

async def test_success_callback_settles_payment(ctx):
    _, auth = await make_client()
    pid = (await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})).json()["id"]
    r = await ctx["http"].post(CB, json=callback())
    assert r.json() == {"ResultCode": 0, "ResultDesc": "Accepted"}
    p = (await ctx["http"].get(f"/v1/payments/{pid}", headers=auth)).json()
    assert p["status"] == "succeeded" and p["mpesa_receipt"] == "TKR1ABC2DE"
    assert await count(WebhookDelivery, WebhookDelivery.payment_id == pid) == 1


async def test_duplicate_callback_is_ignored(ctx):
    _, auth = await make_client()
    pid = (await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})).json()["id"]
    await ctx["http"].post(CB, json=callback())
    await ctx["http"].post(CB, json=callback(code=1032))       # a late, conflicting callback
    p = (await ctx["http"].get(f"/v1/payments/{pid}", headers=auth)).json()
    assert p["status"] == "succeeded"
    assert await count(WebhookDelivery) == 1
    assert await count(AuditLog, AuditLog.action == "payment.duplicate_result_ignored") == 1


async def test_cancelled_callback_fails_payment(ctx):
    _, auth = await make_client()
    pid = (await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})).json()["id"]
    await ctx["http"].post(CB, json=callback(code=1032))
    assert (await ctx["http"].get(f"/v1/payments/{pid}", headers=auth)).json()["status"] == "failed"


async def test_amount_mismatch_is_flagged(ctx):
    _, auth = await make_client()
    await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})
    await ctx["http"].post(CB, json=callback(amount=1))
    assert await count(AuditLog, AuditLog.action == "payment.amount_mismatch") == 1


async def test_wrong_callback_token_is_rejected(ctx):
    r = await ctx["http"].post("/callbacks/stk/guess", json=callback())
    assert r.status_code == 404


# ---------------------------------------------------------------- rate limiting

async def test_rate_limit_per_client(ctx):
    _, auth = await make_client(rate=2)
    codes = [(await ctx["http"].get("/v1/payments", headers=auth)).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    _, other = await make_client("Other", rate=2)
    assert (await ctx["http"].get("/v1/payments", headers=other)).status_code == 200


# ---------------------------------------------------------------- webhooks

async def test_webhook_is_signed_and_retried_with_backoff(ctx):
    _, auth = await make_client()
    await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})
    await ctx["http"].post(CB, json=callback())
    async with SessionLocal() as s:
        delivery_id = await s.scalar(select(WebhookDelivery.id))

    seen = {}
    with respx.mock() as m:
        route = m.post("https://shop.example.test/hook")
        route.side_effect = [httpx.Response(500), httpx.Response(200)]
        async with httpx.AsyncClient() as http, SessionLocal() as s:
            assert await deliver(s, delivery_id, http) == "retry"
        req = route.calls.last.request
        seen["sig"], seen["body"] = req.headers["PayGate-Signature"], req.content

        # not due yet, so nothing is sent
        async with httpx.AsyncClient() as http, SessionLocal() as s:
            assert await deliver(s, delivery_id, http) == "not_due"
            d = await s.get(WebhookDelivery, delivery_id)
            d.next_attempt_at = utcnow() - timedelta(seconds=1)
            await s.commit()
        async with httpx.AsyncClient() as http, SessionLocal() as s:
            assert await deliver(s, delivery_id, http) == "delivered"

    assert verify_signature("whsec_test", seen["body"], seen["sig"])
    assert not verify_signature("wrong-secret", seen["body"], seen["sig"])
    assert not verify_signature("whsec_test", seen["body"] + b" ", seen["sig"])


# ---------------------------------------------------------------- reconciliation

async def test_reconciler_settles_stale_payments(ctx):
    _, auth = await make_client()
    pid = (await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})).json()["id"]
    async with SessionLocal() as s:
        p = await s.get(Payment, pid)
        p.created_at = utcnow() - timedelta(minutes=5)
        stuck = Payment(client_id=p.client_id, amount=50, phone="254712345678", account_reference="X",
                        description="X", created_at=utcnow() - timedelta(minutes=5))   # never reached M-Pesa
        s.add(stuck)
        await s.commit()
        stuck_id = stuck.id

    ctx["mock"].post("/mpesa/stkpushquery/v1/query").respond(200, json={
        "ResponseCode": "0", "ResultCode": "1032", "ResultDesc": "Request cancelled by user"})
    async with SessionLocal() as s:
        stats = await reconcile_pending(s, ctx["daraja"], ctx["queue"], get_settings())
    assert stats["failed"] == 2

    async with SessionLocal() as s:
        assert (await s.get(Payment, pid)).status == PaymentStatus.failed
        assert (await s.get(Payment, stuck_id)).result_code == "NOT_SENT"


async def test_reconciler_leaves_processing_payments_alone(ctx):
    _, auth = await make_client()
    pid = (await ctx["http"].post("/v1/payments", json=BODY, headers={**auth, "Idempotency-Key": "order-42-a"})).json()["id"]
    async with SessionLocal() as s:
        p = await s.get(Payment, pid)
        p.created_at = utcnow() - timedelta(minutes=3)
        await s.commit()
    ctx["mock"].post("/mpesa/stkpushquery/v1/query").respond(500, json={
        "errorCode": "500.001.1001", "errorMessage": "The transaction is being processed"})
    async with SessionLocal() as s:
        stats = await reconcile_pending(s, ctx["daraja"], ctx["queue"], get_settings())
    assert stats["still_pending"] == 1
