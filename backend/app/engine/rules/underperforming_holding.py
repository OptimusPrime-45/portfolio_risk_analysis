"""UNDERPERFORMING_HOLDING -- review candidate, not advice (README 7.2 #9).

Fires when ``absolute_return_pct`` is below ``underperf_threshold_pct`` **and**
the position has been held at least ``min_holding_period_days``.

README 17: a holding with no ``avg_cost_price`` has no return, so the rule skips
it entirely rather than treating a missing cost basis as a 0% return. The same
applies to a holding with no ``holding_since`` -- we cannot prove the minimum
period elapsed, so we stay silent.

The holding period is measured against ``ctx.as_of_date``; no clock is read.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import Dimension, InsightType, ObservedUnit, Operator, RuleCode
from app.engine.contracts import (
    ZERO,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.rules.base import BaseRule, contributing
from app.engine.rules.registry import register

CODE = RuleCode.UNDERPERFORMING_HOLDING.value


@register
class UnderperformingHoldingRule(BaseRule):
    code = CODE
    name = "Underperforming holding"
    insight_type = InsightType.OPPORTUNITY
    dimension = Dimension.INSTRUMENT
    required_params = ["underperf_threshold_pct", "min_holding_period_days"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if self.missing_params(cfg):
            return []

        threshold = cfg.decimal("underperf_threshold_pct")
        min_days = int(cfg.get("min_holding_period_days") or 0)
        findings: list[RuleFinding] = []

        for holding in ctx.holdings:
            # README 17: no cost basis -> no return-based finding, ever.
            if holding.avg_cost_price is None or holding.invested_value <= ZERO:
                continue
            days = holding.holding_period_days(ctx.as_of_date)
            if days is None or days < min_days:
                continue
            observed = Decimal(str(holding.absolute_return_pct))
            if observed >= threshold:
                continue

            findings.append(
                self.finding(
                    dimension_value=holding.instrument.name,
                    observed_value=observed,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=threshold,
                    threshold_operator=Operator.LT,
                    breach_magnitude=threshold - observed,
                    affected_amount=holding.current_value,
                    observed_amount=holding.current_value,
                    cfg=cfg,
                    source_param="underperf_threshold_pct",
                    contributing_holdings=contributing([holding]),
                    evidence={
                        "invested_value": holding.invested_value,
                        "current_value": holding.current_value,
                        "unrealised_gain": holding.unrealised_gain,
                        "holding_period_days": days,
                        "min_holding_period_days": min_days,
                        "holding_since": holding.holding_since,
                        "benchmark_name": holding.instrument.benchmark_name,
                        "portfolio_value": ctx.total_current_value,
                    },
                    template_values={
                        "risk_category": str(investor.risk_category).title(),
                        "holding_period_days": days,
                        "held_since": holding.holding_since,
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
