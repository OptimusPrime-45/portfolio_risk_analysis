import uuid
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