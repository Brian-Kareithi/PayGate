"""Thin async client for Safaricom's Daraja API (STK Push and STK Query)."""

import base64
import re
from datetime import datetime, timezone, timedelta

import httpx

from app.config import Settings

EAT = timezone(timedelta(hours=3))  # Daraja timestamps are in Kenyan time


class DarajaError(Exception):
    def __init__(self, message: str, status_code: int | None = None, body: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body or {}


def normalize_phone(raw: str) -> str:
    """Accepts 0712345678, +254712345678, 254712345678 or 712345678 and returns 2547XXXXXXXX."""
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]
    elif len(digits) == 9 and digits[0] in "17":
        digits = "254" + digits
    if not re.fullmatch(r"254[17]\d{8}", digits):
        raise ValueError("Phone must be a Kenyan mobile number, e.g. 0712345678 or 254712345678")
    return digits


class DarajaClient:
    def __init__(self, settings: Settings, redis, http: httpx.AsyncClient | None = None):
        self.s = settings
        self.redis = redis
        self.http = http or httpx.AsyncClient(base_url=settings.daraja_base_url, timeout=30)

    async def _token(self) -> str:
        # Tokens last about an hour; cache them in Redis so every worker shares one.
        cached = await self.redis.get("daraja:token")
        if cached:
            return cached.decode() if isinstance(cached, bytes) else cached
        r = await self.http.get(
            "/oauth/v1/generate",
            params={"grant_type": "client_credentials"},
            auth=(self.s.daraja_consumer_key, self.s.daraja_consumer_secret),
        )
        if r.status_code != 200:
            raise DarajaError("Could not get a Daraja access token", r.status_code, _json(r))
        data = r.json()
        token = data["access_token"]
        ttl = max(60, int(data.get("expires_in", 3599)) - 60)
        await self.redis.set("daraja:token", token, ex=ttl)
        return token

    def _password(self) -> tuple[str, str]:
        ts = datetime.now(EAT).strftime("%Y%m%d%H%M%S")
        raw = f"{self.s.daraja_shortcode}{self.s.daraja_passkey}{ts}".encode()
        return base64.b64encode(raw).decode(), ts

    async def stk_push(self, *, phone: str, amount: int, account_reference: str, description: str) -> dict:
        password, ts = self._password()
        body = {
            "BusinessShortCode": self.s.daraja_shortcode,
            "Password": password,
            "Timestamp": ts,
            "TransactionType": "CustomerPayBillOnline",
            "Amount": amount,
            "PartyA": phone,
            "PartyB": self.s.daraja_shortcode,
            "PhoneNumber": phone,
            "CallBackURL": self.s.callback_url,
            "AccountReference": account_reference,
            "TransactionDesc": description,
        }
        r = await self.http.post("/mpesa/stkpush/v1/processrequest", json=body,
                                 headers={"Authorization": f"Bearer {await self._token()}"})
        data = _json(r)
        if r.status_code != 200 or str(data.get("ResponseCode")) != "0":
            raise DarajaError(data.get("errorMessage") or data.get("ResponseDescription") or "STK push rejected",
                              r.status_code, data)
        return data  # MerchantRequestID, CheckoutRequestID, CustomerMessage, ...

    async def stk_query(self, checkout_request_id: str) -> dict:
        password, ts = self._password()
        body = {"BusinessShortCode": self.s.daraja_shortcode, "Password": password,
                "Timestamp": ts, "CheckoutRequestID": checkout_request_id}
        r = await self.http.post("/mpesa/stkpushquery/v1/query", json=body,
                                 headers={"Authorization": f"Bearer {await self._token()}"})
        return {"http_status": r.status_code, **_json(r)}


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
        return data if isinstance(data, dict) else {"raw": data}
    except ValueError:
        return {"raw": r.text[:500]}
