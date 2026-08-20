"""Mutual-fund look-through: expand a fund into its underlying sector exposure.

README step 2: "MF -> look-through sector via fund_holdings (if available)". When
a fund has no constituent rows we fall back to the fund's own sector, which for
a diversified scheme is normally ``Unclassified`` -- and ``Unclassified`` is a
data-quality signal, never a concentration insight, so the rules skip it.

This module also owns the pairwise weight-intersection used by ``FUND_OVERLAP``.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from app.engine.contracts import ZERO, FundConstituent, HoldingRow, Money, PortfolioContext
from app.engine.normalisation.taxonomy import UNCLASSIFIED, is_fund_like

__all__ = [
    "constituents_by_fund",
    "underlying_key",
    "fund_weight_map",
    "overlap_pct",
    "sector_exposure",
    "sector_totals",
]


def underlying_key(constituent: FundConstituent) -> str:
    """Stable identity for an underlying: instrument id > ISIN > name."""
    if constituent.underlying_instrument_id is not None:
        return f"id:{constituent.underlying_instrument_id}"
    if constituent.underlying_isin:
        return f"isin:{constituent.underlying_isin.strip().upper()}"
    return f"name:{constituent.underlying_name.strip().lower()}"


def constituents_by_fund(
    constituents: Iterable[FundConstituent],
) -> dict[str, list[FundConstituent]]:
    grouped: dict[str, list[FundConstituent]] = {}
    for constituent in constituents:
        grouped.setdefault(str(constituent.fund_instrument_id), []).append(constituent)
    return grouped


def fund_weight_map(
    constituents: Iterable[FundConstituent], fund_instrument_id: str
) -> dict[str, Decimal]:
    """underlying key -> weight percent inside that one fund."""
    weights: dict[str, Decimal] = {}
    for constituent in constituents:
        if str(constituent.fund_instrument_id) != str(fund_instrument_id):
            continue
        key = underlying_key(constituent)
        weights[key] = weights.get(key, ZERO) + Decimal(str(constituent.weight_pct))
    return weights


def overlap_pct(weights_a: dict[str, Decimal], weights_b: dict[str, Decimal]) -> Decimal:
    """Weight intersection: sum of min(weight_a_i, weight_b_i) over common names."""
    total = ZERO
    for key, weight_a in weights_a.items():
        weight_b = weights_b.get(key)
        if weight_b is None:
            continue
        total += min(weight_a, weight_b)
    return total


def sector_exposure(ctx: PortfolioContext) -> dict[str, list[tuple[HoldingRow, Money]]]:
    """sector -> [(holding, attributed value)], look-through applied to funds.

    A fund with constituents contributes its value split across the underlying
    sectors; anything the constituents do not cover stays with the fund's own
    sector. Direct equities contribute their whole value to their own sector.
    """
    grouped = constituents_by_fund(ctx.fund_constituents)
    exposure: dict[str, list[tuple[HoldingRow, Money]]] = {}

    def add(sector: str, holding: HoldingRow, value: Money) -> None:
        if value <= ZERO:
            return
        exposure.setdefault(sector, []).append((holding, value))

    for holding in ctx.holdings:
        rows = grouped.get(str(holding.instrument.id)) if is_fund_like(
            holding.instrument.instrument_type
        ) else None
        if not rows:
            add(holding.sector, holding, holding.current_value)
            continue

        covered = ZERO
        per_sector: dict[str, Money] = {}
        for constituent in rows:
            weight = Decimal(str(constituent.weight_pct))
            if weight <= ZERO:
                continue
            share = (holding.current_value * weight / Decimal(100)).quantize(Decimal("0.01"))
            sector = (constituent.sector or holding.sector or UNCLASSIFIED).strip() or UNCLASSIFIED
            per_sector[sector] = per_sector.get(sector, ZERO) + share
            covered += share
        for sector, value in per_sector.items():
            add(sector, holding, value)

        residual = holding.current_value - covered
        if residual > ZERO:
            add(holding.sector, holding, residual)

    return exposure


def sector_totals(ctx: PortfolioContext) -> dict[str, Money]:
    return {
        sector: sum((value for _, value in rows), ZERO)
        for sector, rows in sector_exposure(ctx).items()
    }
