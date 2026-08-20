"""The plug-in contract every rule implements (README section 7.1).

Adding a rule is adding one file: subclass :class:`BaseRule`, decorate it with
``@register`` and drop it in ``app/engine/rules/``. The package's ``__init__``
imports every module in the directory, so registration happens on import.

Rules are pure functions of ``(PortfolioContext, InvestorContext, ResolvedConfig)``.
They must not read the clock, the database or the filesystem -- dates come from
``ctx.as_of_date``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal
from typing import Any, Iterable, Sequence

from app.core.constants import Dimension, InsightType, Operator, ObservedUnit
from app.engine.contracts import (
    ZERO,
    ContributingHolding,
    HoldingRow,
    InvestorContext,
    Money,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
)
from app.engine.normalisation.normaliser import quantise_money, quantise_pct
from app.engine.normalisation.taxonomy import UNCLASSIFIED

__all__ = [
    "BaseRule",
    "UNCLASSIFIED",
    "contributing",
    "excess_amount",
    "pct_of",
    "is_unclassified",
]


def is_unclassified(dimension_value: str | None) -> bool:
    """``Unclassified`` is an absence of data, never a concentration finding.

    Mutual funds have no sector of their own and direct equities have no AMC, so
    both land here. On a realistic book that bucket can outweigh the genuine
    concentration the advisor needs to see, which is why every dimension-iterating
    rule skips it and the size of the bucket is reported through
    :class:`~app.engine.contracts.DataQualityFlags` instead.
    """
    if dimension_value is None:
        return True
    return dimension_value.strip().lower() in {"unclassified", "unknown", ""}


def pct_of(amount: Money, total: Money) -> Decimal:
    if total <= ZERO:
        return ZERO
    return quantise_pct(Decimal(str(amount)) / Decimal(str(total)) * Decimal(100))


def excess_amount(observed_pct: Decimal, threshold_pct: Decimal, portfolio_value: Money) -> Money:
    """``(observed - threshold) / 100 * portfolio_value``, floored at zero."""
    delta = Decimal(str(observed_pct)) - Decimal(str(threshold_pct))
    if delta <= ZERO:
        return ZERO
    return quantise_money(delta / Decimal(100) * Decimal(str(portfolio_value)))


def contributing(
    holdings: Iterable[HoldingRow],
    *,
    values: dict[str, Money] | None = None,
    limit: int | None = None,
) -> list[ContributingHolding]:
    """Contributing holdings, largest first (README 7.4 evidence block).

    ``values`` optionally overrides the attributed amount per holding id, which
    is how a look-through sector finding attributes only the slice of a fund
    that actually sits in that sector.
    """
    rows: list[ContributingHolding] = []
    for holding in holdings:
        value = (
            values.get(str(holding.id), holding.current_value)
            if values is not None
            else holding.current_value
        )
        if value <= ZERO:
            continue
        rows.append(
            ContributingHolding(
                holding_id=holding.id,
                name=holding.instrument.name,
                value=quantise_money(value),
                weight_pct=holding.weight_pct,
            )
        )
    rows.sort(key=lambda c: (-c.value, str(c.name)))
    return rows[:limit] if limit else rows


class BaseRule(ABC):
    """One portfolio rule."""

    code: str = ""
    name: str = ""
    insight_type: InsightType = InsightType.RISK
    dimension: Dimension = Dimension.PORTFOLIO
    required_params: list[str] = []
    default_priority_weight: int = 5
    explanation_template: str = ""
    action_template: str = ""
    #: Short "why" line stored in the evidence payload.
    why: str = ""

    # -- contract ----------------------------------------------------------
    @abstractmethod
    def evaluate(
        self,
        ctx: PortfolioContext,
        investor: InvestorContext,
        cfg: ResolvedConfig,
    ) -> list[RuleFinding]:
        """Return 0..N findings. Must never raise for ordinary data shapes."""

    # -- helpers shared by concrete rules ----------------------------------
    def missing_params(self, cfg: ResolvedConfig) -> list[str]:
        return [key for key in self.required_params if cfg.get(key) is None]

    def finding(
        self,
        *,
        dimension_value: str,
        observed_value: Decimal,
        observed_unit: ObservedUnit,
        threshold_value: Decimal,
        threshold_operator: Operator,
        breach_magnitude: Decimal,
        affected_amount: Money,
        cfg: ResolvedConfig,
        source_param: str,
        title: str = "",
        observed_amount: Money = ZERO,
        contributing_holdings: Sequence[ContributingHolding] = (),
        evidence: dict[str, Any] | None = None,
        template_values: dict[str, Any] | None = None,
        dimension: Dimension | None = None,
        insight_type: InsightType | None = None,
    ) -> RuleFinding:
        """Assemble a fully populated finding, including the threshold's scope."""
        return RuleFinding(
            rule_code=self.code,
            insight_type=insight_type or self.insight_type,
            dimension=dimension or self.dimension,
            dimension_value=dimension_value,
            observed_value=Decimal(str(observed_value)),
            observed_unit=observed_unit,
            threshold_value=Decimal(str(threshold_value)),
            threshold_operator=threshold_operator,
            breach_magnitude=Decimal(str(breach_magnitude)),
            affected_amount=quantise_money(affected_amount),
            title=title or self.name,
            observed_amount=quantise_money(observed_amount),
            threshold_source_scope=cfg.source_of(source_param),
            contributing_holdings=list(contributing_holdings),
            evidence=dict(evidence or {}),
            template_values=dict(template_values or {}),
        )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<{type(self).__name__} {self.code}>"
