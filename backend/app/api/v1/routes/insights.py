import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_role
from app.models.user import User
from app.schemas.insight import (
    InsightActionCreate,
    InsightActionResponse,
    InsightDetailResponse,
    InsightResponse,
)
from app.services.insight_service import InsightService

router = APIRouter(prefix="/insights", tags=["Insights"])


@router.get(
    "",
    response_model=List[InsightResponse],
    summary="List insights filtered by investor, severity, type, or status"
)
async def list_insights(
    investor_id: Optional[uuid.UUID] = Query(None, description="Filter by client investor ID"),
    portfolio_id: Optional[uuid.UUID] = Query(None, description="Filter by portfolio ID"),
    analysis_run_id: Optional[uuid.UUID] = Query(None, description="Filter by analysis run ID"),
    severity: Optional[str] = Query(None, description="Filter by severity: critical, high, medium, low"),
    insight_type: Optional[str] = Query(None, description="Filter by type: risk, opportunity"),
    status: Optional[str] = Query(None, description="Filter by status: open, acknowledged, snoozed, dismissed"),
    dimension: Optional[str] = Query(None, description="Filter by dimension: instrument, sector, asset_class, cash"),
    limit: int = Query(50, ge=1, le=100),
    skip: int = Query(0, ge=0),
    current_user: User = Depends(require_role(["advisor", "admin"])),
    db: AsyncSession = Depends(get_db),
):
    """
    List portfolio insights scoped to the advisor's assigned book (or all for admins).
    """
    service = InsightService(db)
    return await service.list_insights(
        current_user=current_user,
        investor_id=investor_id,
        portfolio_id=portfolio_id,
        analysis_run_id=analysis_run_id,
        severity=severity,
        insight_type=insight_type,
        status_filter=status,
        dimension=dimension,
        limit=limit,
        skip=skip,
    )


@router.get(
    "/{id}",
    response_model=InsightDetailResponse,
    summary="Get insight detail with full explainability payload and contributing holdings"
)
async def get_insight_detail(
    id: uuid.UUID,
    current_user: User = Depends(require_role(["advisor", "admin"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Retrieves complete explainability details, contributing holdings,
    and action history for a single insight.
    """
    service = InsightService(db)
    return await service.get_insight_detail(
        insight_id=id,
        current_user=current_user,
    )


@router.post(
    "/{id}/actions",
    response_model=InsightActionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record advisor action (acknowledge, snooze, dismiss, mark_discussed, reopen)"
)
async def create_insight_action(
    id: uuid.UUID,
    payload: InsightActionCreate,
    current_user: User = Depends(require_role(["advisor"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Records an advisor workflow action on an insight, updating its state
    and recording an audit trail event.
    """
    service = InsightService(db)
    return await service.record_action(
        insight_id=id,
        action_data=payload,
        current_user=current_user,
    )
