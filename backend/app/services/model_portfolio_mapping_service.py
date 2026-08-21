"""
Model portfolio mapping service.

Answers two questions:

1. RECOMMEND — Which model portfolio should this investor be on, and why?
   Deterministic: risk_category first, then investment_objective keyword
   affinity, then version as a tiebreaker.  Pure logic — never random,
   never ML, never opaque.

2. FIT — How does the investor's current portfolio compare to the model bands?
   Uses existing PortfolioMetric rows written by the analysis engine.
   No duplicate allocation calculation.

Architecture:

    Router → ModelPortfolioMappingService → DB (read)
                                          → AuditService (write, assignment only)
                                          → InvestorService.update_investor (assignment)

The service is intentionally I/O-bound but DB-confined: no network calls,
no engine imports, no rule re-evaluation.  Recommendation and assignment are
kept as separate operations.
"""

import uuid
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, status
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.analysis import AnalysisRun, PortfolioMetric
from app.models.config import ModelAllocation, ModelPortfolio
from app.models.investor import Investor
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.schemas.model_portfolio_mapping import (
    AllocationFitLineItem,
    AllocationFitResponse,
    FitSummary,
    MappingReasoningInputs,
    MappingRecommendationResponse,
    ModelPortfolioSummary,
)

# ---------------------------------------------------------------------------
# Objective → keyword affinity map
#
# Maps each InvestmentObjective enum value to a list of lowercase keywords
# that appear in well-named model portfolios.  If multiple portfolios match
# on risk_category, we prefer the one whose name/description contains more
# of these keywords.
#
# This is intentionally transparent: an admin can read this table and
# immediately understand why "growth" maps to "growth" model portfolios.
# ---------------------------------------------------------------------------
_OBJECTIVE_KEYWORDS: Dict[str, List[str]] = {
    "growth":              ["growth"],
    "aggressive_growth":   ["aggressive", "growth"],
    "balanced_growth":     ["balanced", "growth"],
    "income":              ["income", "conservative"],
    "preservation":        ["conservative", "preservation", "income"],
    "tax_saving":          ["tax", "elss"],
    "wealth_creation":     ["growth", "wealth"],
    "retirement":          ["balanced", "moderate"],
    "capital_appreciation":["growth", "aggressive"],
}

# Fallback when investor has no objective set.
_NO_OBJECTIVE_KEYWORDS: List[str] = []

# ---------------------------------------------------------------------------
# Band comparison
# ---------------------------------------------------------------------------
_WITHIN = "within_band"
_ABOVE  = "above_band"
_BELOW  = "below_band"


def _compare_band(
    current_pct: Decimal,
    min_pct: Decimal,
    max_pct: Decimal,
) -> str:
    if current_pct > max_pct:
        return _ABOVE
    if current_pct < min_pct:
        return _BELOW
    return _WITHIN


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class ModelPortfolioMappingService:
    def __init__(self, session: AsyncSession):
        self.session = session

    # -----------------------------------------------------------------------
    # Public interface
    # -----------------------------------------------------------------------

    async def recommend(
        self,
        investor: Investor,
    ) -> MappingRecommendationResponse:
        """
        Return a deterministic recommendation for which model portfolio
        this investor should be on, along with a structured explanation.

        Does NOT write anything to the database.
        """
        active_models = await self._load_active_model_portfolios()

        reasoning = MappingReasoningInputs(
            risk_category=investor.risk_category,
            investment_objective=investor.investment_objective,
            investment_horizon_years=investor.investment_horizon_years,
            segment=investor.segment,
        )

        if not active_models:
            return MappingRecommendationResponse(
                investor_id=investor.id,
                recommended_model=None,
                reasoning_inputs=reasoning,
                reason_text=(
                    "No active model portfolios are configured in the system. "
                    "An admin must create at least one model portfolio before a "
                    "recommendation can be made."
                ),
                cannot_determine=True,
                current_model_portfolio_id=investor.model_portfolio_id,
                differs_from_current=None,
            )

        best = _select_best_model(investor, active_models)

        if best is None:
            return MappingRecommendationResponse(
                investor_id=investor.id,
                recommended_model=None,
                reasoning_inputs=reasoning,
                reason_text=(
                    f"No active model portfolio matches risk category "
                    f"'{investor.risk_category}'. "
                    "Consider creating a model portfolio for this risk category, "
                    "or manually select an appropriate one."
                ),
                cannot_determine=True,
                current_model_portfolio_id=investor.model_portfolio_id,
                differs_from_current=None,
            )

        reason = _build_recommendation_reason(investor, best)
        differs = (
            investor.model_portfolio_id != best.id
            if investor.model_portfolio_id is not None
            else True
        )

        return MappingRecommendationResponse(
            investor_id=investor.id,
            recommended_model=ModelPortfolioSummary(
                id=best.id,
                name=best.name,
                risk_category=best.risk_category,
                description=best.description,
                version=best.version,
                is_active=best.is_active,
            ),
            reasoning_inputs=reasoning,
            reason_text=reason,
            cannot_determine=False,
            current_model_portfolio_id=investor.model_portfolio_id,
            differs_from_current=differs,
        )

    async def compute_fit(
        self,
        investor: Investor,
    ) -> AllocationFitResponse:
        """
        Compare the investor's current portfolio to the model allocation bands.

        Uses the assigned model portfolio (investor.model_portfolio_id) or,
        if none is assigned, falls back to the recommendation.

        Metrics come from the latest successful PortfolioMetric rows —
        the same data the existing analysis engine wrote.  No second
        allocation algorithm.
        """
        model_portfolio = await self._resolve_model_for_fit(investor)
        allocations_orm = model_portfolio.allocations  # selectin loaded

        # Fetch the latest asset-class metrics for the primary portfolio
        metrics, snapshot_id = await self._latest_asset_class_metrics(investor.id)

        # Build per-row comparison
        line_items = _build_line_items(allocations_orm, metrics)

        # Aggregate
        mismatch_count = sum(1 for li in line_items if li.status != _WITHIN)
        within_count   = sum(1 for li in line_items if li.status == _WITHIN)
        total          = len(line_items)

        overall_status = "within_band" if mismatch_count == 0 else "needs_review"

        summary_text = _build_summary_text(line_items, mismatch_count, total)

        return AllocationFitResponse(
            investor_id=investor.id,
            model_portfolio=ModelPortfolioSummary(
                id=model_portfolio.id,
                name=model_portfolio.name,
                risk_category=model_portfolio.risk_category,
                description=model_portfolio.description,
                version=model_portfolio.version,
                is_active=model_portfolio.is_active,
            ),
            portfolio_snapshot_id=snapshot_id,
            fit_summary=FitSummary(
                status=overall_status,
                mismatch_count=mismatch_count,
                within_count=within_count,
                total_allocations=total,
            ),
            allocations=line_items,
            summary_text=summary_text,
        )

    # -----------------------------------------------------------------------
    # Database helpers
    # -----------------------------------------------------------------------

    async def _load_active_model_portfolios(self) -> List[ModelPortfolio]:
        from sqlalchemy.orm import selectinload

        result = await self.session.execute(
            select(ModelPortfolio)
            .options(selectinload(ModelPortfolio.allocations))
            .where(ModelPortfolio.is_active.is_(True))
            .order_by(ModelPortfolio.risk_category, desc(ModelPortfolio.version))
        )
        return list(result.scalars().all())

    async def _resolve_model_for_fit(self, investor: Investor) -> ModelPortfolio:
        """
        Load the model portfolio to use for the fit calculation.

        Priority:
          1. investor.model_portfolio_id (explicitly assigned)
          2. Recommendation result
          3. 404 when neither can be determined
        """
        from sqlalchemy.orm import selectinload

        if investor.model_portfolio_id:
            result = await self.session.execute(
                select(ModelPortfolio)
                .options(selectinload(ModelPortfolio.allocations))
                .where(
                    ModelPortfolio.id == investor.model_portfolio_id,
                    ModelPortfolio.is_active.is_(True),
                )
            )
            mp = result.scalar_one_or_none()
            if mp:
                return mp

        # Fallback: compute recommendation on the fly
        active_models = await self._load_active_model_portfolios()
        best = _select_best_model(investor, active_models)
        if best is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    "No model portfolio is assigned to this investor, and no "
                    f"active model portfolio matches risk category "
                    f"'{investor.risk_category}'. Assign a model portfolio first."
                ),
            )
        return best

    async def _latest_asset_class_metrics(
        self,
        investor_id: uuid.UUID,
    ) -> Tuple[Dict[str, Decimal], Optional[uuid.UUID]]:
        """
        Load the asset-class weight percentages from the latest PortfolioMetric
        rows for this investor's primary portfolio.

        Returns (asset_class → weight_pct, snapshot_id).
        Both are empty / None for investors with no portfolio or no analysis run.

        We intentionally use PortfolioMetric.weight_pct — already normalized
        by the analysis engine.  No arithmetic here beyond a dict lookup.
        """
        # 1. Find primary portfolio
        port_result = await self.session.execute(
            select(Portfolio).where(
                Portfolio.investor_id == investor_id,
                Portfolio.is_primary.is_(True),
            )
        )
        portfolio = port_result.scalar_one_or_none()
        if portfolio is None:
            return {}, None

        # 2. Latest snapshot
        snap_result = await self.session.execute(
            select(PortfolioSnapshot).where(
                PortfolioSnapshot.portfolio_id == portfolio.id,
                PortfolioSnapshot.is_latest.is_(True),
            )
        )
        snapshot = snap_result.scalar_one_or_none()
        if snapshot is None:
            return {}, None

        # 3. Asset-class metrics on that snapshot
        metrics_result = await self.session.execute(
            select(PortfolioMetric).where(
                PortfolioMetric.snapshot_id == snapshot.id,
                PortfolioMetric.dimension_type == "asset_class",
            )
        )
        rows = metrics_result.scalars().all()

        weight_map: Dict[str, Decimal] = {}
        for row in rows:
            # Normalise key: "Equity" → "equity"
            key = row.dimension_value.strip().lower()
            weight_map[key] = _quantize(row.weight_pct)

        return weight_map, snapshot.id


# ---------------------------------------------------------------------------
# Pure logic helpers (no DB, no ORM)
# ---------------------------------------------------------------------------

def _select_best_model(
    investor: Investor,
    models: List[ModelPortfolio],
) -> Optional[ModelPortfolio]:
    """
    Choose the best model portfolio for an investor.

    Algorithm (deterministic, tiered):
      1. Filter to models whose risk_category matches the investor's.
         Case-insensitive.
      2. Score each remaining model on objective keyword affinity.
         More matches → higher score.
      3. Tiebreak on version (higher = newer = preferred).
      4. Return the winner, or None if step 1 produced no candidates.
    """
    investor_rc = (investor.risk_category or "").strip().lower()
    candidates = [m for m in models if m.risk_category.strip().lower() == investor_rc]

    if not candidates:
        return None

    if len(candidates) == 1:
        return candidates[0]

    # Score by objective keywords
    objective = (investor.investment_objective or "").strip().lower()
    keywords = _OBJECTIVE_KEYWORDS.get(objective, _NO_OBJECTIVE_KEYWORDS)

    def score(mp: ModelPortfolio) -> Tuple[int, int]:
        text = f"{mp.name} {mp.description or ''}".lower()
        keyword_score = sum(1 for kw in keywords if kw in text)
        return (keyword_score, mp.version)

    return max(candidates, key=score)


def _build_recommendation_reason(
    investor: Investor,
    model: ModelPortfolio,
) -> str:
    """
    Build a neutral, advisor-facing explanation of why this model was chosen.
    Uses the investor's real attribute values — never hardcoded.
    """
    parts = [
        f"Selected for a {investor.risk_category}-risk investor",
    ]

    if investor.investment_objective:
        obj_label = investor.investment_objective.replace("_", " ")
        parts.append(f"with a {obj_label} investment objective")

    if investor.investment_horizon_years:
        parts.append(f"and a {investor.investment_horizon_years}-year investment horizon")

    if investor.segment:
        parts.append(f"(segment: {investor.segment})")

    reason = " ".join(parts) + "."

    if model.description:
        reason += f" {model.description}"

    return reason


def _build_line_items(
    allocations_orm: Sequence[ModelAllocation],
    metrics: Dict[str, Decimal],
) -> List[AllocationFitLineItem]:
    """
    Build one AllocationFitLineItem per ModelAllocation row.

    For asset classes with no metric (unmapped or zero holdings), current_pct
    is 0.  This is correct — unmapped holdings are a known limitation surfaced
    by the existing engine, not invented here.
    """
    items: List[AllocationFitLineItem] = []

    for alloc in allocations_orm:
        asset_class = alloc.asset_class.strip()
        key = asset_class.lower()

        current_pct   = metrics.get(key, Decimal("0.00"))
        min_pct       = _quantize(alloc.min_pct)
        target_pct    = _quantize(alloc.target_pct)
        max_pct       = _quantize(alloc.max_pct)
        deviation     = _quantize(current_pct - target_pct)
        band_status   = _compare_band(current_pct, min_pct, max_pct)

        explanation = _build_line_explanation(
            asset_class=asset_class,
            current_pct=current_pct,
            min_pct=min_pct,
            target_pct=target_pct,
            max_pct=max_pct,
            band_status=band_status,
            deviation=deviation,
        )

        items.append(
            AllocationFitLineItem(
                asset_class=asset_class,
                current_pct=current_pct,
                min_pct=min_pct,
                target_pct=target_pct,
                max_pct=max_pct,
                deviation_from_target_pp=deviation,
                status=band_status,
                explanation_text=explanation,
            )
        )

    return items


def _build_line_explanation(
    asset_class: str,
    current_pct: Decimal,
    min_pct: Decimal,
    target_pct: Decimal,
    max_pct: Decimal,
    band_status: str,
    deviation: Decimal,
) -> str:
    """
    Neutral explanation for one asset-class row.

    Never says "Sell", "Buy", or "Invest".
    Says "consider reviewing" rather than "fix this".
    """
    label = asset_class.capitalize()

    if band_status == _WITHIN:
        return (
            f"{label} allocation is {current_pct}%, within the model band "
            f"of {min_pct}%–{max_pct}% (target {target_pct}%)."
        )

    abs_dev = abs(deviation)

    if band_status == _ABOVE:
        pp_above = _quantize(current_pct - max_pct)
        return (
            f"{label} allocation is {current_pct}%, which is "
            f"{pp_above} percentage point{'s' if pp_above != 1 else ''} above "
            f"the model's upper band of {max_pct}% (target {target_pct}%). "
            "Consider reviewing this position."
        )

    # below
    pp_below = _quantize(min_pct - current_pct)
    return (
        f"{label} allocation is {current_pct}%, which is "
        f"{pp_below} percentage point{'s' if pp_below != 1 else ''} below "
        f"the model's lower band of {min_pct}% (target {target_pct}%). "
        "Consider reviewing this position."
    )


def _build_summary_text(
    line_items: List[AllocationFitLineItem],
    mismatch_count: int,
    total: int,
) -> str:
    if total == 0:
        return (
            "No model allocations are configured. "
            "An admin must add allocation bands to this model portfolio."
        )

    if mismatch_count == 0:
        return (
            f"All {total} asset-class allocation{'s are' if total != 1 else ' is'} "
            "within the configured model portfolio bands."
        )

    outside = [li for li in line_items if li.status != _WITHIN]
    details = "; ".join(
        f"{li.asset_class} ({li.status.replace('_', ' ')})"
        for li in outside
    )

    return (
        f"{mismatch_count} of {total} asset-class allocation"
        f"{'s are' if mismatch_count != 1 else ' is'} outside the configured "
        f"model portfolio bands: {details}."
    )
