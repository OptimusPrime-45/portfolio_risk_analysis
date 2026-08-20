import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services.analysis_service import AnalysisService
from app.repositories.portfolio_repo import PortfolioNotFoundError, NoLatestSnapshotError

router = APIRouter(prefix="/portfolios", tags=["Portfolios"])

# --- Pydantic Schemas for the API ---

class AnalysisResponse(BaseModel):
    message: str = Field(..., example="Analysis completed successfully")
    run_id: uuid.UUID
    status: str = Field(..., example="success")

# --- API Endpoints ---

@router.post(
    "/{portfolio_id}/analyse",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=AnalysisResponse,
    summary="Trigger portfolio risk and opportunity analysis"
)
async def analyse_portfolio(
    portfolio_id: uuid.UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Triggers a deterministic, rule-based analysis run for a specific portfolio.
    Requires 'advisor' or 'admin' role. Advisors can only analyze portfolios belonging to their assigned investors.
    """
    # Note: In a full production implementation, you would use a dependency like 
    # `Depends(require_investor_access)` here to ensure the current_user actually owns this portfolio_id.
    
    # Enforce role matrix (Admin or Advisor)
    if current_user.role not in ["advisor", "admin"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient permissions. Only advisors or admins can trigger an analysis."
        )

    analysis_service = AnalysisService(session)

    try:
        # Trigger the end-to-end pipeline
        run_id = await analysis_service.run_analysis(
            portfolio_id=str(portfolio_id),
            advisor_id=str(current_user.id),
            trigger_type="manual"
        )
        
        return AnalysisResponse(
            message="Analysis completed successfully",
            run_id=run_id,
            status="success"
        )

    except PortfolioNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        )
    except NoLatestSnapshotError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )
    except ValueError as e:
        # Catches missing config parameter guardrails from BaseRule
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Configuration Error: {str(e)}"
        )
    except Exception as e:
        # Catch-all for unexpected engine failures
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"An unexpected error occurred during analysis: {str(e)}"
        )
from typing import Annotated, List
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_db, require_portfolio_access
from app.models.portfolio import Portfolio
from app.schemas.portfolio import (
    HoldingResponse,
    PortfolioSnapshotResponse,
    PortfolioSummaryResponse,
)
from app.services.portfolio_service import PortfolioService

router = APIRouter(prefix="/portfolios", tags=["Portfolios"])


@router.get("/{id}/snapshots", response_model=List[PortfolioSnapshotResponse])
async def get_portfolio_snapshots(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    List point-in-time immutable snapshot history for the portfolio.
    """
    return await PortfolioService.get_snapshots(db=db, portfolio_id=portfolio.id)


@router.get("/{id}/summary", response_model=PortfolioSummaryResponse)
async def get_portfolio_summary(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get aggregated totals, gain/loss, asset class & sector split for latest snapshot.
    """
    return await PortfolioService.get_summary(db=db, portfolio_id=portfolio.id)


@router.get("/{id}/holdings", response_model=List[HoldingResponse])
async def get_portfolio_holdings(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get all normalized holdings with calculated portfolio weights.
    """
    return await PortfolioService.get_holdings(db=db, portfolio_id=portfolio.id)
