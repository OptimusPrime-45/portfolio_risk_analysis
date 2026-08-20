"""Governance trail. Every config write and every insight action lands here."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.audit import AuditLog


def jsonable(value: Any) -> Any:
    """Coerce ORM-ish values into something JSONB will accept losslessly.

    Decimals become strings rather than floats: an audit row that rounds the
    threshold it is meant to prove is worse than no audit row.
    """
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, float):
        return format(Decimal(str(value)), "f")
    if isinstance(value, (UUID,)):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    return str(value)


async def log(
    db: AsyncSession,
    actor_user_id: UUID,
    action: str,
    entity_type: str,
    entity_id: UUID,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    ip: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_user_id=actor_user_id,
        action=str(action.value if hasattr(action, "value") else action),
        entity_type=entity_type,
        entity_id=entity_id,
        before_json=jsonable(before) if before is not None else None,
        after_json=jsonable(after) if after is not None else None,
        ip_address=(ip or None) and str(ip)[:45],
    )
    db.add(entry)
    await db.flush()
    return entry


async def for_entity(
    db: AsyncSession, entity_type: str, entity_id: UUID, limit: int = 50
) -> list[AuditLog]:
    stmt = (
        select(AuditLog)
        .options(selectinload(AuditLog.actor))
        .where(AuditLog.entity_type == entity_type, AuditLog.entity_id == entity_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
    )
    return list((await db.execute(stmt)).scalars().unique().all())
