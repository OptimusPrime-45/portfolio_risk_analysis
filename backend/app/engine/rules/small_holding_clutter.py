"""SMALL_HOLDING_CLUTTER -- consolidation opportunity (README 7.2 #10).

Every non-cash position below ``min_holding_weight_pct`` of the portfolio is
clutter: it costs attention and paperwork without moving the outcome. One
portfolio-level finding; the affected amount is their summed value.

NOTE (resolved ambiguity): README does not say how many sub-scale positions make
"clutter". ``min_cluttered_count`` (default 3) stops a single odd-lot from
raising an insight; the observed value is therefore that count, with the weight
threshold recorded in the evidence.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import (
    AssetClass,
    Dimension,
    InsightType,
    ObservedUnit,
    Operator,
    RuleCode,
)
from app.engine.contracts import (
    ZERO,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.normaliser import quantise_money
from app.engine.rules.base import BaseRule, contributing
from app.engine.rules.registry import register

CODE = RuleCode.SMALL_HOLDING_CLUTTER.value


@register
class SmallHoldingClutterRule(BaseRule):
    code = CODE
    name = "Small holding clutter"
    insight_type = InsightType.OPPORTUNITY
    dimension = Dimension.PORTFOLIO
    required_params = ["min_holding_weight_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        min_weight = cfg.decimal("min_holding_weight_pct")
        min_count = int(cfg.get("min_cluttered_count") or 1)

        small = [
            h
            for h in ctx.holdings
            if h.asset_class != AssetClass.CASH.value
            and ZERO < h.weight_pct < min_weight
        ]
        if len(small) < min_count:
            return []

        affected = quantise_money(sum((h.current_value for h in small), ZERO))
        observed = Decimal(len(small))

        return [
            self.finding(
                dimension_value="portfolio",
                observed_value=observed,
                observed_unit=ObservedUnit.COUNT,
                threshold_value=Decimal(min_count),
                threshold_operator=Operator.GT,
                breach_magnitude=observed - Decimal(min_count),
                affected_amount=affected,
                observed_amount=affected,
                cfg=cfg,
                source_param="min_holding_weight_pct",
                contributing_holdings=contributing(small),
                evidence={
                    "min_holding_weight_pct": min_weight,
                    "min_cluttered_count": min_count,
                    "small_holdings_count": len(small),
                    "small_holdings_value": affected,
                    "total_holdings_count": len(ctx.holdings),
                    "portfolio_value": ctx.total_current_value,
                },
                template_values={
                    "risk_category": str(investor.risk_category).title(),
                    "small_holdings_count": len(small),
                    "min_weight_pct": min_weight,
                },
            )
        ]
