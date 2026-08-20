import uuid

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models.analysis import AnalysisRun
from app.models.bonus import OverlapResult
from app.models.instrument import Instrument
from app.schemas.portfolio import FundOverlapResult, PortfolioOverlapResponse


async def get_portfolio_overlap(
    db: AsyncSession, portfolio_id: uuid.UUID
) -> PortfolioOverlapResponse:
    """
    Fetch the fund overlap matrix for the most recent analysis run of a portfolio.
    """
    # 1. Find latest analysis run for the portfolio
    result = await db.execute(
        select(AnalysisRun)
        .where(AnalysisRun.portfolio_id == portfolio_id)
        .order_by(desc(AnalysisRun.created_at))
        .limit(1)
    )
    latest_run = result.scalar_one_or_none()

    if not latest_run:
        # If no analysis runs exist, return an empty overlap list.
        return PortfolioOverlapResponse(portfolio_id=portfolio_id, overlaps=[])

    # 2. Query overlap results and join with instruments to get names
    fund_a = aliased(Instrument)
    fund_b = aliased(Instrument)

    overlap_query = (
        select(OverlapResult, fund_a.name.label("fund_a_name"), fund_b.name.label("fund_b_name"))
        .join(fund_a, OverlapResult.fund_a_instrument_id == fund_a.id)
        .join(fund_b, OverlapResult.fund_b_instrument_id == fund_b.id)
        .where(OverlapResult.analysis_run_id == latest_run.id)
    )

    db_overlaps = await db.execute(overlap_query)

    overlaps = []
    for row in db_overlaps:
        overlap, fund_a_name, fund_b_name = row
        overlaps.append(
            FundOverlapResult(
                fund_a_id=overlap.fund_a_instrument_id,
                fund_a_name=fund_a_name,
                fund_b_id=overlap.fund_b_instrument_id,
                fund_b_name=fund_b_name,
                overlap_pct=overlap.overlap_pct,
                common_holdings_count=overlap.common_holdings_count,
                overlapping_amount=overlap.overlapping_amount,
                details_json=overlap.details_json,
            )
        )

    return PortfolioOverlapResponse(portfolio_id=portfolio_id, overlaps=overlaps)
