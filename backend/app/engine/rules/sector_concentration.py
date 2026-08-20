from decimal import Decimal, ROUND_HALF_UP
from typing import List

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


@register_rule
class SectorConcentrationRule(BaseRule):
    code = "SECTOR_CONCENTRATION"
    name = "Sector Concentration"
    insight_type = InsightType.RISK
    dimension = DimensionType.SECTOR
    required_params = ["max_sector_pct"]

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

        threshold_pct = Decimal(str(config.params["max_sector_pct"]))
        findings: List[RuleFinding] = []
        quantize_format = Decimal("0.01")

        # 3. Check each aggregated sector weight
        for sector_name, sector_weight in context.weights_by_sector.items():
            if sector_weight > threshold_pct:
                breach_pp = sector_weight - threshold_pct
                
                # Affected ₹ = (excess pp / 100) * total_current_value
                affected_amount = (
                    (breach_pp / Decimal("100")) * context.total_current_value
                ).quantize(quantize_format, rounding=ROUND_HALF_UP)
                
                # Calculate total sector observed amount
                observed_amount = (
                    (sector_weight / Decimal("100")) * context.total_current_value
                ).quantize(quantize_format, rounding=ROUND_HALF_UP)

                # 4. Isolate contributing holdings in this sector
                sector_holdings = [
                    h for h in context.holdings 
                    if h.sector == sector_name and h.current_value > Decimal("0")
                ]
                
                # Sort descending by value so largest drivers appear first
                sector_holdings.sort(key=lambda h: h.current_value, reverse=True)

                contributing: List[ContributingHolding] = [
                    ContributingHolding(
                        holding_id=h.holding_id,
                        name=h.instrument_name,
                        value=h.current_value,
                        weight_pct=h.weight_pct,
                    )
                    for h in sector_holdings
                ]

                # 5. Build structured evidence payload for explainability rendering
                evidence = {
                    "rule_code": self.code,
                    "dimension": self.dimension.value,
                    "dimension_value": sector_name,
                    "observed": {
                        "value": float(sector_weight),
                        "unit": "pct",
                        "amount": float(observed_amount),
                    },
                    "threshold": {
                        "value": float(threshold_pct),
                        "unit": "pct",
                        "operator": ThresholdOperator.GREATER_THAN.value,
                        "source_scope": config.source_scope,
                    },
                    "breach": {
                        "magnitude_pp": float(breach_pp),
                        "excess_amount": float(affected_amount),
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
                        f"{sector_name} exposure is {sector_weight:.1f}%, exceeding the "
                        f"configured {threshold_pct:.1f}% limit ({config.source_scope})."
                    ),
                    "config_fingerprint": config.config_fingerprint,
                }

                findings.append(
                    RuleFinding(
                        rule_code=self.code,
                        insight_type=self.insight_type,
                        dimension=self.dimension,
                        dimension_value=sector_name,
                        observed_value=sector_weight,
                        observed_unit="pct",
                        threshold_value=threshold_pct,
                        threshold_operator=ThresholdOperator.GREATER_THAN,
                        breach_magnitude=breach_pp,
                        affected_amount=affected_amount,
                        contributing_holdings=contributing,
                        evidence=evidence,
                    )
                )

        return findings