import uuid
from typing import Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.portfolio import Portfolio, PortfolioSnapshot, Holding
from app.engine.contracts import InvestorContext, PortfolioContext, HoldingContext


class PortfolioNotFoundError(Exception):
    pass


class NoLatestSnapshotError(Exception):
    pass


class PortfolioRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_analysis_contexts(
        self, portfolio_id: uuid.UUID
    ) -> Tuple[PortfolioContext, InvestorContext]:
        """
        Fetch the portfolio, its investor, and its latest snapshot with holdings.

        Maps ORM objects into pure engine dataclasses so the analysis engine
        remains independent of SQLAlchemy/database concerns.
        """
        # 1. Fetch the Portfolio and its associated Investor
        portfolio_stmt = (
            select(Portfolio)
            .options(selectinload(Portfolio.investor))
            .where(Portfolio.id == portfolio_id)
        )
        portfolio_res = await self.session.execute(portfolio_stmt)
        portfolio = portfolio_res.scalar_one_or_none()

        if portfolio is None:
            raise PortfolioNotFoundError(
                f"Portfolio with id {portfolio_id} not found."
            )

        investor = portfolio.investor
        if investor is None:
            raise ValueError(
                f"Portfolio {portfolio_id} is not associated with an investor."
            )

        # 2. Fetch the latest snapshot with holdings and instruments
        snapshot_stmt = (
            select(PortfolioSnapshot)
            .options(
                selectinload(PortfolioSnapshot.holdings).selectinload(Holding.instrument)
            )
            .where(
                PortfolioSnapshot.portfolio_id == portfolio_id,
                PortfolioSnapshot.is_latest.is_(True)
            )
        )
        snapshot_res = await self.session.execute(snapshot_stmt)
        snapshots = snapshot_res.scalars().all()

        if not snapshots:
            raise NoLatestSnapshotError(
                f"Portfolio {portfolio_id} has no latest snapshot. "
                "Please upload CAS data first."
            )

        if len(snapshots) != 1:
            raise NoLatestSnapshotError(
                f"Portfolio {portfolio_id} has an invalid latest snapshot state. "
                f"Expected exactly one latest snapshot, found {len(snapshots)}."
            )

        latest_snapshot = snapshots[0]

        investor_ctx = InvestorContext(
            investor_id=str(investor.id),
            risk_category=investor.risk_category,
            segment=investor.segment,
            age_band=investor.age_band,
            investment_objective=investor.investment_objective,
            model_portfolio_id=(
                str(investor.model_portfolio_id)
                if investor.model_portfolio_id
                else None
            ),
        )

        holding_contexts = [
            HoldingContext(
                holding_id=str(holding.id),
                instrument_id=str(holding.instrument_id),
                instrument_name=(
                    holding.instrument.name
                    if holding.instrument
                    else "Unknown Instrument"
                ),
                asset_class=(
                    holding.asset_class_override
                    or (holding.instrument.asset_class if holding.instrument else "unmapped")
                ),
                sector=(
                    holding.sector_override
                    or (holding.instrument.sector if holding.instrument else None)
                ),
                current_value=holding.current_value,
                invested_value=holding.invested_value,
                weight_pct=holding.weight_pct,
                absolute_return_pct=holding.absolute_return_pct,
                is_unmapped=(
                    holding.instrument.is_unmapped
                    if holding.instrument
                    else True
                ),
            )
            for holding in latest_snapshot.holdings
        ]

        portfolio_ctx = PortfolioContext(
            portfolio_id=str(portfolio.id),
            snapshot_id=str(latest_snapshot.id),
            as_of_date=latest_snapshot.as_of_date,
            total_current_value=latest_snapshot.total_current_value,
            total_invested_value=latest_snapshot.total_invested_value,
            cash_balance=latest_snapshot.cash_balance,
            holdings=holding_contexts,
        )

        return portfolio_ctx, investor_ctx