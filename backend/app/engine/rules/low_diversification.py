"""LOW_DIVERSIFICATION -- too few effective positions (README 7.2 #6).

Two ways to be under-diversified:

* fewer distinct non-cash positions than ``min_holdings``; or
* an instrument-level Herfindahl index above ``max_hhi`` -- i.e. nominally many
  holdings but effectively a handful, because ``effective = 1 / HHI``.

One portfolio-level finding either way. The affected amount is the whole
portfolio value: concentration risk is not confined to a slice of it.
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
from app.engine.metrics.indices import effective_holdings, hhi
from app.engine.rules.base import BaseRule, contributing
from app.engine.rules.registry import register

CODE = RuleCode.LOW_DIVERSIFICATION.value


@register
class LowDiversificationRule(BaseRule):
    code = CODE
    name = "Low diversification"
    insight_type = InsightType.RISK
    dimension = Dimension.PORTFOLIO
    required_params = ["min_holdings"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        invested = [h for h in ctx.holdings if h.asset_class != AssetClass.CASH.value]
        if not invested:
            return []

        min_holdings = cfg.decimal("min_holdings")
        max_hhi_raw = cfg.get("max_hhi")
        max_hhi = Decimal(str(max_hhi_raw)) if max_hhi_raw is not None else None

        count = Decimal(len(invested))
        index = hhi(h.weight_pct for h in invested)
        effective = effective_holdings(index)

        too_few = count < min_holdings
        too_concentrated = max_hhi is not None and index > max_hhi
        if not (too_few or too_concentrated):
            return []

        total = ctx.total_current_value
        if too_few:
            observed, threshold, unit = count, min_holdings, ObservedUnit.COUNT
            source_param = "min_holdings"
        else:
            observed, threshold, unit = index, max_hhi, ObservedUnit.RATIO
            source_param = "max_hhi"

        # LT for the count breach, GT for the HHI breach.
        operator = Operator.LT if too_few else Operator.GT
        breach = (threshold - observed) if too_few else (observed - threshold)

        return [
            self.finding(
                dimension_value="portfolio",
                observed_value=observed,
                observed_unit=unit,
                threshold_value=threshold,
                threshold_operator=operator,
                breach_magnitude=breach,
                affected_amount=total,
                observed_amount=total,
                cfg=cfg,
                source_param=source_param,
                contributing_holdings=contributing(invested),
                evidence={
                    "holdings_count": len(invested),
                    "min_holdings": min_holdings,
                    "hhi": index,
                    "max_hhi": max_hhi if max_hhi is not None else ZERO,
                    "effective_holdings": effective,
                    "breached_min_holdings": too_few,
                    "breached_max_hhi": too_concentrated,
                    "portfolio_value": total,
                },
                template_values={
                    "risk_category": str(investor.risk_category).title(),
                    "holdings_count": len(invested),
                    "threshold_count": min_holdings,
                    "effective_holdings": effective,
                    "hhi": index,
                },
            )
        ]
