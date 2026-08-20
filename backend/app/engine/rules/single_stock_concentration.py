from decimal import ROUND_HALF_UP, Decimal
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


QUANTIZE = Decimal("0.01")


@register_rule
class SingleStockConcentrationRule(BaseRule):
    """
    One holding dominates the portfolio.

    Applies to ANY instrument, not only equities - a portfolio that is 60% one
    debt fund is a concentration the advisor should discuss, and Readme S7.2
    defines the observed metric as "max single instrument weight".

    Note the deliberate difference from the scenario engine's concentration
    volatility premium, which counts only equity and alternate holdings: that
    premium models idiosyncratic market risk, whereas this rule flags
    single-name dependence. Different questions, different scopes - see
    app/engine/scenario/concentration.py.
    """

    code = "SINGLE_STOCK_CONCENTRATION"
    name = "Single Holding Concentration"
    insight_type = InsightType.RISK
    dimension = DimensionType.INSTRUMENT
    required_params = ["max_single_instrument_pct"]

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

        threshold_pct = Decimal(str(config.params["max_single_instrument_pct"]))
        findings: List[RuleFinding] = []

        # 3. Largest first, so the most severe breach heads the list
        breaching = [
            h
            for h in context.holdings
            if h.weight_pct > threshold_pct and h.current_value > Decimal("0")
        ]
        breaching.sort(key=lambda h: h.weight_pct, reverse=True)

        for holding in breaching:
            breach_pp = holding.weight_pct - threshold_pct

            # Affected Rs = (excess pp / 100) * total_current_value
            affected_amount = (
                (breach_pp / Decimal("100")) * context.total_current_value
            ).quantize(QUANTIZE, rounding=ROUND_HALF_UP)

            contributing = [
                ContributingHolding(
                    holding_id=holding.holding_id,
                    name=holding.instrument_name,
                    value=holding.current_value,
                    weight_pct=holding.weight_pct,
                )
            ]

            evidence = {
                "rule_code": self.code,
                "dimension": self.dimension.value,
                "dimension_value": holding.instrument_name,
                "observed": {
                    "value": float(holding.weight_pct),
                    "unit": "pct",
                    "amount": float(holding.current_value),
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
                        "holding_id": holding.holding_id,
                        "name": holding.instrument_name,
                        "value": float(holding.current_value),
                        "weight": float(holding.weight_pct),
                    }
                ],
                "why": (
                    f"{holding.instrument_name} is {holding.weight_pct:.1f}% of the "
                    f"portfolio, above the configured {threshold_pct:.1f}% single-holding "
                    f"limit ({config.source_scope}). Excess exposure: "
                    f"{breach_pp:.1f} pp (Rs.{affected_amount:,.2f})."
                ),
                "config_fingerprint": config.config_fingerprint,
            }

            findings.append(
                RuleFinding(
                    rule_code=self.code,
                    insight_type=self.insight_type,
                    dimension=self.dimension,
                    dimension_value=holding.instrument_name,
                    observed_value=holding.weight_pct,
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
