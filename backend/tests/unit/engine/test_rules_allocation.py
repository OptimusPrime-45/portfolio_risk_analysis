"""Fire / stay-silent tests for the allocation and cash rules.

ASSET_ALLOCATION_MISMATCH, RISK_PROFILE_MISMATCH, IDLE_CASH.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import (
    AssetClass,
    InsightType,
    InstrumentType,
    ObservedUnit,
    Operator,
    RiskCategory,
    RuleCode,
)
from app.engine.contracts import AllocationBand, ModelPortfolioRef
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


def balanced_moderate_book():
    """55% equity / 35% debt / 10% cash -- inside every moderate band."""
    return prepared_ctx(
        [
            make_fund("Equity Fund", 550000, sub_category="large cap"),
            make_holding(
                "Bond Fund",
                350000,
                instrument_type=InstrumentType.MUTUAL_FUND,
                asset_class=AssetClass.DEBT,
                sub_category="corporate bond",
            ),
            make_liquid_fund("Liquid Fund", 100000),
        ]
    )


# ---------------------------------------------------------------------------
# ASSET_ALLOCATION_MISMATCH
# ---------------------------------------------------------------------------
def test_allocation_silent_inside_the_band():
    assert run(RuleCode.ASSET_ALLOCATION_MISMATCH, balanced_moderate_book()) == []


def test_allocation_silent_inside_the_drift_tolerance():
    """Moderate equity band is 40-65 with 7 pp of drift, so 70% is still quiet."""
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 700000, sub_category="large cap"),
            make_holding(
                "Bond Fund",
                250000,
                instrument_type=InstrumentType.MUTUAL_FUND,
                asset_class=AssetClass.DEBT,
                sub_category="gilt",
            ),
            make_liquid_fund("Liquid Fund", 50000),
        ]
    )
    equity = [
        f
        for f in run(RuleCode.ASSET_ALLOCATION_MISMATCH, ctx)
        if f.dimension_value == "equity"
    ]
    assert equity == []


def test_allocation_fires_beyond_the_drift_tolerance():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 800000, sub_category="large cap"),
            make_liquid_fund("Liquid Fund", 200000),
        ]
    )
    findings = run(RuleCode.ASSET_ALLOCATION_MISMATCH, ctx)
    equity = next(f for f in findings if f.dimension_value == "equity")

    assert equity.observed_value == Decimal("80")
    assert equity.threshold_operator == Operator.OUTSIDE_BAND
    assert equity.threshold_value == Decimal("65")  # nearest band edge, not 65 + 7
    assert equity.breach_magnitude == Decimal("15")
    assert equity.affected_amount == Decimal("150000")
    assert equity.evidence["direction"] == "over"
    assert equity.evidence["tolerance_max_pct"] == Decimal("72")


def test_allocation_fires_when_an_asset_class_is_under_the_band():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 550000, sub_category="large cap"),
            make_holding(
                "Bond Fund",
                350000,
                instrument_type=InstrumentType.MUTUAL_FUND,
                asset_class=AssetClass.DEBT,
                sub_category="gilt",
            ),
            make_liquid_fund("Liquid", 100000),
        ]
    )
    # Alternate is 0-8 for moderate with 7 pp drift, so 0% is inside; debt is fine
    # too. Force a shortfall by looking at a book with no debt at all.
    ctx = prepared_ctx([make_fund("Equity Fund", 1000000, sub_category="large cap")])
    debt = next(
        f for f in run(RuleCode.ASSET_ALLOCATION_MISMATCH, ctx) if f.dimension_value == "debt"
    )

    assert debt.observed_value == Decimal("0")
    assert debt.threshold_value == Decimal("25")
    assert debt.evidence["direction"] == "under"
    assert debt.affected_amount == Decimal("250000")


def test_allocation_prefers_the_investors_assigned_model_portfolio():
    model = ModelPortfolioRef(
        id="model-1",
        name="Capital Preservation",
        risk_category=RiskCategory.CONSERVATIVE,
        version=3,
        bands=(
            AllocationBand(AssetClass.EQUITY, Decimal("5"), Decimal("10"), Decimal("15")),
        ),
    )
    investor = make_investor(model_portfolio=model)
    ctx = prepared_ctx([make_fund("Equity Fund", 1000000, sub_category="large cap")])

    equity = next(
        f
        for f in run(RuleCode.ASSET_ALLOCATION_MISMATCH, ctx, investor)
        if f.dimension_value == "equity"
    )
    assert equity.threshold_value == Decimal("15")
    assert equity.evidence["model_portfolio"] == "Capital Preservation v3"
    assert equity.evidence["model_portfolio_version"] == 3


def test_allocation_excludes_unclassified_from_band_comparison():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 500000, sub_category="large cap"),
            # An unmapped instrument: README 17 says bucket it as Unclassified,
            # never silently as equity, even though the master row claims equity.
            make_fund("Mystery Fund", 500000, sub_category="who knows", is_unmapped=True),
        ]
    )
    assert ctx.weight_of("asset_class", AssetClass.UNCLASSIFIED.value) == Decimal("50")
    assert ctx.data_quality.unmapped_instrument_count == 1

    findings = run(RuleCode.ASSET_ALLOCATION_MISMATCH, ctx)

    assert AssetClass.UNCLASSIFIED.value not in {f.dimension_value for f in findings}
    assert findings[0].evidence["unclassified_excluded_value"] == Decimal("500000")


# ---------------------------------------------------------------------------
# RISK_PROFILE_MISMATCH
# ---------------------------------------------------------------------------
def test_risk_profile_fires_when_equity_is_above_the_band():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 900000, sub_category="large cap"),
            make_liquid_fund("Liquid", 100000),
        ]
    )
    findings = run(RuleCode.RISK_PROFILE_MISMATCH, ctx)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.dimension_value == "equity"
    assert finding.observed_value == Decimal("90")
    assert finding.threshold_value == Decimal("65")  # moderate band max
    assert finding.threshold_operator == Operator.OUTSIDE_BAND
    assert finding.affected_amount == Decimal("250000")
    assert finding.evidence["direction"] == "over"


def test_risk_profile_fires_when_equity_is_below_the_band():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 200000, sub_category="large cap"),
            make_holding(
                "Bond Fund",
                800000,
                instrument_type=InstrumentType.MUTUAL_FUND,
                asset_class=AssetClass.DEBT,
                sub_category="gilt",
            ),
        ]
    )
    finding = run(RuleCode.RISK_PROFILE_MISMATCH, ctx)[0]

    assert finding.observed_value == Decimal("20")
    assert finding.threshold_value == Decimal("40")
    assert finding.evidence["direction"] == "under"
    assert finding.affected_amount == Decimal("200000")


def test_risk_profile_silent_inside_the_band():
    assert run(RuleCode.RISK_PROFILE_MISMATCH, balanced_moderate_book()) == []


def test_risk_profile_band_follows_the_risk_category():
    ctx = prepared_ctx(
        [
            make_fund("Equity Fund", 550000, sub_category="large cap"),
            make_holding(
                "Bond Fund",
                450000,
                instrument_type=InstrumentType.MUTUAL_FUND,
                asset_class=AssetClass.DEBT,
                sub_category="gilt",
            ),
        ]
    )
    # 55% equity: fine for moderate (40-65), too much for conservative (20-35).
    assert run(RuleCode.RISK_PROFILE_MISMATCH, ctx) == []

    conservative = make_investor(risk_category=RiskCategory.CONSERVATIVE)
    finding = run(RuleCode.RISK_PROFILE_MISMATCH, ctx, conservative)[0]
    assert finding.threshold_value == Decimal("35")
    assert finding.affected_amount == Decimal("200000")


# ---------------------------------------------------------------------------
# IDLE_CASH
# ---------------------------------------------------------------------------
def test_idle_cash_fires_on_the_rupee_threshold():
    ctx = prepared_ctx([make_holding("Stock", 9000000)], cash=500000)
    finding = run(RuleCode.IDLE_CASH, ctx)[0]

    assert finding.insight_type == InsightType.OPPORTUNITY
    assert finding.observed_unit == ObservedUnit.AMOUNT
    assert finding.observed_value == Decimal("500000")
    # 8% of ₹95L is ₹7.6L, which is larger, so the pct threshold binds.
    assert finding.evidence["binding_threshold"] == "idle_cash_pct"


def test_idle_cash_fires_on_the_percentage_threshold():
    ctx = prepared_ctx([make_holding("Stock", 700000)], cash=300000)
    finding = run(RuleCode.IDLE_CASH, ctx)[0]

    assert finding.observed_value == Decimal("300000")
    assert finding.evidence["breached_amount_threshold"] is True
    assert finding.evidence["breached_pct_threshold"] is True
    assert finding.threshold_value == Decimal("200000")
    assert finding.affected_amount == Decimal("100000")


def test_idle_cash_silent_when_within_both_thresholds():
    ctx = prepared_ctx([make_holding("Stock", 9850000)], cash=150000)
    assert run(RuleCode.IDLE_CASH, ctx) == []


def test_idle_cash_counts_liquid_funds_as_cash():
    ctx = prepared_ctx(
        [make_holding("Stock", 9000000), make_liquid_fund("Liquid", 900000)], cash=100000
    )
    finding = run(RuleCode.IDLE_CASH, ctx)[0]

    assert finding.observed_value == Decimal("1000000")
    assert finding.evidence["liquid_holdings_value"] == Decimal("900000")


def test_idle_cash_survives_a_zero_value_portfolio():
    """A rupee threshold still works when there is no percentage to compute."""
    ctx = prepared_ctx([], cash=0)
    assert ctx.is_analysable is False
    assert run(RuleCode.IDLE_CASH, ctx) == []


@pytest.mark.parametrize("risk,expected_pct", [(RiskCategory.CONSERVATIVE, Decimal("10")),
                                               (RiskCategory.MODERATE, Decimal("8")),
                                               (RiskCategory.AGGRESSIVE, Decimal("5"))])
def test_idle_cash_pct_threshold_follows_the_risk_category(risk, expected_pct):
    ctx = prepared_ctx([make_holding("Stock", 7000000)], cash=3000000)
    finding = run(RuleCode.IDLE_CASH, ctx, make_investor(risk_category=risk))[0]
    assert finding.evidence["idle_cash_pct"] == expected_pct
