"""
Model portfolio mapping and fit endpoints.

All three endpoints sit under the existing /investors prefix and reuse
the require_investor_access dependency that enforces advisor book ownership.

GET  /investors/{id}/model-portfolio/recommendation
     Deterministic recommendation — never writes to DB.

PUT  /investors/{id}/model-portfolio
     Assigns a model portfolio via the existing InvestorService.update_investor
     path, which already handles audit logging and re-analysis triggering.

GET  /investors/{id}/model-portfolio/fit
     Current portfolio vs model allocation bands.
     Uses existing PortfolioMetric data — no duplicate allocation algorithm.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_investor_access
from app.models.investor import Investor
from app.models.user import User
from app.schemas.investor import InvestorResponse, InvestorUpdate
from app.schemas.model_portfolio_mapping import (
    AllocationFitResponse,
    MappingRecommendationResponse,
    ModelPortfolioAssignRequest,
)
from app.services.model_portfolio_mapping_service import ModelPortfolioMappingService
from app.services.investor_service import InvestorService
from app.core.dependencies import get_current_user

router = APIRouter(prefix="/investors", tags=["Model Portfolio Mapping"])


@router.get(
    "/{id}/model-portfolio/recommendation",
    response_model=MappingRecommendationResponse,
    summary="Get the deterministic model portfolio recommendation for an investor",
)
async def get_model_portfolio_recommendation(
    investor: Annotated[Investor, Depends(require_investor_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> MappingRecommendationResponse:
    """
    Returns the recommended model portfolio for this investor along with
    a structured explanation.

    This endpoint is **read-only** — it does not change investor.model_portfolio_id.

    The recommendation uses:
    - `risk_category` as the primary filter
    - `investment_objective` keyword affinity as a tiebreaker
    - `version` as a final tiebreaker (higher = preferred)

    When no model portfolio can be determined from available data,
    `cannot_determine` is True and no recommendation is made.

    Advisors see only their own book; admins see the whole firm.
    Enforcement is via `require_investor_access`.
    """
    service = ModelPortfolioMappingService(db)
    return await service.recommend(investor)


@router.put(
    "/{id}/model-portfolio",
    response_model=InvestorResponse,
    summary="Explicitly assign a model portfolio to an investor",
)
async def assign_model_portfolio(
    investor: Annotated[Investor, Depends(require_investor_access)],
    data: ModelPortfolioAssignRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> Investor:
    """
    Persists the selected model portfolio on the investor record.

    This calls the **existing** `InvestorService.update_investor` with
    `model_portfolio_id` — reusing the existing audit log + re-analysis
    trigger already present in that service.  Nothing is duplicated.

    The endpoint validates that the model portfolio is active before
    delegating.  A 404 is returned if the portfolio does not exist.
    """
    # Validate the model portfolio exists and is active
    from sqlalchemy import select
    from app.models.config import ModelPortfolio
    from fastapi import HTTPException, status

    mp_result = await db.execute(
        select(ModelPortfolio).where(
            ModelPortfolio.id == data.model_portfolio_id,
            ModelPortfolio.is_active.is_(True),
        )
    )
    if mp_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No active model portfolio found with id {data.model_portfolio_id}.",
        )

    # Delegate to the existing update path which handles audit + re-analysis
    update_data = InvestorUpdate(model_portfolio_id=data.model_portfolio_id)
    return await InvestorService.update_investor(
        db=db,
        investor=investor,
        data=update_data,
    )


@router.get(
    "/{id}/model-portfolio/fit",
    response_model=AllocationFitResponse,
    summary="Compare the investor's current portfolio against the model allocation bands",
)
async def get_model_portfolio_fit(
    investor: Annotated[Investor, Depends(require_investor_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AllocationFitResponse:
    """
    Compares the investor's current portfolio allocation (from the latest
    PortfolioMetric records) against the model portfolio's allocation bands.

    Uses the assigned model portfolio (investor.model_portfolio_id).
    Falls back to the recommendation if none is assigned.

    Possible per-asset statuses: within_band | above_band | below_band.

    The fit calculation reads from existing `PortfolioMetric` rows —
    the same data the PS-03 analysis engine already wrote.  It does NOT
    re-calculate allocation from holdings.

    Empty portfolio → current_pct = 0 for all classes.
    Unmapped instruments → not included in asset_class metrics (existing PS-03 behaviour).
    """
    service = ModelPortfolioMappingService(db)
    return await service.compute_fit(investor)
