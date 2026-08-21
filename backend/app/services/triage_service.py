"""
The triage queue - the advisor's Monday morning.

Computed at READ TIME over persisted projections rather than stored as its own
ranked table. Two reasons: there is no staleness problem to manage (the ranking
always reflects the latest run for each client), and the weights can be retuned
without a migration or a backfill.

Deliberately a SEPARATE endpoint from /action-queue. The old severity ordering
stays live and untouched - spike S1 compares the two orderings, and the demo
shows them side by side. Replacing it in place would have destroyed the
comparison the product's whole argument rests on.
"""

import uuid
from decimal import Decimal
from typing import Dict, List, Optional, Sequence

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.triage import DEFAULT_VALUE_CAP, TriageInput, rank_clients
from app.models.analysis import AnalysisRun
from app.models.config import ScoringSetting
from app.models.goal import Goal
from app.models.insight import Insight
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.models.projection import CandidatePricing, GoalProjection
from app.models.user import User
from app.schemas.triage import (
    TriageActionResponse,
    TriageQueueItem,
    TriageQueueResponse,
)


class TriageService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_triage_queue(
        self,
        current_user: User,
        limit: int = 100,
    ) -> TriageQueueResponse:
        """
        Rank the advisor's book by recoverable goal risk.

        Advisors see only their own clients; admins see the whole firm. Scoping
        is enforced here, in the query - the API is the source of truth, not the
        UI (Readme S4).
        """
        investors = await self._load_investors(current_user)
        if not investors:
            return TriageQueueResponse()

        investor_ids = [i.id for i in investors]

        latest_runs = await self._latest_run_per_investor(investor_ids)
        projections = await self._projections_for_runs(
            [r.id for r in latest_runs.values()]
        )
        best_actions = await self._best_action_per_projection(
            [p.id for p in projections.values()]
        )
        open_counts = await self._open_insight_counts(
            investor_ids, [r.id for r in latest_runs.values()]
        )
        portfolio_values = await self._latest_portfolio_values(investor_ids)
        value_cap = await self._value_cap()
        top_insights = await self._top_insight_per_investor(
            investor_ids, [r.id for r in latest_runs.values()]
        )

        # ---- rank (pure) -------------------------------------------------
        inputs: List[TriageInput] = []
        for investor in investors:
            run = latest_runs.get(investor.id)
            projection = projections.get(run.id) if run else None
            best = best_actions.get(projection.id) if projection else None

            inputs.append(
                TriageInput(
                    investor_id=str(investor.id),
                    client_code=investor.client_code,
                    full_name=investor.full_name,
                    risk_category=investor.risk_category,
                    portfolio_value=portfolio_values.get(investor.id, Decimal("0")),
                    probability=projection.probability if projection else None,
                    best_delta_probability=best.delta_probability if best else None,
                    has_eligible_move=best is not None,
                    unranked_reason=self._unranked_reason(run, projection),
                )
            )

        ordered = rank_clients(inputs, value_cap=value_cap)

        # ---- assemble the response ---------------------------------------
        investors_by_id = {str(i.id): i for i in investors}
        goals = await self._primary_goals(investor_ids)

        ranked: List[TriageQueueItem] = []
        unranked: List[TriageQueueItem] = []

        for score in ordered:
            investor = investors_by_id[score.investor_id]
            run = latest_runs.get(investor.id)
            projection = projections.get(run.id) if run else None
            best = best_actions.get(projection.id) if projection else None
            goal = goals.get(investor.id)

            item = TriageQueueItem(
                investor_id=investor.id,
                client_code=investor.client_code,
                full_name=investor.full_name,
                risk_category=investor.risk_category,
                portfolio_value=portfolio_values.get(investor.id, Decimal("0")),
                triage_score=score.triage_score,
                probability=projection.probability if projection else None,
                goal_risk=score.goal_risk,
                recoverable=score.recoverable,
                value_at_stake=score.value_at_stake,
                goal_type=goal.goal_type if goal else None,
                target_amount=projection.target_amount if projection else (
                    goal.target_amount if goal else None
                ),
                horizon_years=projection.horizon_years if projection else None,
                assumption_set_id=projection.assumption_set_id if projection else None,
                assumption_set_version=projection.assumption_set_version if projection else None,
                analysis_run_id=run.id if run else None,
                analysed_at=run.completed_at if run else None,
                best_action=(
                    TriageActionResponse(
                        rule_code=best.rule_code,
                        dimension=best.dimension,
                        dimension_value=best.dimension_value,
                        amount=best.amount,
                        delta_probability=best.delta_probability,
                        probability_after=best.probability_after,
                        rationale=best.rationale,
                    )
                    if best
                    else None
                ),
                open_insight_count=open_counts.get(investor.id, 0),
                is_ranked=score.is_ranked,
                unranked_reason=score.unranked_reason,
                ranking_reason=self._build_ranking_reason(
                    top_insights.get(investor.id),
                    projection,
                    score.goal_risk,
                ),
            )

            (ranked if score.is_ranked else unranked).append(item)

        ranked = ranked[:limit]

        return TriageQueueResponse(
            ranked=ranked,
            unranked=unranked,
            total=len(ranked) + len(unranked),
            ranked_count=len(ranked),
            unranked_count=len(unranked),
        )

    # -----------------------------------------------------------------------
    # Data access
    # -----------------------------------------------------------------------

    async def _load_investors(self, current_user: User) -> List[Investor]:
        stmt = select(Investor).where(Investor.is_active.is_(True))
        if current_user.role != "admin":
            stmt = stmt.where(Investor.advisor_id == current_user.id)
        result = await self.session.execute(stmt.order_by(Investor.client_code))
        return list(result.scalars().all())

    async def _latest_run_per_investor(
        self, investor_ids: Sequence[uuid.UUID]
    ) -> Dict[uuid.UUID, AnalysisRun]:
        """
        The most recent successful run for each investor.

        Resolved in Python rather than with a window function: a demo book is
        tens of clients, and the obvious version is easier to verify than a
        DISTINCT ON. At firm scale this wants rewriting as a lateral join.
        """
        stmt = (
            select(AnalysisRun, Portfolio.investor_id)
            .join(Portfolio, Portfolio.id == AnalysisRun.portfolio_id)
            .where(
                Portfolio.investor_id.in_(investor_ids),
                AnalysisRun.status == "success",
            )
            .order_by(AnalysisRun.started_at.desc())
        )
        result = await self.session.execute(stmt)

        latest: Dict[uuid.UUID, AnalysisRun] = {}
        for run, investor_id in result.all():
            if investor_id not in latest:
                latest[investor_id] = run
        return latest

    async def _projections_for_runs(
        self, run_ids: Sequence[uuid.UUID]
    ) -> Dict[uuid.UUID, GoalProjection]:
        if not run_ids:
            return {}
        result = await self.session.execute(
            select(GoalProjection).where(GoalProjection.analysis_run_id.in_(run_ids))
        )
        return {p.analysis_run_id: p for p in result.scalars().all()}

    async def _best_action_per_projection(
        self, projection_ids: Sequence[uuid.UUID]
    ) -> Dict[uuid.UUID, CandidatePricing]:
        """
        The highest-delta ELIGIBLE move per projection.

        Ineligible moves are excluded here rather than filtered in the UI: a move
        that raises volatility must never be surfaced as the recommended action,
        whatever its delta looks like.
        """
        if not projection_ids:
            return {}

        result = await self.session.execute(
            select(CandidatePricing)
            .where(
                CandidatePricing.goal_projection_id.in_(projection_ids),
                CandidatePricing.is_eligible.is_(True),
                CandidatePricing.delta_probability > 0,
            )
            .order_by(CandidatePricing.delta_probability.desc())
        )

        best: Dict[uuid.UUID, CandidatePricing] = {}
        for pricing in result.scalars().all():
            if pricing.goal_projection_id not in best:
                best[pricing.goal_projection_id] = pricing
        return best

    async def _open_insight_counts(
        self,
        investor_ids: Sequence[uuid.UUID],
        run_ids: Sequence[uuid.UUID],
    ) -> Dict[uuid.UUID, int]:
        """
        Open insights on the LATEST run only.

        Insights belong to the run that produced them, so counting every open
        insight for an investor sums across every re-run - the number doubles
        each time the book is re-analysed. That only shows up after running the
        batch twice, which is exactly what the demo does.
        """
        if not run_ids:
            return {}

        result = await self.session.execute(
            select(Insight.investor_id, func.count(Insight.id))
            .where(
                Insight.investor_id.in_(investor_ids),
                Insight.analysis_run_id.in_(run_ids),
                Insight.status == "open",
            )
            .group_by(Insight.investor_id)
        )
        return {investor_id: count for investor_id, count in result.all()}

    async def _latest_portfolio_values(
        self, investor_ids: Sequence[uuid.UUID]
    ) -> Dict[uuid.UUID, Decimal]:
        result = await self.session.execute(
            select(Portfolio.investor_id, PortfolioSnapshot.total_current_value)
            .join(PortfolioSnapshot, PortfolioSnapshot.portfolio_id == Portfolio.id)
            .where(
                Portfolio.investor_id.in_(investor_ids),
                PortfolioSnapshot.is_latest.is_(True),
            )
        )
        values: Dict[uuid.UUID, Decimal] = {}
        for investor_id, total in result.all():
            values[investor_id] = values.get(investor_id, Decimal("0")) + (total or Decimal("0"))
        return values

    async def _primary_goals(
        self, investor_ids: Sequence[uuid.UUID]
    ) -> Dict[uuid.UUID, Goal]:
        result = await self.session.execute(
            select(Goal)
            .where(Goal.investor_id.in_(investor_ids), Goal.is_active.is_(True))
            .order_by(Goal.priority.asc())
        )
        goals: Dict[uuid.UUID, Goal] = {}
        for goal in result.scalars().all():
            if goal.investor_id not in goals:
                goals[goal.investor_id] = goal
        return goals

    async def _value_cap(self) -> Decimal:
        """
        Reuse the admin-governed normalisation cap from scoring_settings.

        It means the same thing here as it does for insight scoring - the rupee
        figure above which "large" stops being a differentiator - so it is
        genuinely shared config rather than a borrowed number.
        """
        result = await self.session.execute(
            select(ScoringSetting).where(
                ScoringSetting.scope_type == "global",
                ScoringSetting.is_active.is_(True),
            )
        )
        setting = result.scalars().first()
        if setting and setting.amount_normalisation_cap:
            return Decimal(str(setting.amount_normalisation_cap))
        return DEFAULT_VALUE_CAP

    @staticmethod
    def _unranked_reason(
        run: Optional[AnalysisRun],
        projection: Optional[GoalProjection],
    ) -> Optional[str]:
        if projection is not None:
            return None
        if run is None:
            return "No analysis has been run for this client yet."
        return run.projection_note or (
            f"No goal projection on the latest run (status: {run.projection_status})."
        )

    async def _top_insight_per_investor(
        self,
        investor_ids: Sequence[uuid.UUID],
        run_ids: Sequence[uuid.UUID],
    ) -> Dict[uuid.UUID, Insight]:
        """
        The single highest-priority open insight per investor, scoped to their latest run.

        Used to compose the ranking_reason: the insight with the highest combined
        severity + priority_score is the one that most explains the client's position.
        Fetched in bulk - one query for the whole book, no N+1.
        """
        if not run_ids:
            return {}

        severity_rank = case(
            (Insight.severity == "critical", 1),
            (Insight.severity == "high", 2),
            (Insight.severity == "medium", 3),
            (Insight.severity == "low", 4),
            else_=5,
        )

        result = await self.session.execute(
            select(Insight)
            .where(
                Insight.investor_id.in_(investor_ids),
                Insight.analysis_run_id.in_(run_ids),
                Insight.status.in_(["open", "acknowledged"]),
            )
            .order_by(
                Insight.investor_id,
                severity_rank.asc(),
                Insight.priority_score.desc(),
                Insight.affected_amount.desc(),
            )
        )

        top: Dict[uuid.UUID, Insight] = {}
        for insight in result.scalars().all():
            if insight.investor_id not in top:
                top[insight.investor_id] = insight
        return top

    @staticmethod
    def _build_ranking_reason(
        insight: Optional[Insight],
        projection: Optional[GoalProjection],
        goal_risk: Optional[Decimal],
    ) -> Optional[str]:
        """
        Compose a structured plain-language reason following the PS-03 pattern:
            CURRENT STATE -> WHY HERE -> WHAT IS DRIVING THE RISK -> WHAT CAN BE RECOVERED

        Uses: observed_value + threshold_value + breach_magnitude + affected_amount + severity.
        Never uses directive language ("Sell", "Buy", "Invest") — describes the observation only.
        """
        parts: list[str] = []

        # --- Goal probability context (always present for ranked clients) ---
        if projection is not None and goal_risk is not None:
            prob_pct = int((1 - goal_risk) * 100)
            risk_pct = int(goal_risk * 100)
            if risk_pct >= 60:
                parts.append(
                    f"Goal success probability is {prob_pct}% — significantly below target."
                )
            elif risk_pct >= 30:
                parts.append(
                    f"Goal success probability is {prob_pct}% — moderately below target."
                )
            else:
                parts.append(
                    f"Goal success probability is {prob_pct}%."
                )

        # --- Highest-priority breach that is driving the position ---
        if insight is None:
            if projection is not None:
                parts.append(
                    "No active threshold breaches — goal risk is driven by "
                    "return assumptions relative to the target, not a portfolio mismatch."
                )
            return " ".join(parts) if parts else None

        # Format observed value
        unit = insight.observed_unit or ""
        obs = float(insight.observed_value)
        thr = float(insight.threshold_value)
        breach = float(insight.breach_magnitude)
        affected = float(insight.affected_amount)

        if unit in ("percent", "pct", "%"):
            obs_str = f"{obs:.1f}%"
            thr_str = f"{thr:.1f}%"
            breach_str = f"{breach:.1f} pp"
        elif unit in ("ratio",):
            obs_str = f"{obs:.2f}x"
            thr_str = f"{thr:.2f}x"
            breach_str = f"{breach:.2f}x outside band"
        else:
            obs_str = f"{obs:.2f}"
            thr_str = f"{thr:.2f}"
            breach_str = f"{breach:.2f} outside band"

        # Format affected amount in readable Cr/L notation
        affected_str = _format_rupees_compact(affected)

        severity_label = insight.severity.capitalize()
        dimension_label = insight.dimension.replace("_", " ").title()
        dim_value = insight.dimension_value

        operator_map = {
            "gt": "above", ">": "above",
            "lt": "below", "<": "below",
            "gte": "at or above", ">=": "at or above",
            "lte": "at or below", "<=": "at or below",
        }
        direction = operator_map.get(insight.threshold_operator.lower(), "outside the configured band for")

        parts.append(
            f"{severity_label} breach: {dimension_label} in {dim_value} is {obs_str} — "
            f"{breach_str} {direction} the configured threshold of {thr_str}, "
            f"with ₹{affected_str} affected."
        )

        return " ".join(parts)


def _format_rupees_compact(amount: float) -> str:
    """Returns a compact Indian-notation string: Cr for crore, L for lakh."""
    if amount >= 1_00_00_000:  # 1 crore
        return f"{amount / 1_00_00_000:.1f} Cr"
    if amount >= 1_00_000:  # 1 lakh
        return f"{amount / 1_00_000:.1f} L"
    return f"{amount:,.0f}"
