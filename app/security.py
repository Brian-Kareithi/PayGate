import hashlib
import hmac
import json
import secrets
import time

from fastapi import Depends, Header, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db import get_session
from app.models import ApiKey, Client

# ---------------------------------------------------------------- API keys
# Format: pg_<8-char prefix>_<32-char secret>. Only the SHA-256 of the full key is stored.


def generate_api_key() -> tuple[str, str, str]:
    prefix = secrets.token_hex(4)
    key = f"pg_{prefix}_{secrets.token_urlsafe(24)}"
    return key, prefix, hash_key(key)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


async def require_client(
    authorization: str = Header(default=""),
    session: AsyncSession = Depends(get_session),
) -> Client:
    scheme, _, key = authorization.partition(" ")
    parts = key.split("_")
    if scheme.lower() != "bearer" or len(parts) < 3 or parts[0] != "pg":
        raise HTTPException(401, "Missing or malformed API key. Use: Authorization: Bearer pg_...")
    row = await session.scalar(
        select(ApiKey).where(ApiKey.prefix == parts[1]).options(selectinload(ApiKey.client))
    )
    # compare_digest avoids leaking how many characters matched through timing
    if row is None or row.revoked_at is not None or not hmac.compare_digest(row.key_hash, hash_key(key)):
        raise HTTPException(401, "Invalid API key")
    return row.client


# ---------------------------------------------------------------- rate limiting (fixed one-minute window per client)


async def rate_limit(request: Request, response: Response, client: Client = Depends(require_client)) -> Client:
    redis = request.app.state.redis
    window = int(time.time() // 60)
    key = f"rl:{client.id}:{window}"
    count = await redis.incr(key)
    if count == 1:
        await redis.expire(key, 70)
    limit = client.rate_limit_per_min
    response.headers["X-RateLimit-Limit"] = str(limit)
    response.headers["X-RateLimit-Remaining"] = str(max(0, limit - count))
    if count > limit:
        retry_after = 60 - int(time.time()) % 60
        raise HTTPException(429, "Rate limit exceeded", headers={"Retry-After": str(retry_after)})
    return client


# ---------------------------------------------------------------- webhook signatures


def sign_payload(secret: str, body: bytes, timestamp: int | None = None) -> str:
    """Returns the value for the PayGate-Signature header: t=<unix time>,v1=<hex HMAC-SHA256>."""
    ts = int(time.time()) if timestamp is None else timestamp
    mac = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={ts},v1={mac}"


def verify_signature(secret: str, body: bytes, header: str, tolerance: int = 300) -> bool:
    """What a receiving app runs to check a webhook really came from the gateway."""
    try:
        fields = dict(part.split("=", 1) for part in header.split(","))
        ts = int(fields["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - ts) > tolerance:  # reject old, replayed requests
        return False
    expected = sign_payload(secret, body, ts).split("v1=")[1]
    return hmac.compare_digest(expected, fields.get("v1", ""))


def request_fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
