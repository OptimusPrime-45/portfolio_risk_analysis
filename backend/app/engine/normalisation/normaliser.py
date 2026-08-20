"""Raw holdings -> canonical frame (README section 6.1, step 2).

Pure: takes a :class:`PortfolioContext`, returns a *new* one with every derived
field populated and :class:`DataQualityFlags` filled in. The input is never
mutated, which is what lets the what-if simulator re-run the pipeline against a
copy without touching the real snapshot.

No ``datetime.now()``: staleness is measured against ``ctx.as_of_date`` (or an
explicitly supplied ``as_of``).
"""
from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal
from typing import Iterable

from app.core.constants import STALE_PRICE_DAYS, AssetClass
from app.engine.contracts import (
    ZERO,
    DataQualityFlags,
    HoldingRow,
    Money,
    PortfolioContext,
)
from app.engine.normalisation.taxonomy import (
    UNCLASSIFIED,
    is_cash_like,
    resolve_amc,
    resolve_asset_class,
    resolve_sector,
    resolve_sub_category,
)

__all__ = ["normalise", "quantise_money", "quantise_pct", "cash_like_holdings", "idle_cash_value"]

MONEY_EXP = Decimal("0.01")
PCT_EXP = Decimal("0.000001")


def quantise_money(value: Decimal | int | float | str) -> Money:
    return Decimal(str(value)).quantize(MONEY_EXP)


def quantise_pct(value: Decimal | int | float | str) -> Decimal:
    return Decimal(str(value)).quantize(PCT_EXP)


def _dec(value: Decimal | int | float | str | None) -> Decimal:
    if value is None:
        return ZERO
    return value if isinstance(value, Decimal) else Decimal(str(value))


def _dedupe(holdings: Iterable[HoldingRow]) -> tuple[list[HoldingRow], int]:
    """Aggregate duplicate rows for the same instrument + folio (README 17)."""
    merged: dict[tuple[str, str], HoldingRow] = {}
    order: list[tuple[str, str]] = []
    duplicates = 0
    for holding in holdings:
        key = (str(holding.instrument.id), str(holding.folio_number or ""))
        existing = merged.get(key)
        if existing is None:
            merged[key] = holding
            order.append(key)
            continue
        duplicates += 1
        existing.units = _dec(existing.units) + _dec(holding.units)
        existing.current_value = _dec(existing.current_value) + _dec(holding.current_value)
        existing.invested_value = _dec(existing.invested_value) + _dec(holding.invested_value)
        if existing.avg_cost_price is None:
            existing.avg_cost_price = holding.avg_cost_price
        elif holding.avg_cost_price is not None and existing.units > ZERO:
            # Units-weighted average cost across the merged rows.
            existing.avg_cost_price = (
                _dec(existing.invested_value) / existing.units if existing.invested_value else existing.avg_cost_price
            )
        if holding.holding_since and (
            existing.holding_since is None or holding.holding_since < existing.holding_since
        ):
            existing.holding_since = holding.holding_since
    return [merged[key] for key in order], duplicates


def normalise(
    ctx: PortfolioContext,
    *,
    as_of: date | None = None,
    stale_price_days: int = STALE_PRICE_DAYS,
) -> PortfolioContext:
    """Return a deep copy of ``ctx`` with derived fields and data-quality flags set."""
    out = copy.deepcopy(ctx)
    as_of_date = as_of or out.as_of_date

    holdings, duplicates = _dedupe(out.holdings)
    flags = DataQualityFlags(duplicate_rows_aggregated=duplicates)

    total_current = _dec(out.cash_balance)
    total_invested = _dec(out.cash_balance)

    for holding in holdings:
        units = _dec(holding.units)
        price = _dec(holding.current_price)
        avg_cost = holding.avg_cost_price

        # -- values ---------------------------------------------------------
        current_value = _dec(holding.current_value)
        if current_value <= ZERO:
            current_value = units * price
        holding.current_value = quantise_money(current_value)

        invested_value = _dec(holding.invested_value)
        if invested_value <= ZERO and avg_cost is not None:
            invested_value = units * _dec(avg_cost)
        holding.invested_value = quantise_money(invested_value)

        holding.unrealised_gain = (
            quantise_money(holding.current_value - holding.invested_value)
            if holding.invested_value > ZERO
            else ZERO
        )
        # README 17: no cost basis -> no return, and return-based rules skip it.
        if avg_cost is None or holding.invested_value <= ZERO:
            holding.absolute_return_pct = ZERO
            flags.missing_cost_basis_count += 1
        else:
            holding.absolute_return_pct = quantise_pct(
                (holding.current_value - holding.invested_value) / holding.invested_value * 100
            )

        # -- taxonomy -------------------------------------------------------
        instrument = holding.instrument
        asset_class = resolve_asset_class(
            instrument.instrument_type,
            instrument.sub_category,
            override=holding.asset_class_override,
            is_unmapped=instrument.is_unmapped,
            declared=instrument.asset_class,
        )
        holding.asset_class_override = asset_class
        holding.sector_override = resolve_sector(
            instrument.sector, override=holding.sector_override
        )

        # -- data quality ---------------------------------------------------
        if instrument.is_unmapped or asset_class == AssetClass.UNCLASSIFIED.value:
            flags.unmapped_instrument_count += 1
        if holding.price_date is not None and (as_of_date - holding.price_date).days > stale_price_days:
            flags.stale_price_count += 1

        total_current += holding.current_value
        total_invested += holding.invested_value

    out.holdings = holdings
    out.total_current_value = quantise_money(total_current)
    out.total_invested_value = quantise_money(total_invested)
    out.total_unrealised_gain = quantise_money(out.total_current_value - out.total_invested_value)

    # -- weights ------------------------------------------------------------
    if out.total_current_value > ZERO:
        for holding in holdings:
            holding.weight_pct = quantise_pct(
                holding.current_value / out.total_current_value * Decimal(100)
            )
    else:
        for holding in holdings:
            holding.weight_pct = ZERO
        flags.zero_value_portfolio = True

    _record_unclassified(out, flags)
    out.data_quality = flags
    return out


def _record_unclassified(ctx: PortfolioContext, flags: DataQualityFlags) -> None:
    """Unclassified is an absence of data, so it is reported here, not as an insight."""
    total = ctx.total_current_value
    sector_value = ZERO
    amc_value = ZERO
    asset_class_value = ZERO
    count = 0
    for holding in ctx.holdings:
        unclassified_here = False
        if resolve_sector(holding.instrument.sector, override=holding.sector_override) == UNCLASSIFIED:
            sector_value += holding.current_value
            unclassified_here = True
        if resolve_amc(holding.instrument.amc_or_issuer) == UNCLASSIFIED:
            amc_value += holding.current_value
            unclassified_here = True
        if holding.asset_class == AssetClass.UNCLASSIFIED.value:
            asset_class_value += holding.current_value
            unclassified_here = True
        if unclassified_here:
            count += 1

    flags.unclassified_holdings_count = count
    flags.unclassified_sector_value = quantise_money(sector_value)
    flags.unclassified_amc_value = quantise_money(amc_value)
    flags.unclassified_asset_class_value = quantise_money(asset_class_value)
    if total > ZERO:
        flags.unclassified_sector_pct = quantise_pct(sector_value / total * 100)
        flags.unclassified_amc_pct = quantise_pct(amc_value / total * 100)
        flags.unclassified_asset_class_pct = quantise_pct(asset_class_value / total * 100)


# ---------------------------------------------------------------------------
# Cash helpers shared by IDLE_CASH and the aggregator
# ---------------------------------------------------------------------------
def cash_like_holdings(ctx: PortfolioContext) -> list[HoldingRow]:
    """Holdings that behave like cash: cash rows and liquid/overnight schemes."""
    return [
        h
        for h in ctx.holdings
        if is_cash_like(h.asset_class, h.instrument.sub_category)
    ]


def idle_cash_value(ctx: PortfolioContext) -> Money:
    """``cash_balance`` plus every cash-equivalent holding (README rule 4)."""
    total = _dec(ctx.cash_balance)
    for holding in cash_like_holdings(ctx):
        total += holding.current_value
    return quantise_money(total)


def sub_category_label(holding: HoldingRow) -> str:
    return resolve_sub_category(holding.instrument.sub_category)
