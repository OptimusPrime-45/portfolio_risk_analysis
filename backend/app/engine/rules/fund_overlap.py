"""FUND_OVERLAP -- two funds holding the same underlying stocks (README 7.2 #8).

Pairwise weight intersection over ``ctx.fund_constituents``:

    overlap_pct = Σ min(weight_a_i, weight_b_i)   over common underlyings

NOTE (resolved ambiguity): README calls the affected amount the "overlapping
corpus" without defining it. We use ``overlap_pct / 100 * min(value_a, value_b)``
-- the redundant slice that consolidation would actually free up. Using the
combined value would double-count the same duplicated exposure and inflate the
run-level ₹-at-risk total.
"""
from __future__ import annotations

from decimal import Decimal
from itertools import combinations

from app.core.constants import Dimension, InsightType, ObservedUnit, Operator, RuleCode
from app.engine.contracts import (
    ZERO,
    ContributingHolding,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.lookthrough import fund_weight_map, overlap_pct, underlying_key
from app.engine.normalisation.normaliser import quantise_money, quantise_pct
from app.engine.normalisation.taxonomy import is_fund_like
from app.engine.rules.base import BaseRule
from app.engine.rules.registry import register

CODE = RuleCode.FUND_OVERLAP.value


@register
class FundOverlapRule(BaseRule):
    code = CODE
    name = "Fund overlap"
    insight_type = InsightType.RISK
    dimension = Dimension.FUND_PAIR
    required_params = ["max_overlap_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg) or not ctx.fund_constituents:
            return []

        threshold = cfg.decimal("max_overlap_pct")
        funds = [
            h
            for h in ctx.holdings
            if is_fund_like(h.instrument.instrument_type) and h.current_value > ZERO
        ]
        if len(funds) < 2:
            return []

        weights = {
            str(h.instrument.id): fund_weight_map(ctx.fund_constituents, str(h.instrument.id))
            for h in funds
        }
        findings: list[RuleFinding] = []

        for fund_a, fund_b in combinations(funds, 2):
            map_a = weights.get(str(fund_a.instrument.id)) or {}
            map_b = weights.get(str(fund_b.instrument.id)) or {}
            if not map_a or not map_b:
                continue

            # Stable pair identity: alphabetical by fund name.
            first, second = sorted((fund_a, fund_b), key=lambda h: h.instrument.name)
            observed = quantise_pct(overlap_pct(map_a, map_b))
            if observed <= threshold:
                continue

            smaller_value = min(fund_a.current_value, fund_b.current_value)
            affected = quantise_money(observed / Decimal(100) * smaller_value)

            shared = sorted(set(map_a) & set(map_b))
            shared_names = [
                c.underlying_name
                for c in ctx.fund_constituents
                if underlying_key(c) in set(shared)
            ]
            findings.append(
                self.finding(
                    dimension_value=f"{first.instrument.name} | {second.instrument.name}",
                    observed_value=observed,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=threshold,
                    threshold_operator=Operator.GT,
                    breach_magnitude=observed - threshold,
                    affected_amount=affected,
                    observed_amount=quantise_money(
                        fund_a.current_value + fund_b.current_value
                    ),
                    cfg=cfg,
                    source_param="max_overlap_pct",
                    contributing_holdings=[
                        ContributingHolding(
                            holding_id=h.id,
                            name=h.instrument.name,
                            value=h.current_value,
                            weight_pct=h.weight_pct,
                        )
                        for h in sorted(
                            (fund_a, fund_b), key=lambda h: (-h.current_value, h.instrument.name)
                        )
                    ],
                    evidence={
                        "fund_a": first.instrument.name,
                        "fund_b": second.instrument.name,
                        "fund_a_value": first.current_value,
                        "fund_b_value": second.current_value,
                        "shared_underlyings": sorted(dict.fromkeys(shared_names)),
                        "shared_underlying_count": len(shared),
                        "overlap_basis_value": smaller_value,
                        "portfolio_value": ctx.total_current_value,
                    },
                    template_values={
                        "fund_a": first.instrument.name,
                        "fund_b": second.instrument.name,
                        "risk_category": str(investor.risk_category).title(),
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
