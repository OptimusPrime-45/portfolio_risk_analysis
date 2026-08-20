"""SECTOR_CONCENTRATION -- sector exposure beyond the diversification limit (7.2 #2).

Look-through applies: a fund's underlying sector weights count where they really
sit. The denominator stays the whole portfolio value, so README Demo 1 lands on
42% of ₹20L = ₹8.4L against a 30% limit -> ₹2,40,000 excess and 12.0 pp breach.

``Unclassified`` is skipped: mutual funds without constituent data and cash have
no sector, and that bucket is frequently the largest one on a real book. It is an
absence of data, reported through ``DataQualityFlags``, not a concentration.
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
from app.engine.normalisation.lookthrough import sector_exposure
from app.engine.rules.base import BaseRule, contributing, excess_amount, is_unclassified
from app.engine.rules.registry import register

CODE = RuleCode.SECTOR_CONCENTRATION.value


def _sector_label(sector: str) -> str:
    """'Financial Services' -> 'financial', for '...-sector exposure' phrasing."""
    label = sector.strip().lower()
    for suffix in (" services", " sector", " sectors"):
        if label.endswith(suffix):
            label = label[: -len(suffix)]
            break
    return label.strip() or sector.strip().lower()


@register
class SectorConcentrationRule(BaseRule):
    code = CODE
    name = "Sector concentration"
    insight_type = InsightType.RISK
    dimension = Dimension.SECTOR
    required_params = ["max_sector_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        threshold = cfg.decimal("max_sector_pct")
        total = ctx.total_current_value
        exposure = sector_exposure(ctx)
        findings: list[RuleFinding] = []

        for sector, slice_ in ctx.slices("sector").items():
            if is_unclassified(sector) or slice_.weight_pct <= threshold:
                continue

            rows = exposure.get(sector, [])
            attributed = {str(h.id): v for h, v in rows}
            holdings = [h for h, _ in rows]

            affected = excess_amount(slice_.weight_pct, threshold, total)
            findings.append(
                self.finding(
                    dimension_value=sector,
                    observed_value=slice_.weight_pct,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=threshold,
                    threshold_operator=Operator.GT,
                    breach_magnitude=slice_.weight_pct - threshold,
                    affected_amount=affected,
                    observed_amount=slice_.current_value,
                    cfg=cfg,
                    source_param="max_sector_pct",
                    contributing_holdings=contributing(holdings, values=attributed),
                    evidence={
                        "portfolio_value": total,
                        "sector_value": slice_.current_value,
                        "holdings_count": len(holdings),
                        "look_through_applied": bool(ctx.fund_constituents),
                        "unclassified_sector_pct": ctx.data_quality.unclassified_sector_pct,
                    },
                    template_values={
                        "risk_category": str(investor.risk_category).title(),
                        "sector_label": _sector_label(sector),
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
