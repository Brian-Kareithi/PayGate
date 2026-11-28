"""Core payment logic: idempotent creation, applying M-Pesa results, and queuing webhooks."""

from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import audit
from app.daraja import DarajaClient, DarajaError
from app.models import Client, IdempotencyKey, Payment, PaymentStatus, WebhookDelivery, utcnow
from app.schemas import PaymentCreate, PaymentOut
from app.security import request_fingerprint

FINAL = {PaymentStatus.succeeded, PaymentStatus.failed, PaymentStatus.expired}


@dataclass
class CreateResult:
    payment: Payment
    status_code: int
    replayed: bool


async def create_payment(
    session: AsyncSession, daraja: DarajaClient, queue, client: Client, body: PaymentCreate, idem_key: str
) -> CreateResult:
    fingerprint = request_fingerprint(body.model_dump())

    # 1. Have we seen this Idempotency-Key from this client before?
    existing = await _find_key(session, client.id, idem_key)
    if existing is None:
        # 2. Claim the key. The unique constraint means only one concurrent request can win.
        session.add(IdempotencyKey(client_id=client.id, key=idem_key, request_hash=fingerprint))
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            existing = await _find_key(session, client.id, idem_key)

    if existing is not None:
        if existing.request_hash != fingerprint:
            raise HTTPException(409, "This Idempotency-Key was already used with a different request body")
        if existing.payment_id is None:
            raise HTTPException(409, "A request with this Idempotency-Key is still being processed. Retry shortly.")
        payment = await session.get(Payment, existing.payment_id)
        return CreateResult(payment, existing.response_status or 200, replayed=True)

    key_row = await _find_key(session, client.id, idem_key)

    # 3. Record the payment before talking to M-Pesa, and bind it to the key straight away,
    #    so a retry during the M-Pesa call sees this payment instead of creating another.
    payment = Payment(
        client_id=client.id, amount=body.amount, phone=body.phone,
        account_reference=body.account_reference, description=body.description, metadata_=body.metadata,
    )
    session.add(payment)
    await session.flush()
    key_row.payment_id = payment.id
    audit(session, actor=client.id, action="payment.created", entity_type="payment", entity_id=payment.id,
          data={"amount": body.amount, "phone": body.phone, "idempotency_key": idem_key})
    await session.commit()

    # 4. Ask M-Pesa to send the STK prompt to the customer's phone.
    try:
        res = await daraja.stk_push(phone=body.phone, amount=body.amount,
                                    account_reference=body.account_reference, description=body.description)
        payment.checkout_request_id = res.get("CheckoutRequestID")
        payment.merchant_request_id = res.get("MerchantRequestID")
        audit(session, actor="mpesa", action="payment.stk_sent", entity_type="payment", entity_id=payment.id, data=res)
        status_code = 201
    except DarajaError as e:
        payment.status = PaymentStatus.failed
        payment.result_desc = f"Could not start payment: {e}"
        audit(session, actor="mpesa", action="payment.stk_rejected", entity_type="payment", entity_id=payment.id,
              data={"error": str(e), "status_code": e.status_code, "body": e.body})
        status_code = 502
    key_row.response_status = status_code
    await session.commit()
    if payment.status in FINAL:
        await queue_webhook(session, queue, payment)
    return CreateResult(payment, status_code, replayed=False)


async def _find_key(session: AsyncSession, client_id: str, key: str) -> IdempotencyKey | None:
    return await session.scalar(
        select(IdempotencyKey).where(IdempotencyKey.client_id == client_id, IdempotencyKey.key == key)
    )


async def apply_result(
    session: AsyncSession, payment: Payment, *, status: PaymentStatus, result_code: str | None,
    result_desc: str | None, receipt: str | None, actor: str, raw: dict | None = None,
) -> bool:
    """Moves a pending payment to a final state. Returns False if it was already final (a duplicate)."""
    if payment.status in FINAL:
        audit(session, actor=actor, action="payment.duplicate_result_ignored", entity_type="payment",
              entity_id=payment.id, data={"incoming_status": status.value, "raw": raw})
        await session.commit()
        return False
    payment.status = status
    payment.result_code = result_code
    payment.result_desc = result_desc
    if receipt:
        payment.mpesa_receipt = receipt
    payment.updated_at = utcnow()
    audit(session, actor=actor, action=f"payment.{status.value}", entity_type="payment",
          entity_id=payment.id, data={"result_code": result_code, "result_desc": result_desc,
                                       "receipt": receipt, "raw": raw})
    await session.commit()
    return True


async def queue_webhook(session: AsyncSession, queue, payment: Payment) -> WebhookDelivery:
    """Outbox pattern: the delivery row is saved first, then the worker is nudged to send it now.
    If the nudge is lost (Redis restart, crash), the worker's sweeper still finds the row and sends it."""
    delivery = WebhookDelivery(
        client_id=payment.client_id, payment_id=payment.id, event=f"payment.{payment.status.value}",
        payload={"event": f"payment.{payment.status.value}", "data": PaymentOut.of(payment).model_dump(mode="json")},
        next_attempt_at=utcnow(),
    )
    session.add(delivery)
    await session.commit()
    try:
        await queue.enqueue_job("deliver_webhook_job", delivery.id)
    except Exception:  # never fail a payment because the queue is briefly unavailable
        pass
    return delivery
