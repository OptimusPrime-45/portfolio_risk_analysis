from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Dict, List, Optional, Tuple

from app.engine.contracts import (
    ContributingHolding,
    DimensionType,
    InsightType,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
    ThresholdOperator,
)
from app.engine.rules.base import BaseRule
from app.engine.rules.registry import register_rule


QUANTIZE = Decimal("0.01")


@register_rule
class AssetAllocationMismatchRule(BaseRule):
    """
    Actual allocation has drifted outside the investor's model band.

    WHERE THE BANDS COME FROM
    -------------------------
    A rule receives only (PortfolioContext, InvestorContext, ResolvedConfig) -
    that signature is fixed, and model_allocations rows are not passed. So the
    bands travel in params_json, keyed by asset class and using the same
    min/target/max column names as the model_allocations table so seeding is a
    direct copy:

        {
          "model_allocation": {
            "equity": {"min_pct": 20, "target_pct": 25, "max_pct": 35},
            "debt":   {"min_pct": 50, "target_pct": 60, "max_pct": 70}
          },
          "drift_tolerance_pp": 5
        }

    If a band omits min_pct/max_pct, they are derived as target_pct +/-
    drift_tolerance_pp, which is how Readme S16 expresses the same idea.

    Affected amount is the money needed to return to the NEAREST BAND EDGE, not
    to target - that is the smallest trade which resolves the breach, and it is
    what Demo Scenario 3 expects (68% equity against a 20-35% band on a Rs.20L
    portfolio = 33pp = Rs.6,60,000).
    """

    code = "ASSET_ALLOCATION_MISMATCH"
    name = "Asset Allocation Mismatch"
    insight_type = InsightType.RISK
    dimension = DimensionType.ASSET_CLASS
    required_params = ["model_allocation"]

    def evaluate(
        self,
        context: PortfolioContext,
        investor: InvestorContext,
        config: ResolvedConfig,
    ) -> List[RuleFinding]:
        # 1. Guardrail: Validate config parameters
        self.validate_config(config)

        # 2. Guardrail: Skip if portfolio has no value
        if context.total_current_value <= Decimal("0"):
            return []

        model_allocation: Dict[str, Any] = config.params["model_allocation"] or {}
        if not model_allocation:
            return []

        tolerance = config.params.get("drift_tolerance_pp")
        drift_tolerance = Decimal(str(tolerance)) if tolerance is not None else None

        findings: List[RuleFinding] = []

        for asset_class in sorted(model_allocation.keys()):
            band = model_allocation[asset_class]
            bounds = self._resolve_band(band, drift_tolerance)
            if bounds is None:
                # A band we cannot interpret is skipped rather than guessed at -
                # inventing a threshold would produce an insight nobody can trace.
                continue

            min_pct, target_pct, max_pct = bounds
            observed_pct = context.weights_by_asset_class.get(asset_class, Decimal("0"))

            if min_pct <= observed_pct <= max_pct:
                continue

            if observed_pct > max_pct:
                breached_edge = max_pct
                breach_pp = observed_pct - max_pct
                direction = "over"
            else:
                breached_edge = min_pct
                breach_pp = min_pct - observed_pct
                direction = "under"

            affected_amount = (
                (breach_pp / Decimal("100")) * context.total_current_value
            ).quantize(QUANTIZE, rounding=ROUND_HALF_UP)

            observed_amount = (
                (observed_pct / Decimal("100")) * context.total_current_value
            ).quantize(QUANTIZE, rounding=ROUND_HALF_UP)

            class_holdings = [
                h
                for h in context.holdings
                if h.asset_class == asset_class and h.current_value > Decimal("0")
            ]
            class_holdings.sort(key=lambda h: h.current_value, reverse=True)

            contributing: List[ContributingHolding] = [
                ContributingHolding(
                    holding_id=h.holding_id,
                    name=h.instrument_name,
                    value=h.current_value,
                    weight_pct=h.weight_pct,
                )
                for h in class_holdings
            ]

            evidence = {
                "rule_code": self.code,
                "dimension": self.dimension.value,
                "dimension_value": asset_class,
                "observed": {
                    "value": float(observed_pct),
                    "unit": "pct",
                    "amount": float(observed_amount),
                },
                "threshold": {
                    "value": float(breached_edge),
                    "unit": "pct",
                    "operator": ThresholdOperator.OUTSIDE_BAND.value,
                    "min_pct": float(min_pct),
                    "target_pct": float(target_pct) if target_pct is not None else None,
                    "max_pct": float(max_pct),
                    "source_scope": config.source_scope,
                },
                "breach": {
                    "magnitude_pp": float(breach_pp),
                    "direction": direction,
                    "rebalancing_amount": float(affected_amount),
                },
                "contributing_holdings": [
                    {
                        "holding_id": c.holding_id,
                        "name": c.name,
                        "value": float(c.value),
                        "weight": float(c.weight_pct),
                    }
                    for c in contributing
                ],
                "why": (
                    f"{asset_class.title()} allocation is {observed_pct:.1f}%, "
                    f"{direction} the model band of {min_pct:.1f}%-{max_pct:.1f}% "
                    f"({config.source_scope}). Rebalancing "
                    f"Rs.{affected_amount:,.2f} would bring it back to the band."
                ),
                "config_fingerprint": config.config_fingerprint,
            }

            findings.append(
                RuleFinding(
                    rule_code=self.code,
                    insight_type=self.insight_type,
                    dimension=self.dimension,
                    dimension_value=asset_class,
                    observed_value=observed_pct,
                    observed_unit="pct",
                    threshold_value=breached_edge,
                    threshold_operator=ThresholdOperator.OUTSIDE_BAND,
                    breach_magnitude=breach_pp,
                    affected_amount=affected_amount,
                    contributing_holdings=contributing,
                    evidence=evidence,
                )
            )

        return findings

    @staticmethod
    def _resolve_band(
        band: Any,
        drift_tolerance: Optional[Decimal],
    ) -> Optional[Tuple[Decimal, Optional[Decimal], Decimal]]:
        """
        Normalise one asset class's band into (min_pct, target_pct, max_pct).

        Accepts either an explicit band or a bare target number, which is how a
        model portfolio expressed only as targets plus a drift tolerance reads
        (Readme S16). Returns None when the band cannot be interpreted, so the
        caller can skip rather than invent a threshold.
        """
        target: Optional[Decimal] = None
        min_pct: Optional[Decimal] = None
        max_pct: Optional[Decimal] = None

        if isinstance(band, dict):
            if band.get("target_pct") is not None:
                target = Decimal(str(band["target_pct"]))
            if band.get("min_pct") is not None:
                min_pct = Decimal(str(band["min_pct"]))
            if band.get("max_pct") is not None:
                max_pct = Decimal(str(band["max_pct"]))
        elif isinstance(band, (int, float, str, Decimal)):
            try:
                target = Decimal(str(band))
            except Exception:
                return None
        else:
            return None

        if min_pct is None or max_pct is None:
            if target is None or drift_tolerance is None:
                return None
            min_pct = target - drift_tolerance if min_pct is None else min_pct
            max_pct = target + drift_tolerance if max_pct is None else max_pct

        if min_pct > max_pct:
            return None

        # A band cannot extend below zero; a negative allocation is meaningless.
        if min_pct < Decimal("0"):
            min_pct = Decimal("0")

        return min_pct, target, max_pct
