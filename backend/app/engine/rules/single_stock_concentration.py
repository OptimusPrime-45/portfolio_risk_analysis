"""SINGLE_STOCK_CONCENTRATION -- one holding dominates the portfolio (README 7.2 #1).

Affected amount = ``(weight_pct - threshold_pct) / 100 * portfolio_value``: the
rupees sitting above the limit, not the whole position.
"""
from __future__ import annotations

from app.core.constants import (
    AssetClass,
    Dimension,
    InsightType,
    ObservedUnit,
    Operator,
    RuleCode,
)
from app.engine.contracts import (
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.taxonomy import is_fund_like
from app.engine.rules.base import BaseRule, contributing, excess_amount, is_unclassified
from app.engine.rules.registry import register

CODE = RuleCode.SINGLE_STOCK_CONCENTRATION.value


@register
class SingleStockConcentrationRule(BaseRule):
    code = CODE
    name = "Single-stock concentration"
    insight_type = InsightType.RISK
    dimension = Dimension.INSTRUMENT
    required_params = ["max_single_instrument_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        # README 17: a zero-value portfolio has no percentages to compare.
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        threshold = cfg.decimal("max_single_instrument_pct")
        total = ctx.total_current_value
        findings: list[RuleFinding] = []

        for name, slice_ in ctx.slices("instrument").items():
            if is_unclassified(name) or slice_.weight_pct <= threshold:
                continue
            holdings = ctx.holdings_in("instrument", name)
            if not holdings:
                continue
            # Cash sits in its own rule; a large cash balance is not "one stock".
            if all(h.asset_class == AssetClass.CASH.value for h in holdings):
                continue
            # NOTE (resolved ambiguity): README calls the metric "max single
            # instrument weight" but names the rule single-*stock* concentration
            # and demos it on a stock. A mutual fund or ETF is internally
            # diversified, so a 28% flexi-cap position is not single-name risk --
            # LOW_DIVERSIFICATION and AMC_CONCENTRATION cover that instead.
            if all(is_fund_like(h.instrument.instrument_type) for h in holdings):
                continue

            affected = excess_amount(slice_.weight_pct, threshold, total)
            breach = slice_.weight_pct - threshold
            findings.append(
                self.finding(
                    dimension_value=name,
                    observed_value=slice_.weight_pct,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=threshold,
                    threshold_operator=Operator.GT,
                    breach_magnitude=breach,
                    affected_amount=affected,
                    observed_amount=slice_.current_value,
                    cfg=cfg,
                    source_param="max_single_instrument_pct",
                    contributing_holdings=contributing(holdings),
                    evidence={
                        "portfolio_value": total,
                        "instrument_value": slice_.current_value,
                        "holdings_count": slice_.holdings_count,
                        "asset_class": holdings[0].asset_class,
                    },
                    template_values={
                        "risk_category": str(investor.risk_category).title(),
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
