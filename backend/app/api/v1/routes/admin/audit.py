import uuid
from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.admin import (
    AuditLogListResponse,
    AuditLogResponse,
)
from app.services.audit_service import AuditService

router = APIRouter(
    prefix="/admin/audit-logs",
    tags=["Admin - Audit Logs"],
)


@router.get(
    "",
    response_model=AuditLogListResponse,
    summary="Get governance/audit logs",
)
async def list_audit_logs(
    actor_user_id: Optional[uuid.UUID] = Query(None, description="Filter by actor user ID"),
    action: Optional[str] = Query(None, description="Filter by action name"),
    entity_type: Optional[str] = Query(None, description="Filter by entity type"),
    entity_id: Optional[uuid.UUID] = Query(None, description="Filter by entity ID"),
    limit: int = Query(50, ge=1, le=200, description="Max records to return"),
    skip: int = Query(0, ge=0, description="Offset records"),
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AuditLogListResponse:
    """
    Return paginated governance audit log records ordered newest first.
    Restricted to admin users only.
    """
    items, total = await AuditService.list_audit_logs(
        db=db,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        limit=limit,
        skip=skip,
    )
    return AuditLogListResponse(
        items=[AuditLogResponse.model_validate(item) for item in items],
        total=total,
    )
