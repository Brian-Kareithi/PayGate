"""Reconciliation: asks M-Pesa about payments we never heard back on, so nothing stays 'pending' forever."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.daraja import DarajaClient
from app.models import Payment, PaymentStatus, utcnow
from app.payments import apply_result, queue_webhook

STILL_PROCESSING = "500.001.1001"  # Daraja: "The transaction is being processed"


async def reconcile_pending(session: AsyncSession, daraja: DarajaClient, queue, settings: Settings) -> dict:
    now = utcnow()
    stats = {"checked": 0, "succeeded": 0, "failed": 0, "expired": 0, "still_pending": 0}
    rows = (await session.scalars(
        select(Payment).where(Payment.status == PaymentStatus.pending,
                              Payment.created_at <= now - timedelta(seconds=settings.reconcile_after_seconds))
        .order_by(Payment.created_at).limit(200)
    )).all()

    for p in rows:
        stats["checked"] += 1
        age = (now - _aware(p.created_at)).total_seconds()

        if not p.checkout_request_id:
            # We recorded the payment but crashed before M-Pesa accepted it: nothing was charged.
            changed = await apply_result(session, p, status=PaymentStatus.failed, result_code="NOT_SENT",
                                         result_desc="Payment was never sent to M-Pesa", receipt=None, actor="reconciler")
            if changed:
                stats["failed"] += 1
                await queue_webhook(session, queue, p)
            continue

        res = await daraja.stk_query(p.checkout_request_id)
        code = str(res.get("ResultCode", res.get("errorCode", "")))
        desc = res.get("ResultDesc") or res.get("errorMessage")

        if code == "0":
            # STK Query confirms success but does not return the receipt number; the callback carries it.
            new_status = PaymentStatus.succeeded
        elif code and code != STILL_PROCESSING and code.isdigit():
            new_status = PaymentStatus.failed            # 1032 cancelled, 1037 timeout, 1 insufficient funds, 2001 wrong PIN...
        elif age >= settings.expire_after_seconds:
            new_status, desc = PaymentStatus.expired, desc or "No final result from M-Pesa in time"
        else:
            stats["still_pending"] += 1
            continue

        if await apply_result(session, p, status=new_status, result_code=code or None, result_desc=desc,
                              receipt=None, actor="reconciler", raw=res):
            stats[new_status.value] += 1
            await queue_webhook(session, queue, p)
    return stats


def _aware(dt):
    return dt if dt.tzinfo else dt.replace(tzinfo=utcnow().tzinfo)
