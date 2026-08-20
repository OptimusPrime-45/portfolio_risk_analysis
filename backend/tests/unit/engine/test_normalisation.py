"""Normalisation, taxonomy, look-through, metrics and concentration indices."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.constants import AssetClass, InstrumentType
from app.engine.metrics.indices import effective_holdings, hhi
from app.engine.normalisation.lookthrough import (
    fund_weight_map,
    overlap_pct,
    sector_totals,
)
from app.engine.normalisation.normaliser import idle_cash_value, normalise
from app.engine.normalisation.taxonomy import (
    UNCLASSIFIED,
    is_cash_like,
    resolve_asset_class,
    resolve_sub_category,
)
from app.engine.pipeline import prepare_context

from .conftest import (
    make_constituent,
    make_ctx,
    make_fund,
    make_holding,
    make_holding_without_cost,
    make_instrument,
    make_liquid_fund,
    prepared_ctx,
)


# ---------------------------------------------------------------------------
# Taxonomy
# ---------------------------------------------------------------------------
def test_instrument_type_maps_to_asset_class():
    assert resolve_asset_class(InstrumentType.EQUITY, None) == "equity"
    assert resolve_asset_class(InstrumentType.BOND, None) == "debt"
    assert resolve_asset_class(InstrumentType.FD, None) == "debt"
    assert resolve_asset_class(InstrumentType.CASH, None) == "cash"


def test_sub_category_beats_instrument_type_for_funds():
    assert resolve_asset_class(InstrumentType.MUTUAL_FUND, "large cap") == "equity"
    assert resolve_asset_class(InstrumentType.MUTUAL_FUND, "gilt") == "debt"
    assert resolve_asset_class(InstrumentType.MUTUAL_FUND, "liquid") == "cash"
    assert resolve_asset_class(InstrumentType.MUTUAL_FUND, "aggressive hybrid") == "hybrid"


def test_unmapped_instrument_never_becomes_equity():
    """README 17: bucket as Unclassified, never silently as equity."""
    resolved = resolve_asset_class(
        InstrumentType.MUTUAL_FUND, "something we have never seen", is_unmapped=True
    )
    assert resolved == AssetClass.UNCLASSIFIED.value


def test_unknown_fund_sub_category_falls_back_to_unclassified():
    assert resolve_asset_class(InstrumentType.MUTUAL_FUND, "mystery scheme") == "unclassified"


def test_sub_category_aliases_are_canonicalised():
    assert resolve_sub_category("largecap") == "Large Cap"
    assert resolve_sub_category("tax saver") == "ELSS"
    assert resolve_sub_category(None) == UNCLASSIFIED


def test_cash_like_covers_liquid_schemes():
    assert is_cash_like("cash", None) is True
    assert is_cash_like("debt", "liquid") is True
    assert is_cash_like("equity", "large cap") is False


# ---------------------------------------------------------------------------
# Normaliser
# ---------------------------------------------------------------------------
def test_derived_values_and_weights():
    ctx = prepared_ctx(
        [
            make_holding("A", 600000, price=100, avg_cost_price=80),
            make_holding("B", 400000, price=50, avg_cost_price=50),
        ]
    )
    a, b = ctx.holdings

    assert ctx.total_current_value == Decimal("1000000")
    assert a.weight_pct == Decimal("60")
    assert b.weight_pct == Decimal("40")
    assert a.invested_value == Decimal("480000")
    assert a.unrealised_gain == Decimal("120000")
    assert a.absolute_return_pct == Decimal("25")
    assert b.absolute_return_pct == Decimal("0")


def test_cash_balance_counts_towards_portfolio_value():
    ctx = prepared_ctx([make_holding("A", 900000)], cash=100000)

    assert ctx.total_current_value == Decimal("1000000")
    assert ctx.holdings[0].weight_pct == Decimal("90")
    assert ctx.weight_of("asset_class", AssetClass.CASH.value) == Decimal("10")


def test_missing_cost_basis_is_flagged_and_return_is_zero():
    ctx = prepared_ctx([make_holding_without_cost("A", 500000)])

    assert ctx.data_quality.missing_cost_basis_count == 1
    assert ctx.holdings[0].absolute_return_pct == Decimal("0")
    assert ctx.holdings[0].unrealised_gain == Decimal("0")


def test_duplicate_rows_are_aggregated_not_double_counted():
    """README 17: duplicate ISIN rows in one file aggregate units."""
    instrument = make_instrument("HDFC Bank", sector="Financial services")
    ctx = prepared_ctx(
        [
            make_holding("HDFC Bank", 300000, instrument=instrument, holding_id="h1"),
            make_holding("HDFC Bank", 200000, instrument=instrument, holding_id="h2"),
        ]
    )

    assert len(ctx.holdings) == 1
    assert ctx.holdings[0].current_value == Decimal("500000")
    assert ctx.total_current_value == Decimal("500000")
    assert ctx.data_quality.duplicate_rows_aggregated == 1


def test_distinct_folios_stay_separate():
    instrument = make_instrument("Axis Bluechip", sub_category="large cap")
    ctx = prepared_ctx(
        [
            make_holding("Axis Bluechip", 100000, instrument=instrument, folio_number="F1", holding_id="h1"),
            make_holding("Axis Bluechip", 100000, instrument=instrument, folio_number="F2", holding_id="h2"),
        ]
    )
    assert len(ctx.holdings) == 2
    assert ctx.data_quality.duplicate_rows_aggregated == 0


def test_stale_prices_are_counted_against_as_of_date_not_the_clock():
    ctx = prepared_ctx(
        [
            make_holding("Fresh", 100000, price_date=date(2026, 8, 19)),
            make_holding("Stale", 100000, price_date=date(2026, 7, 1)),
        ]
    )
    assert ctx.data_quality.stale_price_count == 1


def test_normalise_never_mutates_the_input():
    raw = make_ctx([make_holding("A", 100000)])
    out = normalise(raw)

    assert raw.total_current_value == Decimal("0")
    assert raw.holdings[0].weight_pct == Decimal("0")
    assert out.total_current_value == Decimal("100000")
    assert out.holdings[0].weight_pct == Decimal("100")


def test_zero_value_portfolio_is_flagged_and_not_analysable():
    ctx = prepared_ctx([make_holding("A", 0, price=100)])

    assert ctx.is_analysable is False
    assert ctx.data_quality.zero_value_portfolio is True


def test_idle_cash_value_is_cash_plus_liquid():
    ctx = prepared_ctx(
        [make_holding("A", 800000), make_liquid_fund("SBI Liquid", 220000)], cash=200000
    )
    assert idle_cash_value(ctx) == Decimal("420000")


# ---------------------------------------------------------------------------
# Look-through
# ---------------------------------------------------------------------------
def test_fund_expands_into_underlying_sectors():
    fund = make_fund("Bluechip Fund", 1000000, sub_category="large cap")
    ctx = prepare_context(
        make_ctx(
            [fund],
            constituents=[
                make_constituent(fund, "HDFC Bank", 40, sector="Financial services"),
                make_constituent(fund, "Infosys", 35, sector="Information Technology"),
                make_constituent(fund, "Reliance", 25, sector="Energy"),
            ],
        )
    )
    totals = sector_totals(ctx)

    assert totals["Financial services"] == Decimal("400000")
    assert totals["Information Technology"] == Decimal("350000")
    assert totals["Energy"] == Decimal("250000")
    assert ctx.weight_of("sector", "Financial services") == Decimal("40")


def test_uncovered_fund_weight_stays_with_the_fund_sector():
    fund = make_fund("Partial Fund", 1000000)
    ctx = prepare_context(
        make_ctx([fund], constituents=[make_constituent(fund, "HDFC Bank", 60, sector="Financial services")])
    )
    totals = sector_totals(ctx)

    assert totals["Financial services"] == Decimal("600000")
    assert totals[UNCLASSIFIED] == Decimal("400000")


def test_overlap_pct_is_the_weight_intersection():
    fund_a = make_fund("Fund A", 100000)
    fund_b = make_fund("Fund B", 100000)
    constituents = [
        make_constituent(fund_a, "HDFC Bank", 30),
        make_constituent(fund_a, "Infosys", 20),
        make_constituent(fund_a, "Reliance", 10),
        make_constituent(fund_b, "HDFC Bank", 25),
        make_constituent(fund_b, "Infosys", 25),
        make_constituent(fund_b, "TCS", 10),
    ]
    map_a = fund_weight_map(constituents, fund_a.instrument.id)
    map_b = fund_weight_map(constituents, fund_b.instrument.id)

    # min(30,25) + min(20,25) = 45; Reliance and TCS are not shared.
    assert overlap_pct(map_a, map_b) == Decimal("45")


# ---------------------------------------------------------------------------
# Metrics and indices
# ---------------------------------------------------------------------------
def test_metrics_cover_all_five_dimensions():
    ctx = prepared_ctx(
        [make_holding("HDFC Bank", 500000, sector="Financial services", amc="HDFC")],
        cash=500000,
    )
    assert set(ctx.metrics) == {"asset_class", "sector", "instrument", "sub_category", "amc"}
    assert ctx.weight_of("amc", "HDFC") == Decimal("50")
    assert ctx.value_of("instrument", "HDFC Bank") == Decimal("500000")


def test_hhi_and_effective_holdings():
    assert hhi([25, 25, 25, 25]) == Decimal("0.25")
    assert effective_holdings(Decimal("0.25")) == Decimal("4")
    assert hhi([100]) == Decimal("1")
    assert effective_holdings(Decimal("1")) == Decimal("1")
    assert effective_holdings(Decimal("0")) == Decimal("0")


def test_unclassified_shares_are_recorded_as_data_quality():
    ctx = prepared_ctx(
        [
            make_holding("HDFC Bank", 400000, sector="Financial services", amc="HDFC"),
            make_fund("Mystery Fund", 600000),
        ]
    )
    flags = ctx.data_quality

    assert flags.unclassified_sector_value == Decimal("600000")
    assert flags.unclassified_sector_pct == Decimal("60")
    # HDFC Bank carries an issuer; the fund in this fixture does not.
    assert flags.unclassified_amc_pct == Decimal("60")
    assert flags.unclassified_holdings_count == 1
    assert "unclassified_sector_pct" in flags.as_dict()
