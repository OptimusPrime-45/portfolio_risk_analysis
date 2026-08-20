from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.admin import (
    ScoringConfigResponse,
    ScoringConfigUpdateRequest,
)
from app.services.config_service import ConfigService

router = APIRouter(
    prefix="/admin/scoring",
    tags=["Admin - Scoring"],
)


@router.get(
    "",
    response_model=ScoringConfigResponse,
    summary="Get scoring configuration and severity bands",
)
async def get_scoring_config(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ScoringConfigResponse:
    """
    Return global scoring weights and severity bands.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    return await service.get_scoring_config()


@router.put(
    "",
    response_model=ScoringConfigResponse,
    summary="Update scoring weights and severity bands",
)
async def update_scoring_config(
    data: ScoringConfigUpdateRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ScoringConfigResponse:
    """
    Update global scoring weights and severity bands in an atomic transaction.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    ip_address = request.client.host if request.client else None
    return await service.update_scoring_config(
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )
