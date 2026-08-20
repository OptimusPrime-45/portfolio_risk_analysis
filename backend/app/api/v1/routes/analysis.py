import uuid
from typing import Annotated
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_role
from app.models.user import User
from app.schemas.analysis import (
    AnalysisCompareResponse,
    AnalysisRunDetailResponse,
)
from app.services.analysis_service import AnalysisService

router = APIRouter(tags=["Analysis"])


@router.get(
    "/analysis-runs/compare",
    response_model=AnalysisCompareResponse,
    summary="Compare two analysis runs before vs after",
)
@router.get(
    "/analysis/runs/compare",
    response_model=AnalysisCompareResponse,
    include_in_schema=False,
)
async def compare_runs(
    base_run_id: uuid.UUID = Query(..., description="ID of the earlier or base analysis run"),
    target_run_id: uuid.UUID = Query(..., description="ID of the later or target analysis run"),
    current_user: User = Depends(require_role(["advisor", "admin"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Compares two analysis runs to show delta in health score, totals, severity distribution,
    and insight resolution/emergence (Demo Scenario 15).
    """
    service = AnalysisService(db)
    return await service.compare_analysis_runs(
        base_run_id=base_run_id,
        target_run_id=target_run_id,
        current_user=current_user,
    )


@router.get(
    "/analysis-runs/{run_id}",
    response_model=AnalysisRunDetailResponse,
    summary="Get analysis run details, status, and metrics",
)
@router.get(
    "/analysis/runs/{run_id}",
    response_model=AnalysisRunDetailResponse,
    include_in_schema=False,
)
async def get_analysis_run(
    run_id: uuid.UUID,
    current_user: User = Depends(require_role(["advisor", "admin"])),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetches the status, totals, and snapshot dimension metrics for a specific analysis run.
    """
    service = AnalysisService(db)
    return await service.get_analysis_run(
        run_id=run_id,
        current_user=current_user,
    )
