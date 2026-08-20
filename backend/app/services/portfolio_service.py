import uuid
from decimal import Decimal
from typing import List

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.portfolio import Holding, PortfolioSnapshot
from app.schemas.portfolio import (
    HoldingResponse,
    MetricItem,
    PortfolioSummaryResponse,
)


class PortfolioService:

    # ============================================================
    # SNAPSHOTS
    # ============================================================

    @staticmethod
    async def get_snapshots(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
    ) -> List[PortfolioSnapshot]:
        """
        Return all snapshots for a portfolio.

        Newest snapshot is returned first.
        """

        stmt = (
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.portfolio_id
                == portfolio_id
            )
            .order_by(
                desc(PortfolioSnapshot.as_of_date),
                desc(PortfolioSnapshot.created_at),
            )
        )

        result = await db.execute(stmt)

        return list(result.scalars().all())

    # ============================================================
    # PORTFOLIO SUMMARY
    # ============================================================

    @staticmethod
    async def get_summary(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
    ) -> PortfolioSummaryResponse:
        """
        Return the current/latest portfolio summary.

        Includes:

        - Portfolio totals
        - Cash balance
        - Asset allocation
        - Sector allocation
        - Category allocation
        - Top 10 holdings
        - Latest health score
        """

        # --------------------------------------------------------
        # Latest snapshot
        # --------------------------------------------------------

        snapshot_stmt = (
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.portfolio_id
                == portfolio_id,
                PortfolioSnapshot.is_latest.is_(True),
            )
            .limit(1)
        )

        snapshot_result = await db.execute(
            snapshot_stmt
        )

        snapshot = (
            snapshot_result.scalar_one_or_none()
        )

        # --------------------------------------------------------
        # No snapshot
        # --------------------------------------------------------

        if snapshot is None:
            return PortfolioSummaryResponse(
                portfolio_id=portfolio_id,
                snapshot_id=None,
                as_of_date=None,
                total_invested=Decimal("0.00"),
                total_current_value=Decimal("0.00"),
                total_unrealised_gain=Decimal("0.00"),
                absolute_return_pct=Decimal("0.00"),
                cash_balance=Decimal("0.00"),
                holdings_count=0,
                health_score=None,
                asset_allocation=[],
                sector_allocation=[],
                category_allocation=[],
                top_holdings=[],
            )

        # --------------------------------------------------------
        # Metrics
        # --------------------------------------------------------

        metrics_stmt = (
            select(PortfolioMetric)
            .where(
                PortfolioMetric.snapshot_id
                == snapshot.id
            )
            .order_by(
                PortfolioMetric.dimension_type,
                desc(PortfolioMetric.weight_pct),
            )
        )

        metrics_result = await db.execute(
            metrics_stmt
        )

        metrics = list(
            metrics_result.scalars().all()
        )

        asset_allocation = (
            PortfolioService._build_metric_items(
                metrics,
                "asset_class",
            )
        )

        sector_allocation = (
            PortfolioService._build_metric_items(
                metrics,
                "sector",
            )
        )

        category_allocation = (
            PortfolioService._build_metric_items(
                metrics,
                "sub_category",
            )
        )

        # --------------------------------------------------------
        # Top holdings
        # --------------------------------------------------------

        holdings_stmt = (
            select(Holding)
            .where(
                Holding.snapshot_id
                == snapshot.id
            )
            .options(
                selectinload(Holding.instrument)
            )
            .order_by(
                desc(Holding.weight_pct)
            )
            .limit(10)
        )

        holdings_result = await db.execute(
            holdings_stmt
        )

        holdings = list(
            holdings_result.scalars().all()
        )

        top_holdings = [
            PortfolioService._to_holding_response(
                holding
            )
            for holding in holdings
        ]

        # --------------------------------------------------------
        # Latest analysis
        # --------------------------------------------------------

        analysis_stmt = (
            select(AnalysisRun)
            .where(
                AnalysisRun.snapshot_id
                == snapshot.id
            )
            .order_by(
                desc(AnalysisRun.created_at)
            )
            .limit(1)
        )

        analysis_result = await db.execute(
            analysis_stmt
        )

        analysis_run = (
            analysis_result.scalar_one_or_none()
        )

        health_score = (
            analysis_run.health_score
            if analysis_run
            else None
        )

        # --------------------------------------------------------
        # Absolute return
        # --------------------------------------------------------

        absolute_return_pct = (
            PortfolioService._calculate_return_pct(
                invested_value=(
                    snapshot.total_invested_value
                ),
                unrealised_gain=(
                    snapshot.total_unrealised_gain
                ),
            )
        )

        # --------------------------------------------------------
        # Response
        # --------------------------------------------------------

        return PortfolioSummaryResponse(
            portfolio_id=portfolio_id,
            snapshot_id=snapshot.id,
            as_of_date=snapshot.as_of_date,
            total_invested=(
                snapshot.total_invested_value
            ),
            total_current_value=(
                snapshot.total_current_value
            ),
            total_unrealised_gain=(
                snapshot.total_unrealised_gain
            ),
            absolute_return_pct=(
                absolute_return_pct
            ),
            cash_balance=snapshot.cash_balance,
            holdings_count=snapshot.holdings_count,
            health_score=health_score,
            asset_allocation=asset_allocation,
            sector_allocation=sector_allocation,
            category_allocation=category_allocation,
            top_holdings=top_holdings,
        )

    # ============================================================
    # HOLDINGS
    # ============================================================

    @staticmethod
    async def get_holdings(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
    ) -> List[HoldingResponse]:
        """
        Return holdings belonging to the latest portfolio snapshot.
        """

        # --------------------------------------------------------
        # Latest snapshot
        # --------------------------------------------------------

        snapshot_stmt = (
            select(PortfolioSnapshot)
            .where(
                PortfolioSnapshot.portfolio_id
                == portfolio_id,
                PortfolioSnapshot.is_latest.is_(True),
            )
            .limit(1)
        )

        snapshot_result = await db.execute(
            snapshot_stmt
        )

        snapshot = (
            snapshot_result.scalar_one_or_none()
        )

        if snapshot is None:
            return []

        # --------------------------------------------------------
        # Holdings
        # --------------------------------------------------------

        holdings_stmt = (
            select(Holding)
            .where(
                Holding.snapshot_id
                == snapshot.id
            )
            .options(
                selectinload(Holding.instrument)
            )
            .order_by(
                desc(Holding.weight_pct)
            )
        )

        holdings_result = await db.execute(
            holdings_stmt
        )

        holdings = list(
            holdings_result.scalars().all()
        )

        return [
            PortfolioService._to_holding_response(
                holding
            )
            for holding in holdings
        ]

    # ============================================================
    # HELPERS
    # ============================================================

    @staticmethod
    def _build_metric_items(
        metrics: List[PortfolioMetric],
        dimension_type: str,
    ) -> List[MetricItem]:
        """
        Convert PortfolioMetric rows into MetricItem DTOs.
        """

        return [
            MetricItem(
                name=metric.dimension_value,
                invested_value=(
                    metric.invested_value
                ),
                current_value=(
                    metric.current_value
                ),
                weight_pct=metric.weight_pct,
                holdings_count=(
                    metric.holdings_count
                ),
            )
            for metric in metrics
            if metric.dimension_type
            == dimension_type
        ]

    @staticmethod
    def _calculate_return_pct(
        invested_value: Decimal,
        unrealised_gain: Decimal,
    ) -> Decimal:
        """
        Calculate portfolio absolute return percentage.

        Return % =
            unrealised gain / invested value * 100
        """

        if invested_value <= Decimal("0.00"):
            return Decimal("0.00")

        return (
            unrealised_gain
            / invested_value
            * Decimal("100.00")
        )

    @staticmethod
    def _to_holding_response(
        holding: Holding,
    ) -> HoldingResponse:
        """
        Convert a Holding ORM object into HoldingResponse.
        """

        instrument = holding.instrument

        if instrument is None:
            raise ValueError(
                f"Instrument {holding.instrument_id} "
                "could not be loaded for holding "
                f"{holding.id}"
            )

        return HoldingResponse(
            id=holding.id,
            snapshot_id=holding.snapshot_id,
            instrument_id=holding.instrument_id,

            isin=instrument.isin,
            scheme_code=instrument.scheme_code,
            symbol=instrument.symbol,
            name=instrument.name,

            instrument_type=(
                instrument.instrument_type
            ),

            asset_class=(
                holding.asset_class_override
                or instrument.asset_class
            ),

            sub_category=(
                instrument.sub_category
            ),

            sector=(
                holding.sector_override
                or instrument.sector
            ),

            amc_or_issuer=(
                instrument.amc_or_issuer
            ),

            folio_number=holding.folio_number,

            units=holding.units,

            avg_cost_price=(
                holding.avg_cost_price
            ),

            current_price=(
                holding.current_price
            ),

            price_date=holding.price_date,

            invested_value=(
                holding.invested_value
            ),

            current_value=(
                holding.current_value
            ),

            unrealised_gain=(
                holding.unrealised_gain
            ),

            absolute_return_pct=(
                holding.absolute_return_pct
            ),

            weight_pct=holding.weight_pct,

            is_unmapped=(
                instrument.is_unmapped
            ),
        )