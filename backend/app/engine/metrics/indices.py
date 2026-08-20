"""Concentration indices: Herfindahl-Hirschman and effective holdings count."""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from app.engine.contracts import ZERO, PortfolioContext

__all__ = ["hhi", "effective_holdings", "hhi_for_dimension", "effective_holdings_for_dimension"]

_HHI_EXP = Decimal("0.00000001")
_COUNT_EXP = Decimal("0.0001")


def hhi(weights_pct: Iterable[Decimal | int | float | str]) -> Decimal:
    """Herfindahl index over percentage weights, expressed on a 0..1 scale.

    Ten equal 10% positions -> 0.10; one 100% position -> 1.0.
    """
    total = ZERO
    for raw in weights_pct:
        share = Decimal(str(raw)) / Decimal(100)
        if share <= ZERO:
            continue
        total += share * share
    return total.quantize(_HHI_EXP)


def effective_holdings(hhi_value: Decimal) -> Decimal:
    """1 / HHI -- the number of equal-sized positions the book really behaves like."""
    value = Decimal(str(hhi_value))
    if value <= ZERO:
        return ZERO
    return (Decimal(1) / value).quantize(_COUNT_EXP)


def hhi_for_dimension(ctx: PortfolioContext, dimension_type: str = "instrument") -> Decimal:
    slices = ctx.slices(dimension_type)
    if not slices:
        return ZERO
    return hhi(s.weight_pct for s in slices.values())


def effective_holdings_for_dimension(
    ctx: PortfolioContext, dimension_type: str = "instrument"
) -> Decimal:
    return effective_holdings(hhi_for_dimension(ctx, dimension_type))
