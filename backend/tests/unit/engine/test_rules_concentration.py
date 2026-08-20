"""Fire / stay-silent tests for the concentration rules.

SINGLE_STOCK_CONCENTRATION, SECTOR_CONCENTRATION, AMC_CONCENTRATION,
LOW_DIVERSIFICATION.
"""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import ObservedUnit, Operator, RiskCategory, RuleCode
from app.engine.rules import get_rule

from .conftest import (
    build_config,
    cfg_for,
    make_fund,
    make_holding,
    make_investor,
    make_liquid_fund,
    prepared_ctx,
)


def run(code, ctx, investor=None, **config_kwargs):
    investor = investor or make_investor()
    config = build_config(investor, **config_kwargs)
    return get_rule(str(code)).evaluate(ctx, investor, cfg_for(config, code))


# ---------------------------------------------------------------------------
# SINGLE_STOCK_CONCENTRATION
# ---------------------------------------------------------------------------
def test_single_stock_fires_above_the_limit():
    ctx = prepared_ctx(
        [make_holding("Reliance", 400000), make_holding("Infosys", 600000)]
    )
    findings = run(RuleCode.SINGLE_STOCK_CONCENTRATION, ctx)

    assert {f.dimension_value for f in findings} == {"Reliance", "Infosys"}
    infosys = next(f for f in findings if f.dimension_value == "Infosys")
    assert infosys.observed_value == Decimal("60")
    assert infosys.observed_unit == ObservedUnit.PCT
    assert infosys.threshold_operator == Operator.GT
    assert infosys.affected_amount == Decimal("450000")  # (60 - 15)% of ₹10L


def test_single_stock_silent_when_every_position_is_within_the_limit():
    holdings = [make_holding(f"Stock {i}", 100000) for i in range(10)]
    assert run(RuleCode.SINGLE_STOCK_CONCENTRATION, prepared_ctx(holdings)) == []


def test_single_stock_ignores_diversified_funds_and_cash():
    ctx = prepared_ctx(
        [make_fund("Flexi Cap Fund", 700000), make_liquid_fund("Liquid Fund", 300000)]
    )
    assert run(RuleCode.SINGLE_STOCK_CONCENTRATION, ctx) == []


def test_single_stock_respects_the_risk_category_threshold():
    ctx = prepared_ctx([make_holding("Reliance", 180000), make_holding("Infosys", 820000)])
    conservative = make_investor(risk_category=RiskCategory.CONSERVATIVE)

    findings = run(RuleCode.SINGLE_STOCK_CONCENTRATION, ctx, conservative)
    reliance = next(f for f in findings if f.dimension_value == "Reliance")

    assert reliance.threshold_value == Decimal("10")  # conservative, not 15
    assert reliance.threshold_source_scope == "risk_category:conservative"


# ---------------------------------------------------------------------------
# SECTOR_CONCENTRATION
# ---------------------------------------------------------------------------
def test_sector_fires_once_per_breaching_sector():
    ctx = prepared_ctx(
        [
            make_holding("HDFC Bank", 400000, sector="Financial services"),
            make_holding("Infosys", 350000, sector="Information Technology"),
            make_holding("Reliance", 250000, sector="Energy"),
        ]
    )
    findings = run(RuleCode.SECTOR_CONCENTRATION, ctx)

    assert [f.dimension_value for f in findings] == [
        "Financial services",
        "Information Technology",
    ]


def test_sector_silent_when_spread_below_the_limit():
    ctx = prepared_ctx(
        [
            make_holding("A", 250000, sector="Financial services"),
            make_holding("B", 250000, sector="Information Technology"),
            make_holding("C", 250000, sector="Energy"),
            make_holding("D", 250000, sector="Healthcare"),
        ]
    )
    assert run(RuleCode.SECTOR_CONCENTRATION, ctx) == []


def test_sector_skips_unclassified_but_still_fires_on_a_real_sector():
    """Coordinator guardrail: an absence of sector data is not a concentration."""
    ctx = prepared_ctx(
        [
            make_fund("Mystery Fund A", 400000),
            make_fund("Mystery Fund B", 200000),
            make_holding("HDFC Bank", 400000, sector="Financial services"),
        ]
    )
    assert ctx.weight_of("sector", "Unclassified") == Decimal("60")
    assert ctx.weight_of("sector", "Financial services") == Decimal("40")

    findings = run(RuleCode.SECTOR_CONCENTRATION, ctx)

    assert [f.dimension_value for f in findings] == ["Financial services"]
    assert ctx.data_quality.unclassified_sector_pct == Decimal("60")


def test_sector_uses_look_through_exposure():
    fund = make_fund("Banking Fund", 600000, sub_category="sectoral")
    from .conftest import make_constituent, make_ctx
    from app.engine.pipeline import prepare_context

    ctx = prepare_context(
        make_ctx(
            [fund, make_holding("Infosys", 400000, sector="Information Technology")],
            constituents=[make_constituent(fund, "HDFC Bank", 100, sector="Financial services")],
        )
    )
    findings = run(RuleCode.SECTOR_CONCENTRATION, ctx)
    financial = next(f for f in findings if f.dimension_value == "Financial services")

    assert financial.observed_value == Decimal("60")
    assert financial.evidence["look_through_applied"] is True
    assert [c.name for c in financial.contributing_holdings] == ["Banking Fund"]


# ---------------------------------------------------------------------------
# AMC_CONCENTRATION
# ---------------------------------------------------------------------------
def test_amc_fires_above_the_fund_house_limit():
    ctx = prepared_ctx(
        [
            make_fund("HDFC Flexi Cap", 300000, amc="HDFC AMC"),
            make_fund("HDFC Mid Cap", 300000, amc="HDFC AMC"),
            make_fund("Axis Bluechip", 250000, amc="Axis AMC"),
            make_fund("SBI Small Cap", 150000, amc="SBI AMC"),
        ]
    )
    findings = run(RuleCode.AMC_CONCENTRATION, ctx)

    assert len(findings) == 1
    assert findings[0].dimension_value == "HDFC AMC"
    assert findings[0].observed_value == Decimal("60")
    assert findings[0].affected_amount == Decimal("250000")  # (60 - 35)% of ₹10L
    assert findings[0].evidence["dimension_type"] == "amc"


def test_amc_silent_when_spread_across_houses():
    ctx = prepared_ctx(
        [
            make_fund("A", 300000, amc="HDFC AMC"),
            make_fund("B", 350000, amc="Axis AMC"),
            make_fund("C", 350000, amc="SBI AMC"),
        ]
    )
    assert run(RuleCode.AMC_CONCENTRATION, ctx) == []


def test_amc_skips_the_unclassified_bucket():
    """Direct equities have no AMC; that bucket must never raise an insight."""
    ctx = prepared_ctx(
        [
            make_holding("Reliance", 500000),
            make_holding("Infosys", 200000),
            make_fund("HDFC Flexi Cap", 300000, amc="HDFC AMC"),
        ]
    )
    assert ctx.weight_of("amc", "Unclassified") == Decimal("70")
    assert run(RuleCode.AMC_CONCENTRATION, ctx) == []
    assert ctx.data_quality.unclassified_amc_pct == Decimal("70")


# ---------------------------------------------------------------------------
# LOW_DIVERSIFICATION
# ---------------------------------------------------------------------------
def test_low_diversification_fires_below_min_holdings():
    ctx = prepared_ctx([make_holding(f"Stock {i}", 250000) for i in range(4)])
    findings = run(RuleCode.LOW_DIVERSIFICATION, ctx)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.observed_value == Decimal("4")
    assert finding.threshold_value == Decimal("10")
    assert finding.threshold_operator == Operator.LT
    assert finding.observed_unit == ObservedUnit.COUNT
    assert finding.affected_amount == Decimal("1000000")
    assert finding.evidence["effective_holdings"] == Decimal("4")
    assert finding.evidence["breached_min_holdings"] is True


def test_low_diversification_fires_on_hhi_even_with_enough_names():
    """Twelve holdings, but one is 89% of the book -- effectively one position."""
    holdings = [make_holding("Whale", 890000)] + [
        make_holding(f"Minnow {i}", 10000) for i in range(11)
    ]
    ctx = prepared_ctx(holdings)
    findings = run(RuleCode.LOW_DIVERSIFICATION, ctx)

    assert len(findings) == 1
    assert findings[0].evidence["breached_min_holdings"] is False
    assert findings[0].evidence["breached_max_hhi"] is True
    assert findings[0].threshold_operator == Operator.GT
    assert findings[0].evidence["effective_holdings"] < Decimal("2")


def test_low_diversification_silent_on_a_well_spread_book():
    ctx = prepared_ctx([make_holding(f"Stock {i}", 100000) for i in range(12)])
    assert run(RuleCode.LOW_DIVERSIFICATION, ctx) == []


def test_low_diversification_ignores_cash_positions():
    holdings = [make_holding(f"Stock {i}", 100000) for i in range(12)]
    holdings.append(make_liquid_fund("Liquid", 500000))
    assert run(RuleCode.LOW_DIVERSIFICATION, prepared_ctx(holdings)) == []
