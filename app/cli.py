"""Admin commands.

  python -m app.cli create-client "My Shop" --webhook-url https://myshop.example.com/webhooks/paygate
  python -m app.cli new-key <client_id>
  python -m app.cli revoke-key <prefix>
"""

import argparse
import asyncio
import secrets

from sqlalchemy import select

from app.audit import audit
from app.config import get_settings
from app.db import SessionLocal, create_tables
from app.models import ApiKey, Client, utcnow
from app.security import generate_api_key


async def create_client(name: str, webhook_url: str | None, rate: int) -> None:
    async with SessionLocal() as s:
        client = Client(name=name, webhook_url=webhook_url, webhook_secret="whsec_" + secrets.token_urlsafe(24),
                        rate_limit_per_min=rate)
        s.add(client)
        await s.flush()
        key, prefix, key_hash = generate_api_key()
        s.add(ApiKey(client_id=client.id, prefix=prefix, key_hash=key_hash))
        audit(s, actor="admin", action="client.created", entity_type="client", entity_id=client.id, data={"name": name})
        await s.commit()
        print(f"Client id:       {client.id}")
        print(f"API key:         {key}")
        print(f"Webhook secret:  {client.webhook_secret}")
        print("Save the API key now. Only its hash is stored, so it cannot be shown again.")


async def new_key(client_id: str) -> None:
    async with SessionLocal() as s:
        if not await s.get(Client, client_id):
            raise SystemExit("No such client")
        key, prefix, key_hash = generate_api_key()
        s.add(ApiKey(client_id=client_id, prefix=prefix, key_hash=key_hash))
        audit(s, actor="admin", action="api_key.created", entity_type="client", entity_id=client_id, data={"prefix": prefix})
        await s.commit()
        print(f"API key: {key}")


async def revoke_key(prefix: str) -> None:
    async with SessionLocal() as s:
        row = await s.scalar(select(ApiKey).where(ApiKey.prefix == prefix))
        if not row:
            raise SystemExit("No such key")
        row.revoked_at = utcnow()
        audit(s, actor="admin", action="api_key.revoked", entity_type="client", entity_id=row.client_id, data={"prefix": prefix})
        await s.commit()
        print("Revoked.")


def main() -> None:
    p = argparse.ArgumentParser(prog="paygate")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-client"); c.add_argument("name"); c.add_argument("--webhook-url")
    c.add_argument("--rate", type=int, default=get_settings().default_rate_limit_per_min)
    k = sub.add_parser("new-key"); k.add_argument("client_id")
    r = sub.add_parser("revoke-key"); r.add_argument("prefix")
    a = p.parse_args()

    async def run():
        await create_tables()
        if a.cmd == "create-client":
            await create_client(a.name, a.webhook_url, a.rate)
        elif a.cmd == "new-key":
            await new_key(a.client_id)
        else:
            await revoke_key(a.prefix)

    asyncio.run(run())


if __name__ == "__main__":
    main()
