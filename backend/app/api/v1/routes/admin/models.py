from typing import List
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_admin
from app.models.user import User
from app.schemas.admin import (
    ModelPortfolioResponse,
    ModelPortfolioUpdateRequest,
)
from app.services.config_service import ConfigService

router = APIRouter(
    prefix="/admin/model-portfolios",
    tags=["Admin - Model Portfolios"],
)


@router.get(
    "",
    response_model=List[ModelPortfolioResponse],
    summary="Get model portfolio allocation configuration",
)
async def get_model_portfolios(
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> List[ModelPortfolioResponse]:
    """
    Return all model portfolios and their asset allocation bands.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    return await service.list_model_portfolios()


@router.put(
    "",
    response_model=ModelPortfolioResponse,
    summary="Update model portfolio allocation bands",
)
async def update_model_portfolio(
    data: ModelPortfolioUpdateRequest,
    request: Request,
    current_user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> ModelPortfolioResponse:
    """
    Update target asset allocation bands for a model portfolio.
    Enforces percentage validation and creates audit logs.
    Restricted to admin users only.
    """
    service = ConfigService(db)
    ip_address = request.client.host if request.client else None
    return await service.update_model_portfolio(
        data=data,
        actor_user_id=current_user.id,
        ip_address=ip_address,
    )
