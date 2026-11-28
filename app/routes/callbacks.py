import hmac

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit import audit
from app.config import get_settings
from app.db import get_session
from app.models import Payment, PaymentStatus
from app.payments import apply_result, queue_webhook

router = APIRouter(tags=["callbacks"], include_in_schema=False)

ACCEPTED = {"ResultCode": 0, "ResultDesc": "Accepted"}


@router.post("/callbacks/stk/{token}")
async def mpesa_callback(token: str, request: Request, session: AsyncSession = Depends(get_session)):
    if not hmac.compare_digest(token, get_settings().callback_token):
        raise HTTPException(404)

    raw = await request.json()
    cb = (raw.get("Body") or {}).get("stkCallback") or {}
    checkout_id = cb.get("CheckoutRequestID")
    payment = await session.scalar(select(Payment).where(Payment.checkout_request_id == checkout_id)) if checkout_id else None
    if payment is None:
        audit(session, actor="mpesa", action="callback.unknown_payment", entity_type="callback",
              entity_id=str(checkout_id)[:40], data=raw)
        await session.commit()
        return ACCEPTED  # always acknowledge, or Daraja keeps retrying

    code = str(cb.get("ResultCode"))
    items = {i.get("Name"): i.get("Value") for i in (cb.get("CallbackMetadata") or {}).get("Item", [])}
    receipt = items.get("MpesaReceiptNumber")

    if code == "0" and items.get("Amount") is not None and int(float(items["Amount"])) != payment.amount:
        # The customer paid a different amount from what we asked for. Record it loudly for a human to review.
        audit(session, actor="mpesa", action="payment.amount_mismatch", entity_type="payment", entity_id=payment.id,
              data={"expected": payment.amount, "received": items["Amount"]})

    status = PaymentStatus.succeeded if code == "0" else PaymentStatus.failed
    if await apply_result(session, payment, status=status, result_code=code, result_desc=cb.get("ResultDesc"),
                          receipt=receipt, actor="mpesa", raw=raw):
        await queue_webhook(session, request.app.state.queue, payment)
    elif receipt and not payment.mpesa_receipt and payment.status == PaymentStatus.succeeded:
        # The reconciler confirmed success first (no receipt); the late callback fills the receipt in.
        payment.mpesa_receipt = receipt
        audit(session, actor="mpesa", action="payment.receipt_added", entity_type="payment",
              entity_id=payment.id, data={"receipt": receipt})
        await session.commit()
    return ACCEPTED
