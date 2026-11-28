from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.daraja import normalize_phone
from app.models import Payment, PaymentStatus


class PaymentCreate(BaseModel):
    amount: int = Field(gt=0, le=250_000, description="Whole Kenyan shillings")
    phone: str = Field(description="Customer's M-Pesa number, e.g. 0712345678")
    account_reference: str = Field(default="PAYGATE", min_length=1, max_length=12)
    description: str = Field(default="Payment", min_length=1, max_length=13)
    metadata: dict | None = Field(default=None, description="Your own data, returned in webhooks")

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        return normalize_phone(v)


class PaymentOut(BaseModel):
    id: str
    status: PaymentStatus
    amount: int
    phone: str
    account_reference: str
    description: str
    mpesa_receipt: str | None
    checkout_request_id: str | None
    result_code: str | None
    result_desc: str | None
    metadata: dict | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, p: Payment) -> "PaymentOut":
        return cls(
            id=p.id, status=p.status, amount=p.amount, phone=p.phone,
            account_reference=p.account_reference, description=p.description,
            mpesa_receipt=p.mpesa_receipt, checkout_request_id=p.checkout_request_id,
            result_code=p.result_code, result_desc=p.result_desc, metadata=p.metadata_,
            created_at=p.created_at, updated_at=p.updated_at,
        )
