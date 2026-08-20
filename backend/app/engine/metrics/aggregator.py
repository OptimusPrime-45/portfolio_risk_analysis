"""Metric build (README section 6.1, step 3).

Produces one :class:`MetricSlice` per dimension value across the five dimensions
in :class:`~app.core.constants.MetricDimension`. The denominator is always
``ctx.total_current_value`` -- the *whole* portfolio including the cash balance --
so a 42% sector weight means 42% of what the client actually owns, never 42% of
some renormalised classified subset.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import AssetClass, MetricDimension
from app.engine.contracts import ZERO, MetricSlice, Money, PortfolioContext
from app.engine.normalisation.lookthrough import sector_exposure
from app.engine.normalisation.normaliser import quantise_money, quantise_pct
from app.engine.normalisation.taxonomy import resolve_amc, resolve_sub_category

__all__ = ["build_metrics", "flatten", "attach_metrics"]

_CASH_LABEL = "Cash balance"


class _Bucket:
    __slots__ = ("current", "invested", "count")

    def __init__(self) -> None:
        self.current: Money = ZERO
        self.invested: Money = ZERO
        self.count: int = 0

    def add(self, current: Money, invested: Money, *, count: int = 1) -> None:
        self.current += current
        self.invested += invested
        self.count += count


def _to_slices(
    dimension_type: str, buckets: dict[str, _Bucket], total: Money
) -> dict[str, MetricSlice]:
    out: dict[str, MetricSlice] = {}
    for value, bucket in buckets.items():
        weight = (
            quantise_pct(bucket.current / total * Decimal(100)) if total > ZERO else ZERO
        )
        out[value] = MetricSlice(
            dimension_type=dimension_type,
            dimension_value=value,
            invested_value=quantise_money(bucket.invested),
            current_value=quantise_money(bucket.current),
            weight_pct=weight,
            holdings_count=bucket.count,
        )
    # Deterministic order: heaviest slice first, then name.
    return dict(
        sorted(out.items(), key=lambda kv: (-kv[1].current_value, kv[0]))
    )


def build_metrics(ctx: PortfolioContext) -> dict[str, dict[str, MetricSlice]]:
    """dimension_type -> dimension_value -> slice."""
    total = ctx.total_current_value
    asset_class: dict[str, _Bucket] = {}
    sector: dict[str, _Bucket] = {}
    instrument: dict[str, _Bucket] = {}
    sub_category: dict[str, _Bucket] = {}
    amc: dict[str, _Bucket] = {}

    for holding in ctx.holdings:
        asset_class.setdefault(holding.asset_class, _Bucket()).add(
            holding.current_value, holding.invested_value
        )
        instrument.setdefault(holding.instrument.name, _Bucket()).add(
            holding.current_value, holding.invested_value
        )
        sub_category.setdefault(
            resolve_sub_category(holding.instrument.sub_category), _Bucket()
        ).add(holding.current_value, holding.invested_value)
        amc.setdefault(resolve_amc(holding.instrument.amc_or_issuer), _Bucket()).add(
            holding.current_value, holding.invested_value
        )

    # Sector uses look-through so a fund's underlying exposure is counted where
    # it really sits; a holding can therefore appear in several sector buckets.
    for sector_name, rows in sector_exposure(ctx).items():
        bucket = sector.setdefault(sector_name, _Bucket())
        for _holding, value in rows:
            bucket.add(value, ZERO)

    # The uninvested cash balance is part of the portfolio, so it belongs in the
    # cash asset class (and shows up as its own instrument row for the UI).
    if ctx.cash_balance > ZERO:
        asset_class.setdefault(AssetClass.CASH.value, _Bucket()).add(
            ctx.cash_balance, ctx.cash_balance
        )
        instrument.setdefault(_CASH_LABEL, _Bucket()).add(ctx.cash_balance, ctx.cash_balance)
        sub_category.setdefault("Cash", _Bucket()).add(ctx.cash_balance, ctx.cash_balance)

    return {
        MetricDimension.ASSET_CLASS.value: _to_slices(
            MetricDimension.ASSET_CLASS.value, asset_class, total
        ),
        MetricDimension.SECTOR.value: _to_slices(MetricDimension.SECTOR.value, sector, total),
        MetricDimension.INSTRUMENT.value: _to_slices(
            MetricDimension.INSTRUMENT.value, instrument, total
        ),
        MetricDimension.SUB_CATEGORY.value: _to_slices(
            MetricDimension.SUB_CATEGORY.value, sub_category, total
        ),
        MetricDimension.AMC.value: _to_slices(MetricDimension.AMC.value, amc, total),
    }


def flatten(metrics: dict[str, dict[str, MetricSlice]]) -> list[MetricSlice]:
    """Flat, deterministically ordered list ready for ``portfolio_metrics``."""
    out: list[MetricSlice] = []
    for dimension_type in (
        MetricDimension.ASSET_CLASS.value,
        MetricDimension.SECTOR.value,
        MetricDimension.INSTRUMENT.value,
        MetricDimension.SUB_CATEGORY.value,
        MetricDimension.AMC.value,
    ):
        out.extend(metrics.get(dimension_type, {}).values())
    return out


def attach_metrics(ctx: PortfolioContext) -> dict[str, dict[str, MetricSlice]]:
    """Build metrics and write them onto ``ctx.metrics`` (README step 3)."""
    metrics = build_metrics(ctx)
    ctx.metrics = metrics
    return metrics
