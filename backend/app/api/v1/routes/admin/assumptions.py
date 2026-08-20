from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.assumption import (
    AssumptionSetCreate,
    AssumptionSetListResponse,
    AssumptionSetResponse,
)
from app.services.assumption_service import AssumptionService

router = APIRouter(
    prefix="/admin/assumptions",
    tags=["Admin - Assumptions"],
)


@router.get(
    "",
    response_model=AssumptionSetListResponse,
    summary="List every version of the capital-market assumptions",
)
async def list_assumption_sets(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AssumptionSetListResponse:
    """
    Full version history, newest first.

    History is the point: any probability the system has ever displayed must be
    traceable to the exact assumption set that produced it.
    """
    service = AssumptionService(db)
    return await service.list_assumption_sets()


@router.get(
    "/active",
    response_model=AssumptionSetResponse,
    summary="Get the assumption set currently in force",
)
async def get_active_assumption_set(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AssumptionSetResponse:
    service = AssumptionService(db)
    active = await service.get_active_or_404()
    return AssumptionSetResponse.model_validate(active)


@router.put(
    "",
    response_model=AssumptionSetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new version of the capital-market assumptions",
)
async def create_or_version_assumption_set(
    data: AssumptionSetCreate,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> AssumptionSetResponse:
    """
    Save a new version and supersede the current one.

    There is no update-in-place. The previous set is retained, deactivated and
    given a superseded_by pointer; the write is audit-logged with before/after.
    This is what makes the demo's closing scene work - lower the equity return
    assumption, re-run, and show exactly which assumption moved, by whom, when.

    Admin only. An advisor calling this gets 403 from the API.
    """
    service = AssumptionService(db)
    ip_address = request.client.host if request.client else None
    return await service.create_or_version_assumption_set(
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )
