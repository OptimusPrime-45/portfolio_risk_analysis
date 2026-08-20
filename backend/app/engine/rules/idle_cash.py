"""IDLE_CASH -- un-deployed cash earning a sub-optimal return (README 7.2 #4).

Observed value = ``cash_balance`` + every cash-equivalent holding (liquid,
overnight, money-market, arbitrage schemes).

Two thresholds, and the rule fires when **either** is exceeded. The affected
amount is always measured against the **binding** threshold, defined as

    binding = max(idle_cash_amount, idle_cash_pct / 100 * portfolio_value)

which is the conservative reading -- it never overstates the deployable surplus.

README Demo 2: ₹21,00,000 portfolio, ₹4,20,000 cash + liquid, ₹2,00,000 amount
threshold and 8% (= ₹1,68,000). Binding is ₹2,00,000, deployable ₹2,20,000.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import Dimension, InsightType, ObservedUnit, Operator, RuleCode
from app.engine.contracts import (
    ZERO,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.defaults import DEFAULT_PRIORITY_WEIGHTS
from app.engine.explain.templates import ACTION_TEMPLATES, EXPLANATION_TEMPLATES, WHY_TEMPLATES
from app.engine.normalisation.normaliser import (
    cash_like_holdings,
    idle_cash_value,
    quantise_money,
)
from app.engine.rules.base import BaseRule, contributing, pct_of
from app.engine.rules.registry import register

CODE = RuleCode.IDLE_CASH.value
DIMENSION_VALUE = "Cash & liquid"


@register
class IdleCashRule(BaseRule):
    code = CODE
    name = "Idle cash"
    insight_type = InsightType.OPPORTUNITY
    dimension = Dimension.CASH
    required_params = ["idle_cash_amount", "idle_cash_pct"]
    default_priority_weight = DEFAULT_PRIORITY_WEIGHTS[CODE]
    explanation_template = EXPLANATION_TEMPLATES[CODE]
    action_template = ACTION_TEMPLATES[CODE]
    why = WHY_TEMPLATES[CODE]

    def evaluate(
        self, ctx: PortfolioContext, investor: InvestorContext, cfg: ResolvedConfig
    ) -> list[RuleFinding]:
        if self.missing_params(cfg):
            return []

        observed = idle_cash_value(ctx)
        if observed <= ZERO:
            return []

        total = ctx.total_current_value
        amount_threshold = quantise_money(cfg.decimal("idle_cash_amount"))
        pct_threshold = cfg.decimal("idle_cash_pct")
        # A zero-value portfolio has no percentage threshold to speak of, but a
        # rupee threshold still works, so this rule survives README 17's edge case.
        pct_threshold_amount = (
            quantise_money(pct_threshold / Decimal(100) * total) if total > ZERO else ZERO
        )

        breached_amount = observed > amount_threshold
        breached_pct = total > ZERO and observed > pct_threshold_amount
        if not (breached_amount or breached_pct):
            return []

        if pct_threshold_amount > amount_threshold:
            binding_key, binding = "idle_cash_pct", pct_threshold_amount
        else:
            binding_key, binding = "idle_cash_amount", amount_threshold

        affected = observed - binding
        if affected < ZERO:
            affected = ZERO

        holdings = cash_like_holdings(ctx)
        return [
            self.finding(
                dimension_value=DIMENSION_VALUE,
                observed_value=observed,
                observed_unit=ObservedUnit.AMOUNT,
                threshold_value=binding,
                threshold_operator=Operator.GT,
                breach_magnitude=quantise_money(observed - binding),
                affected_amount=affected,
                observed_amount=observed,
                cfg=cfg,
                source_param=binding_key,
                contributing_holdings=contributing(holdings),
                evidence={
                    "cash_balance": ctx.cash_balance,
                    "liquid_holdings_value": quantise_money(observed - ctx.cash_balance),
                    "portfolio_value": total,
                    "idle_cash_amount": amount_threshold,
                    "idle_cash_pct": pct_threshold,
                    "idle_cash_pct_amount": pct_threshold_amount,
                    "binding_threshold": binding_key,
                    "binding_threshold_amount": binding,
                    "breached_amount_threshold": breached_amount,
                    "breached_pct_threshold": breached_pct,
                },
                template_values={
                    "risk_category": str(investor.risk_category).title(),
                    "observed_pct_value": pct_of(observed, total),
                    "threshold_amount_value": binding,
                },
            )
        ]
