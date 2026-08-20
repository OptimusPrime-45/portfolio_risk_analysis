import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.portfolio import PortfolioOverlapResponse
from app.services.portfolio_service import get_portfolio_overlap

router = APIRouter(tags=["Portfolios"])


# Mock user dependency
async def get_current_user():
    return uuid.uuid4()


@router.get(
    "/{portfolio_id}/overlap",
    response_model=PortfolioOverlapResponse,
    summary="Get the fund overlap matrix for a portfolio",
    status_code=200,
)
async def get_overlap(
    portfolio_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> PortfolioOverlapResponse:
    """
    Retrieve the pairwise fund overlap matrix for the given portfolio's latest analysis run.
    This helps advisors see which mutual funds hold the same underlying stocks.
    """
    # Assuming ownership verification would happen here in a full implementation
    return await get_portfolio_overlap(db=db, portfolio_id=portfolio_id)
