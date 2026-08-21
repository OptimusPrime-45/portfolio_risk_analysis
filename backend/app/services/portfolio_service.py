import uuid
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy import desc, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.user import User
from app.schemas.portfolio import (
    HoldingCreateRequest,
    HoldingInput,
    HoldingResponse,
    HoldingUpdateRequest,
    MetricItem,
    PortfolioBatchUpdateRequest,
    PortfolioEditResponse,
    PortfolioSummaryResponse,
)
from app.services.analysis_service import AnalysisService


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

    # ============================================================
    # PORTFOLIO EDITING & RE-ANALYSIS
    # ============================================================

    @staticmethod
    async def _resolve_instrument(
        db: AsyncSession,
        h: HoldingInput,
    ) -> Instrument:
        """
        Resolve an instrument by ID, scheme code, ISIN, symbol, or name.
        Creates a custom instrument if not existing.
        """
        if h.instrument_id:
            inst = await db.get(Instrument, h.instrument_id)
            if inst:
                return inst

        if h.scheme_code:
            stmt = select(Instrument).where(Instrument.scheme_code == h.scheme_code, Instrument.is_active.is_(True)).limit(1)
            inst = (await db.execute(stmt)).scalar_one_or_none()
            if inst:
                return inst

        if h.isin:
            stmt = select(Instrument).where(Instrument.isin == h.isin, Instrument.is_active.is_(True)).limit(1)
            inst = (await db.execute(stmt)).scalar_one_or_none()
            if inst:
                return inst

        if h.symbol:
            stmt = select(Instrument).where(Instrument.symbol == h.symbol, Instrument.is_active.is_(True)).limit(1)
            inst = (await db.execute(stmt)).scalar_one_or_none()
            if inst:
                return inst

        if h.name:
            stmt = select(Instrument).where(Instrument.name == h.name, Instrument.is_active.is_(True)).limit(1)
            inst = (await db.execute(stmt)).scalar_one_or_none()
            if inst:
                return inst

        # Auto-create custom instrument if none matched
        inst_name = h.name or h.scheme_code or h.symbol or "Custom Instrument"
        inst = Instrument(
            id=uuid.uuid4(),
            name=inst_name,
            scheme_code=h.scheme_code,
            isin=h.isin,
            symbol=h.symbol,
            instrument_type="equity" if (h.asset_class or "").lower() == "equity" else "mutual_fund",
            asset_class=(h.asset_class or "equity").lower(),
            sub_category=h.sub_category,
            sector=h.sector,
            currency="INR",
            is_active=True,
        )
        db.add(inst)
        await db.flush()
        return inst

    @staticmethod
    async def _build_and_persist_metrics(
        db: AsyncSession,
        snapshot_id: uuid.UUID,
        holdings: List[Dict[str, Any]],
        total_current: Decimal,
    ) -> None:
        """
        Build and persist PortfolioMetric rows for asset_class, sector, and sub_category.
        """
        def aggregate(dimension_key: str) -> Dict[str, Dict[str, Any]]:
            aggregation: Dict[str, Dict[str, Any]] = {}
            for h in holdings:
                val = h.get(dimension_key) or "Unclassified"
                key = str(val).strip() if val else "Unclassified"
                if not key:
                    key = "Unclassified"
                if key not in aggregation:
                    aggregation[key] = {
                        "invested": Decimal("0.00"),
                        "current": Decimal("0.00"),
                        "count": 0,
                    }
                aggregation[key]["invested"] += h["invested_value"]
                aggregation[key]["current"] += h["current_value"]
                aggregation[key]["count"] += 1
            return aggregation

        dimensions = [
            ("asset_class", "asset_class"),
            ("sector", "sector"),
            ("sub_category", "sub_category"),
        ]

        for dim_key, dim_type in dimensions:
            grouped = aggregate(dim_key)
            for dim_val, grp_data in grouped.items():
                weight = Decimal("0.00")
                if total_current > Decimal("0.00"):
                    weight = ((grp_data["current"] / total_current) * Decimal("100.00")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
                metric = PortfolioMetric(
                    snapshot_id=snapshot_id,
                    dimension_type=dim_type,
                    dimension_value=dim_val,
                    invested_value=grp_data["invested"],
                    current_value=grp_data["current"],
                    weight_pct=weight,
                    holdings_count=grp_data["count"],
                )
                db.add(metric)

    @staticmethod
    async def update_portfolio_holdings(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
        data: PortfolioBatchUpdateRequest,
        current_user: User,
    ) -> PortfolioEditResponse:
        """
        Batch update portfolio holdings and cash balance.
        Creates a new immutable PortfolioSnapshot, updates metrics, and triggers deterministic analysis.
        """
        pf_stmt = (
            select(Portfolio)
            .options(selectinload(Portfolio.investor))
            .where(Portfolio.id == portfolio_id)
        )
        pf_res = await db.execute(pf_stmt)
        portfolio = pf_res.scalar_one_or_none()
        if not portfolio:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Portfolio {portfolio_id} not found."
            )

        investor = portfolio.investor
        if not investor:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Portfolio is not linked to an active investor profile."
            )

        # Retrieve current snapshot to fallback cash_balance
        snap_stmt = select(PortfolioSnapshot).where(
            PortfolioSnapshot.portfolio_id == portfolio_id,
            PortfolioSnapshot.is_latest.is_(True),
        )
        snap_res = await db.execute(snap_stmt)
        latest_snap = snap_res.scalar_one_or_none()

        cash_balance = (
            data.cash_balance
            if data.cash_balance is not None
            else (latest_snap.cash_balance if latest_snap else Decimal("0.00"))
        )

        validated_holdings: List[Dict[str, Any]] = []
        for h_input in data.holdings:
            inst = await PortfolioService._resolve_instrument(db, h_input)
            units = Decimal(str(h_input.units))
            current_price = Decimal(str(h_input.current_price))
            avg_cost = Decimal(str(h_input.avg_cost_price)) if h_input.avg_cost_price is not None else current_price

            invested_val = (units * avg_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            current_val = (units * current_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            gain = current_val - invested_val
            ret_pct = Decimal("0.00")
            if invested_val > Decimal("0.00"):
                ret_pct = ((gain / invested_val) * Decimal("100.00")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

            asset_class = (h_input.asset_class or inst.asset_class or "equity").lower()
            sector = h_input.sector or inst.sector
            sub_cat = h_input.sub_category or inst.sub_category

            validated_holdings.append({
                "instrument_id": inst.id,
                "folio_number": h_input.folio_number,
                "units": units,
                "avg_cost_price": avg_cost,
                "current_price": current_price,
                "invested_value": invested_val,
                "current_value": current_val,
                "unrealised_gain": gain,
                "absolute_return_pct": ret_pct,
                "asset_class": asset_class,
                "sector": sector,
                "sub_category": sub_cat,
            })

        total_invested = sum((h["invested_value"] for h in validated_holdings), Decimal("0.00"))
        total_current_holdings = sum((h["current_value"] for h in validated_holdings), Decimal("0.00"))
        total_current = total_current_holdings + cash_balance
        total_gain = total_current - total_invested

        # Mark older snapshots as not latest
        await db.execute(
            update(PortfolioSnapshot)
            .where(PortfolioSnapshot.portfolio_id == portfolio_id)
            .values(is_latest=False)
        )

        new_snapshot = PortfolioSnapshot(
            id=uuid.uuid4(),
            portfolio_id=portfolio_id,
            as_of_date=date.today(),
            total_invested_value=total_invested,
            total_current_value=total_current,
            total_unrealised_gain=total_gain,
            cash_balance=cash_balance,
            holdings_count=len(validated_holdings),
            is_latest=True,
        )
        db.add(new_snapshot)
        await db.flush()

        for h in validated_holdings:
            weight = Decimal("0.00")
            if total_current > Decimal("0.00"):
                weight = ((h["current_value"] / total_current) * Decimal("100.00")).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

            holding_row = Holding(
                id=uuid.uuid4(),
                snapshot_id=new_snapshot.id,
                instrument_id=h["instrument_id"],
                folio_number=h["folio_number"],
                units=h["units"],
                avg_cost_price=h["avg_cost_price"],
                current_price=h["current_price"],
                price_date=date.today(),
                invested_value=h["invested_value"],
                current_value=h["current_value"],
                unrealised_gain=h["unrealised_gain"],
                absolute_return_pct=h["absolute_return_pct"],
                weight_pct=weight,
                asset_class_override=h["asset_class"],
                sector_override=h["sector"],
            )
            db.add(holding_row)

        await PortfolioService._build_and_persist_metrics(
            db=db,
            snapshot_id=new_snapshot.id,
            holdings=validated_holdings,
            total_current=total_current,
        )
        await db.commit()

        # Deterministic analysis run
        advisor_id_str = str(investor.advisor_id) if investor and investor.advisor_id else str(current_user.id)
        analysis_service = AnalysisService(db)
        run_id = await analysis_service.run_analysis(
            portfolio_id=str(portfolio_id),
            advisor_id=advisor_id_str,
            trigger_type="investor_edit" if current_user.role == "investor" else "manual",
        )

        summary = await PortfolioService.get_summary(db=db, portfolio_id=portfolio_id)

        return PortfolioEditResponse(
            message="Portfolio updated and re-evaluated successfully",
            portfolio_id=portfolio_id,
            snapshot_id=new_snapshot.id,
            analysis_run_id=run_id,
            total_invested_value=total_invested,
            total_current_value=total_current,
            total_unrealised_gain=total_gain,
            cash_balance=cash_balance,
            holdings_count=len(validated_holdings),
            health_score=summary.health_score if summary else None,
            summary=summary,
        )

    @staticmethod
    async def add_holding(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
        data: HoldingCreateRequest,
        current_user: User,
    ) -> PortfolioEditResponse:
        current_holdings = await PortfolioService.get_holdings(db=db, portfolio_id=portfolio_id)
        latest_summary = await PortfolioService.get_summary(db=db, portfolio_id=portfolio_id)

        inputs: List[HoldingInput] = [
            HoldingInput(
                id=h.id,
                instrument_id=h.instrument_id,
                name=h.name,
                scheme_code=h.scheme_code,
                isin=h.isin,
                symbol=h.symbol,
                asset_class=h.asset_class,
                sub_category=h.sub_category,
                sector=h.sector,
                units=h.units,
                avg_cost_price=h.avg_cost_price,
                current_price=h.current_price,
                folio_number=h.folio_number,
            )
            for h in current_holdings
        ]

        new_input = HoldingInput(
            instrument_id=data.instrument_id,
            name=data.name,
            scheme_code=data.scheme_code,
            isin=data.isin,
            symbol=data.symbol,
            asset_class=data.asset_class,
            sub_category=data.sub_category,
            sector=data.sector,
            units=data.units,
            avg_cost_price=data.avg_cost_price,
            current_price=data.current_price,
            folio_number=data.folio_number,
        )
        inputs.append(new_input)

        batch_req = PortfolioBatchUpdateRequest(
            holdings=inputs,
            cash_balance=latest_summary.cash_balance if latest_summary else Decimal("0.00"),
        )
        return await PortfolioService.update_portfolio_holdings(
            db=db, portfolio_id=portfolio_id, data=batch_req, current_user=current_user
        )

    @staticmethod
    async def update_single_holding(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
        holding_id: uuid.UUID,
        data: HoldingUpdateRequest,
        current_user: User,
    ) -> PortfolioEditResponse:
        current_holdings = await PortfolioService.get_holdings(db=db, portfolio_id=portfolio_id)
        latest_summary = await PortfolioService.get_summary(db=db, portfolio_id=portfolio_id)

        found = False
        inputs: List[HoldingInput] = []
        for h in current_holdings:
            if h.id == holding_id:
                found = True
                units = data.units if data.units is not None else h.units
                avg_cost = data.avg_cost_price if data.avg_cost_price is not None else h.avg_cost_price
                current_price = data.current_price if data.current_price is not None else h.current_price
                asset_class = data.asset_class_override if data.asset_class_override is not None else h.asset_class
                sector = data.sector_override if data.sector_override is not None else h.sector
                folio = data.folio_number if data.folio_number is not None else h.folio_number

                inputs.append(
                    HoldingInput(
                        id=h.id,
                        instrument_id=h.instrument_id,
                        name=h.name,
                        scheme_code=h.scheme_code,
                        isin=h.isin,
                        symbol=h.symbol,
                        asset_class=asset_class,
                        sub_category=h.sub_category,
                        sector=sector,
                        units=units,
                        avg_cost_price=avg_cost,
                        current_price=current_price,
                        folio_number=folio,
                    )
                )
            else:
                inputs.append(
                    HoldingInput(
                        id=h.id,
                        instrument_id=h.instrument_id,
                        name=h.name,
                        scheme_code=h.scheme_code,
                        isin=h.isin,
                        symbol=h.symbol,
                        asset_class=h.asset_class,
                        sub_category=h.sub_category,
                        sector=h.sector,
                        units=h.units,
                        avg_cost_price=h.avg_cost_price,
                        current_price=h.current_price,
                        folio_number=h.folio_number,
                    )
                )

        if not found:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Holding {holding_id} not found in current portfolio snapshot."
            )

        batch_req = PortfolioBatchUpdateRequest(
            holdings=inputs,
            cash_balance=latest_summary.cash_balance if latest_summary else Decimal("0.00"),
        )
        return await PortfolioService.update_portfolio_holdings(
            db=db, portfolio_id=portfolio_id, data=batch_req, current_user=current_user
        )

    @staticmethod
    async def delete_holding(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
        holding_id: uuid.UUID,
        current_user: User,
    ) -> PortfolioEditResponse:
        current_holdings = await PortfolioService.get_holdings(db=db, portfolio_id=portfolio_id)
        latest_summary = await PortfolioService.get_summary(db=db, portfolio_id=portfolio_id)

        inputs = [
            HoldingInput(
                id=h.id,
                instrument_id=h.instrument_id,
                name=h.name,
                scheme_code=h.scheme_code,
                isin=h.isin,
                symbol=h.symbol,
                asset_class=h.asset_class,
                sub_category=h.sub_category,
                sector=h.sector,
                units=h.units,
                avg_cost_price=h.avg_cost_price,
                current_price=h.current_price,
                folio_number=h.folio_number,
            )
            for h in current_holdings
            if h.id != holding_id
        ]

        batch_req = PortfolioBatchUpdateRequest(
            holdings=inputs,
            cash_balance=latest_summary.cash_balance if latest_summary else Decimal("0.00"),
        )
        return await PortfolioService.update_portfolio_holdings(
            db=db, portfolio_id=portfolio_id, data=batch_req, current_user=current_user
        )

    @staticmethod
    async def update_cash_balance(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
        cash_balance: Decimal,
        current_user: User,
    ) -> PortfolioEditResponse:
        current_holdings = await PortfolioService.get_holdings(db=db, portfolio_id=portfolio_id)
        inputs = [
            HoldingInput(
                id=h.id,
                instrument_id=h.instrument_id,
                name=h.name,
                scheme_code=h.scheme_code,
                isin=h.isin,
                symbol=h.symbol,
                asset_class=h.asset_class,
                sub_category=h.sub_category,
                sector=h.sector,
                units=h.units,
                avg_cost_price=h.avg_cost_price,
                current_price=h.current_price,
                folio_number=h.folio_number,
            )
            for h in current_holdings
        ]

        batch_req = PortfolioBatchUpdateRequest(
            holdings=inputs,
            cash_balance=cash_balance,
        )
        return await PortfolioService.update_portfolio_holdings(
            db=db, portfolio_id=portfolio_id, data=batch_req, current_user=current_user
        )

    @staticmethod
    async def get_fund_overlap(
        db: AsyncSession,
        portfolio_id: uuid.UUID,
    ):
        from app.models.instrument import FundHolding
        from app.repositories.portfolio_repo import PortfolioRepository
        from app.schemas.portfolio import FundOverlapMatrix, FundOverlapPair
        
        portfolio_repo = PortfolioRepository(db)
        portfolio_ctx, _ = await portfolio_repo.get_analysis_contexts(portfolio_id)
        
        fund_instrument_ids = [
            uuid.UUID(h.instrument_id) 
            for h in portfolio_ctx.holdings 
            if h.asset_class.lower() in ["mutual funds", "mutual fund"]
        ]
        
        if not fund_instrument_ids:
            return FundOverlapMatrix(portfolio_id=str(portfolio_id), pairs=[])
            
        fund_holdings_query = select(FundHolding).where(
            FundHolding.fund_instrument_id.in_(fund_instrument_ids)
        )
        result = await db.execute(fund_holdings_query)
        fund_holdings_orm = result.scalars().all()
        
        fund_map = {}
        for fh in fund_holdings_orm:
            fund_id = str(fh.fund_instrument_id)
            underlying_id = str(fh.underlying_instrument_id) if fh.underlying_instrument_id else fh.underlying_name
            if fund_id not in fund_map:
                fund_map[fund_id] = set()
            fund_map[fund_id].add(underlying_id)
            
        holdings_by_instrument = {h.instrument_id: h.instrument_name for h in portfolio_ctx.holdings}
        
        pairs = []
        fund_ids = list(fund_map.keys())
        n = len(fund_ids)
        
        for i in range(n):
            for j in range(i + 1, n):
                fund_a_id = fund_ids[i]
                fund_b_id = fund_ids[j]
                
                set_a = fund_map[fund_a_id]
                set_b = fund_map[fund_b_id]
                
                intersection = set_a.intersection(set_b)
                if not intersection:
                    continue
                    
                overlap_pct = Decimal(len(intersection)) / Decimal(min(len(set_a), len(set_b))) * Decimal("100")
                
                pairs.append(FundOverlapPair(
                    fund_a_id=fund_a_id,
                    fund_a_name=holdings_by_instrument.get(fund_a_id, "Unknown Fund"),
                    fund_b_id=fund_b_id,
                    fund_b_name=holdings_by_instrument.get(fund_b_id, "Unknown Fund"),
                    overlap_pct=f"{overlap_pct:.1f}",
                    shared_holdings_count=len(intersection)
                ))
                
        return FundOverlapMatrix(portfolio_id=str(portfolio_id), pairs=pairs)