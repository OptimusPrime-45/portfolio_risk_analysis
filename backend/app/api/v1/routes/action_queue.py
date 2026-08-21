from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_role
from app.models.user import User
from app.schemas.insight import ActionQueueItemResponse
from app.services.insight_service import InsightService

router = APIRouter(prefix="/action-queue", tags=["Action Queue"])


@router.get(
    "",
    response_model=List[ActionQueueItemResponse],
    summary="Get cross-client prioritised advisor action queue"
)
async def get_action_queue(
    severity: Optional[str] = Query(None, description="Filter by severity: critical, high, medium, low"),
    insight_type: Optional[str] = Query(None, description="Filter by type: risk, opportunity"),
    limit: int = Query(50, ge=1, le=100),
    skip: int = Query(0, ge=0),
    current_user: User = Depends(require_role(["advisor", "admin"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Returns the prioritised action queue across all clients in the advisor's book.
    Insights are ranked by Severity (Critical > High > Medium > Low) -> Priority Score -> Affected ₹.
    Excludes dismissed and actively snoozed insights.
    """
    service = InsightService(db)
    return await service.get_action_queue(
        current_user=current_user,
        severity=severity,
        insight_type=insight_type,
        limit=limit,
        skip=skip,
    )
