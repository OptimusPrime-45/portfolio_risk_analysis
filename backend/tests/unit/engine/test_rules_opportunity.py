"""Fire / stay-silent tests for the opportunity and overlap rules.

FUND_OVERLAP, UNDERPERFORMING_HOLDING, SMALL_HOLDING_CLUTTER.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.core.constants import Dimension, InsightType, ObservedUnit, Operator, RuleCode
from app.engine.pipeline import prepare_context
from app.engine.rules import get_rule

from .conftest import (
    AS_OF,
    build_config,
    cfg_for,
    make_constituent,
    make_ctx,
    make_fund,
    make_holding,
    make_holding_without_cost,
    make_investor,
    prepared_ctx,
)


def run(code, ctx, investor=None, **config_kwargs):
    investor = investor or make_investor()
    config = build_config(investor, **config_kwargs)
    return get_rule(str(code)).evaluate(ctx, investor, cfg_for(config, code))


# ---------------------------------------------------------------------------
# FUND_OVERLAP
# ---------------------------------------------------------------------------
def overlap_ctx(shared_weight: int, *, value_a=600000, value_b=400000):
    fund_a = make_fund("Alpha Bluechip Fund", value_a, sub_category="large cap")
    fund_b = make_fund("Beta Bluechip Fund", value_b, sub_category="large cap")
    constituents = [
        make_constituent(fund_a, "HDFC Bank", shared_weight, sector="Financial services"),
        make_constituent(fund_a, "Unique A", 100 - shared_weight, sector="Energy"),
        make_constituent(fund_b, "HDFC Bank", shared_weight, sector="Financial services"),
        make_constituent(fund_b, "Unique B", 100 - shared_weight, sector="Healthcare"),
    ]
    return prepare_context(make_ctx([fund_a, fund_b], constituents=constituents))


def test_fund_overlap_fires_above_the_limit():
    ctx = overlap_ctx(60)
    findings = run(RuleCode.FUND_OVERLAP, ctx)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.dimension == Dimension.FUND_PAIR
    assert finding.dimension_value == "Alpha Bluechip Fund | Beta Bluechip Fund"
    assert finding.observed_value == Decimal("60")
    assert finding.threshold_value == Decimal("35")  # moderate
    assert finding.breach_magnitude == Decimal("25")
    # 60% of the smaller fund (₹4L) is the duplicated corpus.
    assert finding.affected_amount == Decimal("240000")
    assert finding.evidence["shared_underlyings"] == ["HDFC Bank"]


def test_fund_overlap_silent_below_the_limit():
    assert run(RuleCode.FUND_OVERLAP, overlap_ctx(20)) == []


def test_fund_overlap_silent_without_look_through_data():
    ctx = prepared_ctx([make_fund("Alpha", 600000), make_fund("Beta", 400000)])
    assert run(RuleCode.FUND_OVERLAP, ctx) == []


def test_fund_overlap_needs_two_funds():
    fund = make_fund("Solo Fund", 1000000)
    ctx = prepare_context(
        make_ctx([fund], constituents=[make_constituent(fund, "HDFC Bank", 100)])
    )
    assert run(RuleCode.FUND_OVERLAP, ctx) == []


def test_fund_overlap_pair_name_is_alphabetically_stable():
    ctx = overlap_ctx(80)
    reversed_ctx = prepare_context(
        make_ctx(list(reversed(ctx.holdings)), constituents=ctx.fund_constituents)
    )
    assert (
        run(RuleCode.FUND_OVERLAP, ctx)[0].dimension_value
        == run(RuleCode.FUND_OVERLAP, reversed_ctx)[0].dimension_value
    )


# ---------------------------------------------------------------------------
# UNDERPERFORMING_HOLDING
# ---------------------------------------------------------------------------
def test_underperforming_fires_after_the_minimum_holding_period():
    ctx = prepared_ctx(
        [
            make_holding(
                "Laggard Ltd",
                700000,
                price=70,
                avg_cost_price=100,
                holding_since=AS_OF - timedelta(days=500),
            ),
            make_holding("Steady Ltd", 300000, holding_since=AS_OF - timedelta(days=500)),
        ]
    )
    findings = run(RuleCode.UNDERPERFORMING_HOLDING, ctx)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.dimension_value == "Laggard Ltd"
    assert finding.insight_type == InsightType.OPPORTUNITY
    assert finding.observed_value == Decimal("-30")
    assert finding.threshold_value == Decimal("-10")
    assert finding.threshold_operator == Operator.LT
    assert finding.affected_amount == Decimal("700000")
    assert finding.evidence["holding_period_days"] == 500


def test_underperforming_silent_before_the_minimum_holding_period():
    ctx = prepared_ctx(
        [
            make_holding(
                "Laggard Ltd",
                700000,
                price=70,
                avg_cost_price=100,
                holding_since=AS_OF - timedelta(days=30),
            )
        ]
    )
    assert run(RuleCode.UNDERPERFORMING_HOLDING, ctx) == []


def test_underperforming_skips_holdings_without_a_cost_basis():
    """README 17: return-based rules must not fire on a missing cost basis."""
    ctx = prepared_ctx(
        [
            make_holding_without_cost(
                "No Cost Basis Ltd", 700000, holding_since=AS_OF - timedelta(days=900)
            )
        ]
    )
    assert ctx.data_quality.missing_cost_basis_count == 1
    assert run(RuleCode.UNDERPERFORMING_HOLDING, ctx) == []


def test_underperforming_skips_holdings_without_a_purchase_date():
    ctx = prepared_ctx([make_holding("Laggard Ltd", 700000, price=70, avg_cost_price=100)])
    assert run(RuleCode.UNDERPERFORMING_HOLDING, ctx) == []


def test_underperforming_measures_against_as_of_date_not_the_clock():
    """The holding period is derived from ctx.as_of_date, so the run is repeatable."""
    bought = date(2020, 1, 1)
    ctx = prepared_ctx(
        [make_holding("Laggard Ltd", 700000, price=70, avg_cost_price=100, holding_since=bought)],
        as_of=date(2020, 6, 1),
    )
    assert run(RuleCode.UNDERPERFORMING_HOLDING, ctx) == []  # only 152 days held


# ---------------------------------------------------------------------------
# SMALL_HOLDING_CLUTTER
# ---------------------------------------------------------------------------
def test_small_holding_clutter_fires_on_sub_scale_positions():
    holdings = [make_holding("Core", 973000)]
    holdings += [make_holding(f"Odd lot {i}", 9000) for i in range(3)]  # 0.9% each
    ctx = prepared_ctx(holdings)

    findings = run(RuleCode.SMALL_HOLDING_CLUTTER, ctx)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.insight_type == InsightType.OPPORTUNITY
    assert finding.dimension == Dimension.PORTFOLIO
    assert finding.observed_unit == ObservedUnit.COUNT
    assert finding.observed_value == Decimal("3")
    assert finding.affected_amount == Decimal("27000")
    assert finding.evidence["min_holding_weight_pct"] == Decimal("1.0")
    assert len(finding.contributing_holdings) == 3


def test_small_holding_clutter_silent_below_the_minimum_count():
    ctx = prepared_ctx([make_holding("Core", 990000), make_holding("Odd lot", 10000)])
    assert run(RuleCode.SMALL_HOLDING_CLUTTER, ctx) == []


def test_small_holding_clutter_silent_when_every_position_is_meaningful():
    ctx = prepared_ctx([make_holding(f"Stock {i}", 100000) for i in range(10)])
    assert run(RuleCode.SMALL_HOLDING_CLUTTER, ctx) == []
