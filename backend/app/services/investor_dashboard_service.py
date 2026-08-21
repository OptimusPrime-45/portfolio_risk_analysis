import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.analysis import AnalysisRun
from app.models.config import ModelAllocation, ModelPortfolio
from app.models.goal import Goal
from app.models.insight import Insight
from app.models.instrument import Instrument
from app.models.investor import Investor
from app.models.portfolio import Holding, Portfolio, PortfolioSnapshot
from app.models.projection import CandidatePricing, GoalProjection
from app.models.user import User
from app.schemas.investor_dashboard import (
    AdvisorContactSummary,
    AssetAllocationComparison,
    CandidateActionSummary,
    HoldingItemSummary,
    InvestorDashboardResponse,
    InvestorGoalSummary,
    InvestorInsightSummary,
    InvestorProfileSummary,
    PortfolioOverviewSummary,
    SectorExposureSummary,
)


def _quantize_2dp(val: Decimal | float | int | None) -> Decimal:
    if val is None:
        return Decimal("0.00")
    if not isinstance(val, Decimal):
        val = Decimal(str(val))
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class InvestorDashboardService:

    @staticmethod
    async def get_dashboard(
        db: AsyncSession,
        investor: Investor,
    ) -> InvestorDashboardResponse:
        """
        Compile complete single-page dashboard payload for the specified investor.
        """

        # ------------------------------------------------------------------
        # 1. Investor profile & advisor info
        # ------------------------------------------------------------------
        advisor_stmt = select(User).where(User.id == investor.advisor_id)
        advisor_res = await db.execute(advisor_stmt)
        advisor = advisor_res.scalar_one_or_none()

        advisor_summary = None
        if advisor:
            advisor_summary = AdvisorContactSummary(
                id=advisor.id,
                full_name=advisor.full_name,
                email=advisor.email,
                phone=advisor.phone,
                firm_name="Portfolio Risk Engine Wealth",
            )

        model_name = None
        model_allocations_map: Dict[str, ModelAllocation] = {}
        if investor.model_portfolio_id:
            model_stmt = (
                select(ModelPortfolio)
                .options(selectinload(ModelPortfolio.allocations))
                .where(ModelPortfolio.id == investor.model_portfolio_id)
            )
            model_res = await db.execute(model_stmt)
            model_pf = model_res.scalar_one_or_none()
            if model_pf:
                model_name = model_pf.name
                for alloc in model_pf.allocations:
                    model_allocations_map[alloc.asset_class.lower()] = alloc

        investor_summary = InvestorProfileSummary(
            id=investor.id,
            client_code=investor.client_code,
            full_name=investor.full_name,
            email=investor.email,
            phone=investor.phone,
            risk_category=investor.risk_category,
            investment_objective=investor.investment_objective,
            segment=investor.segment,
            age_band=investor.age_band,
            kyc_status=investor.kyc_status,
            investment_horizon_years=investor.investment_horizon_years,
            model_portfolio_name=model_name,
        )

        # ------------------------------------------------------------------
        # 2. Portfolio, Latest Snapshot, Holdings, Asset Allocation, Sectors
        # ------------------------------------------------------------------
        pf_stmt = select(Portfolio).where(
            Portfolio.investor_id == investor.id,
            Portfolio.is_primary.is_(True),
        )
        pf_res = await db.execute(pf_stmt)
        portfolio = pf_res.scalar_one_or_none()

        # Fallback if no primary portfolio marked, take first portfolio
        if not portfolio:
            fallback_pf_stmt = select(Portfolio).where(Portfolio.investor_id == investor.id).limit(1)
            pf_res = await db.execute(fallback_pf_stmt)
            portfolio = pf_res.scalar_one_or_none()

        portfolio_summary: Optional[PortfolioOverviewSummary] = None
        asset_allocations: List[AssetAllocationComparison] = []
        sector_exposures: List[SectorExposureSummary] = []
        holdings_list: List[HoldingItemSummary] = []
        latest_run: Optional[AnalysisRun] = None

        if portfolio:
            # Fetch latest snapshot
            snap_stmt = select(PortfolioSnapshot).where(
                PortfolioSnapshot.portfolio_id == portfolio.id,
                PortfolioSnapshot.is_latest.is_(True),
            )
            snap_res = await db.execute(snap_stmt)
            snapshot = snap_res.scalar_one_or_none()

            # If no snapshot marked latest, get most recent
            if not snapshot:
                snap_stmt2 = (
                    select(PortfolioSnapshot)
                    .where(PortfolioSnapshot.portfolio_id == portfolio.id)
                    .order_by(desc(PortfolioSnapshot.as_of_date), desc(PortfolioSnapshot.created_at))
                    .limit(1)
                )
                snap_res2 = await db.execute(snap_stmt2)
                snapshot = snap_res2.scalar_one_or_none()

            if snapshot:
                # Latest analysis run for health score
                run_stmt = (
                    select(AnalysisRun)
                    .where(AnalysisRun.snapshot_id == snapshot.id)
                    .order_by(desc(AnalysisRun.created_at))
                    .limit(1)
                )
                run_res = await db.execute(run_stmt)
                latest_run = run_res.scalar_one_or_none()

                # Calculate portfolio return %
                abs_ret = Decimal("0.00")
                if snapshot.total_invested_value and snapshot.total_invested_value > Decimal("0"):
                    abs_ret = _quantize_2dp(
                        (snapshot.total_unrealised_gain / snapshot.total_invested_value) * Decimal("100")
                    )

                portfolio_summary = PortfolioOverviewSummary(
                    portfolio_id=portfolio.id,
                    name=portfolio.name,
                    total_current_value=_quantize_2dp(snapshot.total_current_value),
                    total_invested_value=_quantize_2dp(snapshot.total_invested_value),
                    total_unrealised_gain=_quantize_2dp(snapshot.total_unrealised_gain),
                    absolute_return_pct=abs_ret,
                    cash_balance=_quantize_2dp(snapshot.cash_balance),
                    holdings_count=snapshot.holdings_count,
                    as_of_date=snapshot.as_of_date,
                    health_score=_quantize_2dp(latest_run.health_score) if latest_run and latest_run.health_score is not None else None,
                    last_analysed_at=latest_run.completed_at or latest_run.created_at if latest_run else None,
                )

                # Fetch all holdings + instrument details
                holdings_stmt = (
                    select(Holding, Instrument)
                    .join(Instrument, Holding.instrument_id == Instrument.id)
                    .where(Holding.snapshot_id == snapshot.id)
                    .order_by(desc(Holding.current_value))
                )
                holdings_res = await db.execute(holdings_stmt)
                holding_rows = holdings_res.all()

                asset_class_totals: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
                sector_totals: Dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))

                total_pf_val = snapshot.total_current_value or Decimal("0.00")

                for holding, inst in holding_rows:
                    h_curr = holding.current_value or Decimal("0.00")
                    h_inv = holding.invested_value or Decimal("0.00")
                    h_gain = holding.unrealised_gain or (h_curr - h_inv)
                    h_ret = holding.absolute_return_pct
                    if h_ret is None and h_inv > 0:
                        h_ret = ((h_curr - h_inv) / h_inv) * Decimal("100")

                    h_weight = holding.weight_pct
                    if h_weight is None and total_pf_val > 0:
                        h_weight = (h_curr / total_pf_val) * Decimal("100")

                    resolved_asset_class = holding.asset_class_override or inst.asset_class or "equity"
                    resolved_sector = holding.sector_override or inst.sector

                    ac = resolved_asset_class.lower()
                    asset_class_totals[ac] += h_curr

                    if resolved_sector:
                        sec = resolved_sector.strip()
                        if sec:
                            sector_totals[sec] += h_curr

                    holdings_list.append(
                        HoldingItemSummary(
                            id=holding.id,
                            instrument_name=inst.name,
                            instrument_code=inst.scheme_code or inst.symbol or inst.isin,
                            asset_class=resolved_asset_class,
                            category=inst.sub_category,
                            sector=resolved_sector,
                            units=_quantize_2dp(holding.units),
                            avg_cost_price=_quantize_2dp(holding.avg_cost_price),
                            current_price=_quantize_2dp(holding.current_price),
                            price_date=holding.price_date or snapshot.as_of_date,
                            invested_value=_quantize_2dp(h_inv),
                            current_value=_quantize_2dp(h_curr),
                            unrealised_gain=_quantize_2dp(h_gain),
                            return_pct=_quantize_2dp(h_ret),
                            weight_pct=_quantize_2dp(h_weight),
                        )
                    )

                # Ensure cash from snapshot is factored into asset class if not already in holdings
                if snapshot.cash_balance and snapshot.cash_balance > Decimal("0"):
                    if "cash" not in asset_class_totals:
                        asset_class_totals["cash"] = snapshot.cash_balance

                # Build Asset Allocation comparison
                # Combine classes observed and model target classes
                all_classes = set(asset_class_totals.keys()).union(model_allocations_map.keys())
                for ac in sorted(all_classes):
                    val = asset_class_totals.get(ac, Decimal("0.00"))
                    weight = Decimal("0.00")
                    if total_pf_val > Decimal("0"):
                        weight = (val / total_pf_val) * Decimal("100")

                    model_alloc = model_allocations_map.get(ac)
                    target_pct = model_alloc.target_pct if model_alloc else None
                    min_pct = model_alloc.min_pct if model_alloc else None
                    max_pct = model_alloc.max_pct if model_alloc else None

                    status_str = "in_band"
                    if max_pct is not None and weight > max_pct:
                        status_str = "overweight"
                    elif min_pct is not None and weight < min_pct:
                        status_str = "underweight"

                    asset_allocations.append(
                        AssetAllocationComparison(
                            asset_class=ac.capitalize(),
                            current_value=_quantize_2dp(val),
                            weight_pct=_quantize_2dp(weight),
                            target_weight_pct=_quantize_2dp(target_pct) if target_pct is not None else None,
                            min_weight_pct=_quantize_2dp(min_pct) if min_pct is not None else None,
                            max_weight_pct=_quantize_2dp(max_pct) if max_pct is not None else None,
                            status=status_str,
                        )
                    )

                # Build Sector exposure
                for sec_name, sec_val in sorted(sector_totals.items(), key=lambda x: x[1], reverse=True):
                    sec_weight = Decimal("0.00")
                    if total_pf_val > Decimal("0"):
                        sec_weight = (sec_val / total_pf_val) * Decimal("100")
                    sector_exposures.append(
                        SectorExposureSummary(
                            sector=sec_name,
                            current_value=_quantize_2dp(sec_val),
                            weight_pct=_quantize_2dp(sec_weight),
                        )
                    )

        # ------------------------------------------------------------------
        # 3. Goals & Monte Carlo Projections
        # ------------------------------------------------------------------
        goals_stmt = (
            select(Goal)
            .where(Goal.investor_id == investor.id, Goal.is_active.is_(True))
            .order_by(Goal.priority.asc(), Goal.created_at.asc())
        )
        goals_res = await db.execute(goals_stmt)
        goals = goals_res.scalars().all()

        goal_summaries: List[InvestorGoalSummary] = []
        for g in goals:
            # Find latest projection for this goal
            proj_stmt = (
                select(GoalProjection)
                .where(GoalProjection.goal_id == g.id)
                .order_by(desc(GoalProjection.created_at))
                .limit(1)
            )
            proj_res = await db.execute(proj_stmt)
            proj = proj_res.scalar_one_or_none()

            horizon = 0
            if g.target_date:
                days = (g.target_date - date.today()).days
                horizon = max(0, round(days / 365.25))

            prob = None
            status_goal = "unknown"
            med_w = None
            p5_w = None
            p95_w = None
            term_w = None

            if proj:
                prob = _quantize_2dp(proj.probability * Decimal("100"))
                med_w = _quantize_2dp(proj.median_wealth)
                p5_w = _quantize_2dp(proj.p5_wealth)
                p95_w = _quantize_2dp(proj.p95_wealth)
                term_w = _quantize_2dp(proj.expected_terminal_wealth) if proj.expected_terminal_wealth is not None else None

                if proj.probability >= Decimal("0.70"):
                    status_goal = "on_track"
                elif proj.probability >= Decimal("0.45"):
                    status_goal = "moderate_risk"
                else:
                    status_goal = "high_risk"

            goal_summaries.append(
                InvestorGoalSummary(
                    id=g.id,
                    name=g.name,
                    goal_type=g.goal_type,
                    target_amount=_quantize_2dp(g.target_amount),
                    target_date=g.target_date,
                    annual_contribution=_quantize_2dp(g.annual_contribution),
                    horizon_years=horizon,
                    priority=g.priority,
                    probability=prob,
                    median_wealth=med_w,
                    p5_wealth=p5_w,
                    p95_wealth=p95_w,
                    expected_terminal_wealth=term_w,
                    on_track_status=status_goal,
                )
            )

        # ------------------------------------------------------------------
        # 4. Insights & Actionable Candidates
        # ------------------------------------------------------------------
        # Query open insights
        insights_stmt = (
            select(Insight)
            .options(selectinload(Insight.rule_definition))
            .where(Insight.investor_id == investor.id, Insight.status == "open")
            .order_by(desc(Insight.priority_score), desc(Insight.created_at))
        )
        insights_res = await db.execute(insights_stmt)
        insights = insights_res.scalars().all()

        # Also get candidate pricings from latest run for delta probability
        candidate_actions_map: Dict[uuid.UUID, List[CandidateActionSummary]] = defaultdict(list)
        if latest_run:
            cp_stmt = (
                select(CandidatePricing)
                .where(CandidatePricing.analysis_run_id == latest_run.id, CandidatePricing.is_eligible.is_(True))
                .order_by(desc(CandidatePricing.delta_probability))
            )
            cp_res = await db.execute(cp_stmt)
            for cp in cp_res.scalars().all():
                if cp.insight_id:
                    delta_pct = _quantize_2dp(cp.delta_probability * Decimal("100"))
                    after_pct = _quantize_2dp(cp.probability_after * Decimal("100"))
                    candidate_actions_map[cp.insight_id].append(
                        CandidateActionSummary(
                            rule_code=cp.rule_code,
                            description=cp.rationale or f"Deploy {_quantize_2dp(cp.amount)} to optimize allocation",
                            amount=_quantize_2dp(cp.amount),
                            delta_probability=delta_pct,
                            probability_after=after_pct,
                        )
                    )

        insight_summaries: List[InvestorInsightSummary] = []
        for ins in insights:
            rule_code = ins.rule_definition.code if ins.rule_definition else "RULE_ALERT"
            rule_cat = ins.insight_type or (ins.rule_definition.insight_type if ins.rule_definition else "risk")
            actions = candidate_actions_map.get(ins.id, [])

            insight_summaries.append(
                InvestorInsightSummary(
                    id=ins.id,
                    rule_code=rule_code,
                    category=rule_cat,
                    severity=ins.severity,
                    title=ins.title,
                    description=ins.explanation_text,
                    recommendation=ins.suggested_action,
                    amount_at_stake=_quantize_2dp(ins.affected_amount),
                    status=ins.status,
                    candidate_actions=actions,
                )
            )

        return InvestorDashboardResponse(
            investor=investor_summary,
            advisor=advisor_summary,
            portfolio=portfolio_summary,
            asset_allocation=asset_allocations,
            sector_exposure=sector_exposures,
            holdings=holdings_list,
            goals=goal_summaries,
            insights=insight_summaries,
            generated_at=datetime.utcnow(),
        )
