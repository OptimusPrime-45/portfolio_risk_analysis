import uuid
from typing import Annotated, List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import get_current_user, get_db, require_portfolio_access
from app.models.portfolio import Portfolio
from app.models.user import User
from app.repositories.portfolio_repo import NoLatestSnapshotError, PortfolioNotFoundError
from app.schemas.portfolio import (
    CashBalanceUpdateRequest,
    HoldingCreateRequest,
    HoldingResponse,
    HoldingUpdateRequest,
    PortfolioBatchUpdateRequest,
    PortfolioEditResponse,
    PortfolioSnapshotResponse,
    PortfolioSummaryResponse,
    FundOverlapMatrix,
)
from app.services.analysis_service import AnalysisService
from app.services.portfolio_service import PortfolioService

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
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Triggers a deterministic, rule-based analysis run for a specific portfolio.
    Accessible to advisors (for their book), admins (firm-wide), and investors (for their own portfolio).
    """
    analysis_service = AnalysisService(session)

    try:
        if current_user.role == "advisor":
            advisor_id = str(current_user.id)
            trigger_type = "manual"
        elif current_user.role == "investor":
            advisor_id = str(portfolio.investor.advisor_id) if portfolio.investor and portfolio.investor.advisor_id else str(current_user.id)
            trigger_type = "investor_manual"
        else: # admin
            advisor_id = str(portfolio.investor.advisor_id) if portfolio.investor and portfolio.investor.advisor_id else str(current_user.id)
            trigger_type = "admin_manual"

        # Trigger the end-to-end pipeline
        run_id = await analysis_service.run_analysis(
            portfolio_id=str(portfolio.id),
            advisor_id=advisor_id,
            trigger_type=trigger_type,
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


@router.get("/{id}/overlap", response_model=FundOverlapMatrix)
async def get_fund_overlap(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get mutual fund overlap matrix for the portfolio.
    """
    return await PortfolioService.get_fund_overlap(db=db, portfolio_id=portfolio.id)


@router.put("/{id}/holdings", response_model=PortfolioEditResponse)
async def update_portfolio_holdings(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    data: PortfolioBatchUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Batch update all holdings and liquid cash balance in the portfolio.
    Creates a new snapshot, recomputes metrics & weights, and triggers analysis.
    """
    return await PortfolioService.update_portfolio_holdings(
        db=db,
        portfolio_id=portfolio.id,
        data=data,
        current_user=current_user,
    )


@router.post("/{id}/holdings", response_model=PortfolioEditResponse, status_code=status.HTTP_201_CREATED)
async def add_portfolio_holding(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    data: HoldingCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Add a new holding into the portfolio and trigger re-analysis.
    """
    return await PortfolioService.add_holding(
        db=db,
        portfolio_id=portfolio.id,
        data=data,
        current_user=current_user,
    )


@router.patch("/{id}/holdings/{holding_id}", response_model=PortfolioEditResponse)
async def update_single_holding(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    holding_id: uuid.UUID,
    data: HoldingUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update units, cost, price, or overrides for a single holding and re-analyse.
    """
    return await PortfolioService.update_single_holding(
        db=db,
        portfolio_id=portfolio.id,
        holding_id=holding_id,
        data=data,
        current_user=current_user,
    )


@router.delete("/{id}/holdings/{holding_id}", response_model=PortfolioEditResponse)
async def delete_portfolio_holding(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    holding_id: uuid.UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Remove a holding from the portfolio and trigger re-analysis.
    """
    return await PortfolioService.delete_holding(
        db=db,
        portfolio_id=portfolio.id,
        holding_id=holding_id,
        current_user=current_user,
    )


@router.patch("/{id}/cash", response_model=PortfolioEditResponse)
async def update_cash_balance(
    portfolio: Annotated[Portfolio, Depends(require_portfolio_access)],
    data: CashBalanceUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Update liquid cash balance reserve and trigger re-analysis.
    """
    return await PortfolioService.update_cash_balance(
        db=db,
        portfolio_id=portfolio.id,
        cash_balance=data.cash_balance,
        current_user=current_user,
    )

