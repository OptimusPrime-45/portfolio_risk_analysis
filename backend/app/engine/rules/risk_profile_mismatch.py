"""RISK_PROFILE_MISMATCH -- portfolio aggressiveness vs stated risk category (7.2 #5).

Compares the portfolio's equity share against ``profile_equity_band`` for the
investor's risk category. Affected amount = the value sitting outside the band,
measured to the nearest band edge.

Unlike ASSET_ALLOCATION_MISMATCH this rule has no drift tolerance: the question
is not "has the book drifted" but "is this the right profile at all", so the
band is applied as stated.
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
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS, equity_band_for
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.normaliser import quantise_money
from app.engine.rules.base import BaseRule, contributing
from app.engine.rules.registry import register

CODE = RuleCode.RISK_PROFILE_MISMATCH.value


def resolve_equity_band(investor: InvestorContext, cfg: ResolvedConfig) -> tuple[Decimal, Decimal]:
    raw = cfg.get("profile_equity_band") or cfg.get("equity_band")
    if isinstance(raw, dict):
        return Decimal(str(raw["min"])), Decimal(str(raw["max"]))
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return Decimal(str(raw[0])), Decimal(str(raw[1]))
    band = equity_band_for(str(investor.risk_category))
    return Decimal(str(band["min"])), Decimal(str(band["max"]))


@register
class RiskProfileMismatchRule(BaseRule):
    code = CODE
    name = "Risk profile mismatch"
    insight_type = InsightType.RISK
    dimension = Dimension.ASSET_CLASS
    required_params = ["profile_equity_band"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        band_min, band_max = resolve_equity_band(investor, cfg)
        total = ctx.total_current_value
        slice_ = ctx.slices("asset_class").get(AssetClass.EQUITY.value)
        equity_pct = slice_.weight_pct if slice_ else ZERO
        equity_value = slice_.current_value if slice_ else ZERO

        if band_min <= equity_pct <= band_max:
            return []

        over = equity_pct > band_max
        edge = band_max if over else band_min
        gap = abs(equity_pct - edge)
        affected = quantise_money(gap / Decimal(100) * total)

        return [
            self.finding(
                dimension_value=AssetClass.EQUITY.value,
                observed_value=equity_pct,
                observed_unit=ObservedUnit.PCT,
                threshold_value=edge,
                threshold_operator=Operator.OUTSIDE_BAND,
                breach_magnitude=gap,
                affected_amount=affected,
                observed_amount=equity_value,
                cfg=cfg,
                source_param="profile_equity_band",
                contributing_holdings=contributing(
                    ctx.holdings_in("asset_class", AssetClass.EQUITY.value)
                ),
                evidence={
                    "risk_category": str(investor.risk_category),
                    "band_min_pct": band_min,
                    "band_max_pct": band_max,
                    "nearest_band_edge_pct": edge,
                    "direction": "over" if over else "under",
                    "equity_value": equity_value,
                    "portfolio_value": total,
                },
                template_values={
                    "risk_category": str(investor.risk_category).title(),
                    "band_min": band_min,
                    "band_max": band_max,
                    "direction": "above" if over else "below",
                },
            )
        ]
