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


CASH_ASSET_CLASS = "cash"
QUANTIZE = Decimal("0.01")


@register_rule
class IdleCashRule(BaseRule):
    """
    Un-deployed cash sitting above what the investor plausibly needs on hand.

    Fires only when BOTH the absolute and percentage thresholds are exceeded.
    Either alone produces noise: 12% of a small portfolio may be barely a lakh,
    and a few lakh in a large one may be a rounding error. Requiring both keeps
    the insight material, which is what earns an advisor's attention.

    Deployable amount is measured against the BINDING threshold - whichever of
    the two implies more cash should stay put - so the suggestion never proposes
    deploying money the other rule would immediately want back.
    """

    code = "IDLE_CASH"
    name = "Idle Cash"
    insight_type = InsightType.OPPORTUNITY
    dimension = DimensionType.CASH
    required_params = ["idle_cash_amount", "idle_cash_pct"]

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

        amount_threshold = Decimal(str(config.params["idle_cash_amount"]))
        pct_threshold = Decimal(str(config.params["idle_cash_pct"]))

        cash_holdings = [
            h
            for h in context.holdings
            if h.asset_class == CASH_ASSET_CLASS and h.current_value > Decimal("0")
        ]
        holdings_cash = sum(
            (h.current_value for h in cash_holdings), Decimal("0")
        )

        # cash_balance on the snapshot is DERIVED from cash-class holdings
        # (ingestion_service), so it mirrors them rather than adding to them.
        # Adding both would double count; fall back to the balance only when no
        # cash holdings were itemised.
        observed_cash = holdings_cash if holdings_cash > Decimal("0") else context.cash_balance

        if observed_cash <= Decimal("0"):
            return []

        observed_pct = (observed_cash / context.total_current_value) * Decimal("100")
        pct_threshold_amount = (pct_threshold / Decimal("100")) * context.total_current_value

        # 3. Both thresholds must be breached for the opportunity to be material
        if observed_cash <= amount_threshold or observed_pct <= pct_threshold:
            return []

        # 4. Deployable amount measured against the binding threshold
        binding_threshold = max(amount_threshold, pct_threshold_amount)
        deployable = (observed_cash - binding_threshold).quantize(
            QUANTIZE, rounding=ROUND_HALF_UP
        )

        if deployable <= Decimal("0"):
            return []

        observed_cash_q = observed_cash.quantize(QUANTIZE, rounding=ROUND_HALF_UP)
        binding_threshold_q = binding_threshold.quantize(QUANTIZE, rounding=ROUND_HALF_UP)

        cash_holdings.sort(key=lambda h: h.current_value, reverse=True)
        contributing: List[ContributingHolding] = [
            ContributingHolding(
                holding_id=h.holding_id,
                name=h.instrument_name,
                value=h.current_value,
                weight_pct=h.weight_pct,
            )
            for h in cash_holdings
        ]

        binding_source = (
            "amount" if amount_threshold >= pct_threshold_amount else "pct"
        )

        evidence = {
            "rule_code": self.code,
            "dimension": self.dimension.value,
            "dimension_value": CASH_ASSET_CLASS,
            "observed": {
                "value": float(observed_cash_q),
                "unit": "amount",
                "pct": float(observed_pct),
            },
            "threshold": {
                "value": float(binding_threshold_q),
                "unit": "amount",
                "operator": ThresholdOperator.GREATER_THAN.value,
                "amount_threshold": float(amount_threshold),
                "pct_threshold": float(pct_threshold),
                "binding": binding_source,
                "source_scope": config.source_scope,
            },
            "breach": {
                "magnitude_amount": float(deployable),
                "deployable_amount": float(deployable),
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
                f"Cash and liquid holdings total Rs.{observed_cash_q:,.2f} "
                f"({observed_pct:.1f}% of the portfolio), above the configured "
                f"reserve of Rs.{binding_threshold_q:,.2f} ({config.source_scope}). "
                f"Rs.{deployable:,.2f} is available to deploy."
            ),
            "config_fingerprint": config.config_fingerprint,
        }

        return [
            RuleFinding(
                rule_code=self.code,
                insight_type=self.insight_type,
                dimension=self.dimension,
                dimension_value=CASH_ASSET_CLASS,
                observed_value=observed_cash_q,
                observed_unit="amount",
                threshold_value=binding_threshold_q,
                threshold_operator=ThresholdOperator.GREATER_THAN,
                breach_magnitude=deployable,
                affected_amount=deployable,
                contributing_holdings=contributing,
                evidence=evidence,
            )
        ]
