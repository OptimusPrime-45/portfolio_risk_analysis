"""ASSET_ALLOCATION_MISMATCH -- allocation drifted outside the model band (7.2 #3).

Fires when an asset class sits outside
``[min_pct - drift_tolerance_pp, max_pct + drift_tolerance_pp]``.
The affected amount is the money needed to get back to the *nearest band edge*
(the model band edge itself, not the tolerance-widened one), because the
tolerance is slack before we raise the flag, not a target to rebalance to.

README Demo 3: conservative investor, 68% equity, band 20-35 with 5 pp drift ->
68 > 40 so it fires; nearest edge 35 -> 33 pp -> ₹6,60,000 on a ₹20L portfolio.

``AssetClass.UNCLASSIFIED`` is excluded from band comparison: holdings we could
not map are a data-quality problem, not an allocation decision. The excluded
value is recorded in the finding evidence.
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
    AllocationBand,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS, model_allocation_for
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.normaliser import quantise_money
from app.engine.rules.base import BaseRule, contributing
from app.engine.rules.registry import register

CODE = RuleCode.ASSET_ALLOCATION_MISMATCH.value


def resolve_bands(
    investor: InvestorContext, cfg: ResolvedConfig
) -> tuple[dict[str, AllocationBand], str, int]:
    """Model bands for this investor: assigned model portfolio > config > defaults."""
    model = investor.model_portfolio
    if model is not None and model.bands:
        bands = {b.asset_class.value: b for b in model.bands}
        return bands, f"{model.name} v{model.version}", model.version

    raw = cfg.get("model_allocation") or model_allocation_for(str(investor.risk_category))
    bands = {}
    for asset_class, edges in raw.items():
        bands[str(asset_class)] = AllocationBand(
            asset_class=AssetClass(str(asset_class)),
            min_pct=Decimal(str(edges["min"])),
            target_pct=Decimal(str(edges.get("target", edges["min"]))),
            max_pct=Decimal(str(edges["max"])),
        )
    label = f"{str(investor.risk_category).title()} v1"
    return bands, label, 1


@register
class AssetAllocationMismatchRule(BaseRule):
    code = CODE
    name = "Asset allocation mismatch"
    insight_type = InsightType.RISK
    dimension = Dimension.ASSET_CLASS
    required_params = ["drift_tolerance_pp"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if not ctx.is_analysable or self.missing_params(cfg):
            return []

        drift = cfg.decimal("drift_tolerance_pp")
        bands, model_label, model_version = resolve_bands(investor, cfg)
        if not bands:
            return []

        total = ctx.total_current_value
        slices = ctx.slices("asset_class")
        unclassified_value = ctx.value_of("asset_class", AssetClass.UNCLASSIFIED.value)
        findings: list[RuleFinding] = []

        for asset_class in sorted(bands):
            if asset_class == AssetClass.UNCLASSIFIED.value:
                continue
            band = bands[asset_class]
            slice_ = slices.get(asset_class)
            actual = slice_.weight_pct if slice_ else ZERO

            lower_gate = band.min_pct - drift
            upper_gate = band.max_pct + drift
            if lower_gate <= actual <= upper_gate:
                continue

            over = actual > upper_gate
            edge = band.max_pct if over else band.min_pct
            gap = abs(actual - edge)
            affected = quantise_money(gap / Decimal(100) * total)

            holdings = ctx.holdings_in("asset_class", asset_class)
            findings.append(
                self.finding(
                    dimension_value=asset_class,
                    observed_value=actual,
                    observed_unit=ObservedUnit.PCT,
                    threshold_value=edge,
                    threshold_operator=Operator.OUTSIDE_BAND,
                    breach_magnitude=gap,
                    affected_amount=affected,
                    observed_amount=slice_.current_value if slice_ else ZERO,
                    cfg=cfg,
                    source_param="drift_tolerance_pp",
                    contributing_holdings=contributing(holdings),
                    evidence={
                        "band_min_pct": band.min_pct,
                        "band_target_pct": band.target_pct,
                        "band_max_pct": band.max_pct,
                        "drift_tolerance_pp": drift,
                        "tolerance_min_pct": lower_gate,
                        "tolerance_max_pct": upper_gate,
                        "direction": "over" if over else "under",
                        "nearest_band_edge_pct": edge,
                        "model_portfolio": model_label,
                        "model_portfolio_version": model_version,
                        "portfolio_value": total,
                        "unclassified_excluded_value": unclassified_value,
                    },
                    template_values={
                        "asset_class_label": asset_class.replace("_", " ").title(),
                        "model_name": model_label,
                        "band_min": band.min_pct,
                        "band_max": band.max_pct,
                        "drift_pp": drift,
                        "direction": "over" if over else "under",
                        "risk_category": str(investor.risk_category).title(),
                    },
                )
            )

        findings.sort(key=lambda f: (-f.affected_amount, f.dimension_value))
        return findings
