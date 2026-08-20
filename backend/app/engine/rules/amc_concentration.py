"""AMC_CONCENTRATION -- a single fund house dominates the portfolio (7.2 #7).

Excess amount per fund house, same shape as sector concentration.

``Unclassified`` is skipped: direct equities have no AMC, so on an equity-heavy
book that bucket is usually the largest and would drown the real finding. Its
size is reported through ``DataQualityFlags.unclassified_amc_pct``.

NOTE (resolved ambiguity): :class:`~app.core.constants.Dimension` has no ``amc``
member and is fixed, so the finding is emitted at ``Dimension.PORTFOLIO`` with
the fund house as ``dimension_value``; ``evidence["dimension_type"] = "amc"``
records the real dimension for the UI and for ``portfolio_metrics`` joins.
"""
from __future__ import annotations

from app.core.constants import Dimension, InsightType, ObservedUnit, Operator, RuleCode
from app.engine.contracts import (
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.rules.base import BaseRule, contributing, excess_amount, is_unclassified
from app.engine.rules.registry import register

CODE = RuleCode.AMC_CONCENTRATION.value


@register
class AmcConcentrationRule(BaseRule):
    code = CODE
    name = "AMC concentration"
    insight_type = InsightType.RISK
    dimension = Dimension.PORTFOLIO
    required_params = ["max_amc_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        threshold = cfg.decimal("max_amc_pct")
        total = ctx.total_current_value
        findings: list[RuleFinding] = []

        for amc, slice_ in ctx.slices("amc").items():
            if is_unclassified(amc) or slice_.weight_pct <= threshold:
                continue
            holdings = ctx.holdings_in("amc", amc)
            findings.append(
                self.finding(
                    dimension_value=amc,
                    observed_value=slice_.weight_pct,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=threshold,
                    threshold_operator=Operator.GT,
                    breach_magnitude=slice_.weight_pct - threshold,
                    affected_amount=excess_amount(slice_.weight_pct, threshold, total),
                    observed_amount=slice_.current_value,
                    cfg=cfg,
                    source_param="max_amc_pct",
                    contributing_holdings=contributing(holdings),
                    evidence={
                        "dimension_type": "amc",
                        "amc_value": slice_.current_value,
                        "holdings_count": slice_.holdings_count,
                        "portfolio_value": total,
                        "unclassified_amc_pct": ctx.data_quality.unclassified_amc_pct,
                    },
                    template_values={
                        "risk_category": str(investor.risk_category).title(),
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
