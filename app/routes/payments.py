from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.models import Client, Payment, PaymentStatus
from app.payments import create_payment
from app.schemas import PaymentCreate, PaymentOut
from app.security import rate_limit

router = APIRouter(prefix="/v1/payments", tags=["payments"])


@router.post("", response_model=PaymentOut, status_code=201,
             summary="Start an M-Pesa STK Push payment")
async def start_payment(
    body: PaymentCreate,
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=100,
                                  description="A unique value per payment attempt, e.g. your order id or a UUID"),
    client: Client = Depends(rate_limit),
    session: AsyncSession = Depends(get_session),
):
    result = await create_payment(session, request.app.state.daraja, request.app.state.queue,
                                  client, body, idempotency_key)
    response.status_code = result.status_code
    if result.replayed:
        response.headers["Idempotent-Replayed"] = "true"
    return PaymentOut.of(result.payment)


@router.get("/{payment_id}", response_model=PaymentOut, summary="Get one payment")
async def get_payment(payment_id: str, client: Client = Depends(rate_limit), session: AsyncSession = Depends(get_session)):
    p = await session.get(Payment, payment_id)
    if p is None or p.client_id != client.id:   # never reveal other clients' payments
        raise HTTPException(404, "Payment not found")
    return PaymentOut.of(p)


@router.get("", response_model=list[PaymentOut], summary="List recent payments")
async def list_payments(
    status: PaymentStatus | None = None,
    limit: int = Query(20, ge=1, le=100),
    client: Client = Depends(rate_limit),
    session: AsyncSession = Depends(get_session),
):
    q = select(Payment).where(Payment.client_id == client.id).order_by(Payment.created_at.desc()).limit(limit)
    if status:
        q = q.where(Payment.status == status)
    return [PaymentOut.of(p) for p in (await session.scalars(q)).all()]
