from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditLog


def audit(session: AsyncSession, *, actor: str, action: str, entity_type: str, entity_id: str, data: dict | None = None) -> None:
    """Adds an audit row to the current transaction, so it is saved together with the change it describes."""
    session.add(AuditLog(actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, data=data))
