"""Audit log recording helper."""

from typing import Any, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.governance import AuditLog


async def record_audit(
    db: AsyncSession,
    *,
    actor: str,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    details: Optional[dict[str, Any]] = None,
) -> AuditLog:
    """Append an audit log entry to the current transaction."""
    entry = AuditLog(
        actor=actor,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=details or {},
    )
    db.add(entry)
    return entry
