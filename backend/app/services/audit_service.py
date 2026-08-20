import uuid
from typing import Any, Dict, Optional
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog


class AuditService:
    @staticmethod
    async def log_action(
        db: AsyncSession,
        actor_user_id: uuid.UUID,
        action: str,
        entity_type: str,
        entity_id: uuid.UUID,
        before_json: Optional[Dict[str, Any]] = None,
        after_json: Optional[Dict[str, Any]] = None,
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        """
        Record a governance/audit log entry.
        """
        entry = AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            before_json=before_json,
            after_json=after_json,
            ip_address=ip_address,
        )
        db.add(entry)
        return entry

    @staticmethod
    async def list_audit_logs(
        db: AsyncSession,
        actor_user_id: Optional[uuid.UUID] = None,
        action: Optional[str] = None,
        entity_type: Optional[str] = None,
        entity_id: Optional[uuid.UUID] = None,
        limit: int = 50,
        skip: int = 0,
    ) -> tuple[list[AuditLog], int]:
        """
        Fetch governance audit logs ordered newest first.
        """
        stmt = select(AuditLog)
        if actor_user_id:
            stmt = stmt.where(AuditLog.actor_user_id == actor_user_id)
        if action:
            stmt = stmt.where(AuditLog.action == action)
        if entity_type:
            stmt = stmt.where(AuditLog.entity_type == entity_type)
        if entity_id:
            stmt = stmt.where(AuditLog.entity_id == entity_id)

        count_stmt = stmt
        total_res = await db.execute(count_stmt)
        all_items = total_res.scalars().all()
        total = len(all_items)

        paged_stmt = stmt.order_by(desc(AuditLog.created_at)).offset(skip).limit(limit)
        res = await db.execute(paged_stmt)
        items = list(res.scalars().all())

        return items, total
