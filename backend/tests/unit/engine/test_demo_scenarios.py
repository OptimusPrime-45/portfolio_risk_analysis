"""README section 14 demo scenarios, asserted to the rupee.

These are the golden fixtures. If one of them moves, the demo tells a different
story than the spec, so they assert exact Decimals rather than ranges.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import InsightType, Operator, RuleCode, Severity
from app.engine.pipeline import run_pipeline
from app.engine.rules import get_rule

from .conftest import (
    NOW,
    build_config,
    cfg_for,
    demo1_sector_concentration,
    demo2_idle_cash,
    demo3_allocation_mismatch,
    demo4_single_stock,
    make_investor,
)
from app.core.constants import RiskCategory


def _findings(ctx, investor, code):
    config = build_config(investor)
    return get_rule(str(code)).evaluate(ctx, investor, cfg_for(config, code))


# ---------------------------------------------------------------------------
# Demo 1 -- sector concentration, 42% vs 30% on a ₹20L portfolio
# ---------------------------------------------------------------------------
def test_demo1_sector_concentration_is_exact():
    ctx = demo1_sector_concentration()
    investor = make_investor()
    assert ctx.total_current_value == Decimal("2000000")

    findings = _findings(ctx, investor, RuleCode.SECTOR_CONCENTRATION)

    assert len(findings) == 1, [f.dimension_value for f in findings]
    finding = findings[0]
    assert finding.dimension_value == "Financial services"
    assert finding.observed_value == Decimal("42.0")
    assert finding.observed_amount == Decimal("840000")
    assert finding.threshold_value == Decimal("30")
    assert finding.threshold_operator == Operator.GT
    assert finding.breach_magnitude == Decimal("12.0")
    assert finding.affected_amount == Decimal("240000")
    assert finding.insight_type == InsightType.RISK
    assert finding.threshold_source_scope == "risk_category:moderate"


def test_demo1_contributing_holdings_are_value_ordered():
    ctx = demo1_sector_concentration()
    finding = _findings(ctx, make_investor(), RuleCode.SECTOR_CONCENTRATION)[0]

    assert [c.name for c in finding.contributing_holdings] == [
        "HDFC Bank",
        "ICICI Bank",
        "SBI Cards",
    ]
    assert [c.value for c in finding.contributing_holdings] == [
        Decimal("420000"),
        Decimal("260000"),
        Decimal("160000"),
    ]


def test_demo1_unclassified_bucket_is_bigger_but_never_fires():
    """The flexi-cap fund has no sector: 43% Unclassified must stay silent."""
    ctx = demo1_sector_concentration()
    assert ctx.weight_of("sector", "Unclassified") == Decimal("43.0")
    assert ctx.weight_of("sector", "Unclassified") > Decimal("30")

    findings = _findings(ctx, make_investor(), RuleCode.SECTOR_CONCENTRATION)

    assert [f.dimension_value for f in findings] == ["Financial services"]
    # ... and the size of that bucket is reported as data quality instead.
    assert ctx.data_quality.unclassified_sector_pct == Decimal("43.0")
    assert ctx.data_quality.unclassified_sector_value == Decimal("860000")


def test_demo1_renders_the_readme_sentence_verbatim():
    ctx = demo1_sector_concentration()
    investor = make_investor()
    config = build_config(investor)
    result = run_pipeline(ctx, investor, config, now=NOW)

    sector = next(
        s for s in result.scored if s.rule_code == RuleCode.SECTOR_CONCENTRATION.value
    )
    assert sector.explanation_text == (
        "Financial services makes up 42.0% of the portfolio (₹8,40,000) against the "
        "configured 30% sector concentration limit for a Moderate risk profile. "
        "Excess exposure: 12.0 pp ≈ ₹2,40,000."
    )
    assert sector.suggested_action == (
        "Discuss trimming ~₹2.4L of financial-sector exposure and redeploying into "
        "under-weight sectors."
    )


# ---------------------------------------------------------------------------
# Demo 2 -- idle cash, ₹4.2L vs ₹2L
# ---------------------------------------------------------------------------
def test_demo2_idle_cash_deployable_is_exact():
    ctx = demo2_idle_cash()
    investor = make_investor()
    assert ctx.total_current_value == Decimal("2100000")

    findings = _findings(ctx, investor, RuleCode.IDLE_CASH)

    assert len(findings) == 1
    finding = findings[0]
    assert finding.insight_type == InsightType.OPPORTUNITY
    assert finding.observed_value == Decimal("420000")
    assert finding.threshold_value == Decimal("200000")
    assert finding.affected_amount == Decimal("220000")
    # 8% of ₹21L is ₹1,68,000, so the rupee threshold binds -- the conservative read.
    assert finding.evidence["binding_threshold"] == "idle_cash_amount"
    assert finding.evidence["idle_cash_pct_amount"] == Decimal("168000")
    assert finding.evidence["cash_balance"] == Decimal("200000")
    assert finding.evidence["liquid_holdings_value"] == Decimal("220000")


def test_demo2_action_offers_staged_deployment():
    ctx = demo2_idle_cash()
    investor = make_investor()
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    idle = next(s for s in result.scored if s.rule_code == RuleCode.IDLE_CASH.value)
    assert idle.suggested_action.startswith("Discuss staged deployment of ₹2.2L")
    assert idle.insight_type == InsightType.OPPORTUNITY


# ---------------------------------------------------------------------------
# Demo 3 -- conservative investor at 68% equity, band 20-35
# ---------------------------------------------------------------------------
def test_demo3_allocation_rebalancing_amount_is_exact():
    ctx = demo3_allocation_mismatch()
    investor = make_investor(risk_category=RiskCategory.CONSERVATIVE)
    assert ctx.total_current_value == Decimal("2000000")
    assert ctx.weight_of("asset_class", "equity") == Decimal("68.0")

    findings = _findings(ctx, investor, RuleCode.ASSET_ALLOCATION_MISMATCH)
    equity = next(f for f in findings if f.dimension_value == "equity")

    assert equity.observed_value == Decimal("68.0")
    assert equity.threshold_value == Decimal("35")
    assert equity.threshold_operator == Operator.OUTSIDE_BAND
    assert equity.breach_magnitude == Decimal("33.0")
    assert equity.affected_amount == Decimal("660000")
    assert equity.evidence["band_min_pct"] == Decimal("20")
    assert equity.evidence["band_max_pct"] == Decimal("35")
    assert equity.evidence["drift_tolerance_pp"] == Decimal("5")
    assert equity.evidence["model_portfolio"] == "Conservative v1"


def test_demo3_severity_is_critical():
    ctx = demo3_allocation_mismatch()
    investor = make_investor(risk_category=RiskCategory.CONSERVATIVE)
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    equity = next(
        s
        for s in result.scored
        if s.rule_code == RuleCode.ASSET_ALLOCATION_MISMATCH.value
        and s.finding.dimension_value == "equity"
    )
    assert equity.severity == Severity.CRITICAL
    assert equity.priority_score == Decimal("82.11")
    assert equity.affected_amount == Decimal("660000")


# ---------------------------------------------------------------------------
# Demo 4 -- one stock at 31% vs a 15% limit
# ---------------------------------------------------------------------------
def test_demo4_single_stock_affected_amount_is_exact():
    ctx = demo4_single_stock()
    investor = make_investor()
    assert ctx.total_current_value == Decimal("2000000")

    findings = _findings(ctx, investor, RuleCode.SINGLE_STOCK_CONCENTRATION)

    assert len(findings) == 1, [f.dimension_value for f in findings]
    finding = findings[0]
    assert finding.dimension_value == "Reliance Industries"
    assert finding.observed_value == Decimal("31.0")
    assert finding.threshold_value == Decimal("15")
    assert finding.breach_magnitude == Decimal("16.0")
    assert finding.affected_amount == Decimal("320000")


def test_demo4_severity_is_high():
    ctx = demo4_single_stock()
    investor = make_investor()
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    stock = next(
        s for s in result.scored if s.rule_code == RuleCode.SINGLE_STOCK_CONCENTRATION.value
    )
    assert stock.severity == Severity.HIGH
    assert stock.priority_score == Decimal("70.80")


@pytest.mark.parametrize(
    "builder,expected_total",
    [
        (demo1_sector_concentration, Decimal("2000000")),
        (demo2_idle_cash, Decimal("2100000")),
        (demo3_allocation_mismatch, Decimal("2000000")),
        (demo4_single_stock, Decimal("2000000")),
    ],
)
def test_demo_portfolios_total_to_their_seeded_value(builder, expected_total):
    assert builder().total_current_value == expected_total
