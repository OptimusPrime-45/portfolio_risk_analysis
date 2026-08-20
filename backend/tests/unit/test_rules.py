"""
Unit tests for the three rules added by TICKET-2's sibling, TICKET-3.

The headline tests assert the brief's mandated demo scenarios TO THE RUPEE
(Readme S14). If one of those numbers drifts, the demo is wrong on stage - so
they are pinned here with the arithmetic shown.

Convention follows tests/unit/test_engine.py: plain sync functions, contexts
built by hand with Decimal values, no fixtures, no DB.
"""

from datetime import date
from decimal import Decimal
from typing import List, Optional

import pytest

from app.engine.contracts import (
    DimensionType,
    HoldingContext,
    InsightType,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
    ThresholdOperator,
)
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.rules.asset_allocation_mismatch import AssetAllocationMismatchRule
from app.engine.rules.idle_cash import IdleCashRule
from app.engine.rules.single_stock_concentration import SingleStockConcentrationRule


# =====================================================================
# Helpers
# =====================================================================

def _holding(hid, name, asset_class, sector, value, weight):
    return HoldingContext(
        holding_id=hid,
        instrument_id=f"i-{hid}",
        instrument_name=name,
        asset_class=asset_class,
        sector=sector,
        current_value=Decimal(value),
        invested_value=Decimal(value),
        weight_pct=Decimal(weight),
    )


def _portfolio(holdings: List[HoldingContext], total: str, cash: str = "0"):
    ctx = PortfolioContext(
        portfolio_id="p1",
        snapshot_id="s1",
        as_of_date=date(2026, 8, 21),
        total_current_value=Decimal(total),
        total_invested_value=Decimal(total),
        cash_balance=Decimal(cash),
        holdings=holdings,
    )
    MetricsAggregator.calculate_aggregates(ctx)
    return ctx


def _investor(risk_category: str = "moderate") -> InvestorContext:
    return InvestorContext(
        investor_id="inv-1",
        risk_category=risk_category,
        segment="affluent",
        age_band="35-45",
    )


def _config(rule_code: str, params: dict, scope: str = "risk_category:moderate",
            min_opportunity: Optional[Decimal] = None) -> ResolvedConfig:
    return ResolvedConfig(
        rule_code=rule_code,
        params=params,
        priority_weight=7,
        min_opportunity_amount=min_opportunity,
        config_fingerprint="test-fingerprint",
        source_scope=scope,
    )


# =====================================================================
# IDLE_CASH  -  Demo Scenario 2
# =====================================================================

def test_idle_cash_demo_scenario_2_exact_rupees():
    """
    Readme S14 Scenario 2: Rs.4,20,000 cash against a Rs.2,00,000 threshold on a
    Rs.20L portfolio -> deployable Rs.2,20,000.

    Binding threshold = max(Rs.2,00,000, 10% of Rs.20,00,000 = Rs.2,00,000)
                      = Rs.2,00,000
    Deployable        = 4,20,000 - 2,00,000 = Rs.2,20,000
    """
    holdings = [
        _holding("h1", "Liquid Fund", "cash", None, "420000", "21.0000"),
        _holding("h2", "Equity Fund", "equity", "Diversified", "1580000", "79.0000"),
    ]
    ctx = _portfolio(holdings, "2000000", cash="420000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )

    assert len(findings) == 1
    f = findings[0]
    assert f.affected_amount == Decimal("220000.00")
    assert f.observed_value == Decimal("420000.00")
    assert f.threshold_value == Decimal("200000.00")
    assert f.insight_type == InsightType.OPPORTUNITY
    assert f.dimension == DimensionType.CASH
    assert "2,20,000" in f.evidence["why"] or "220,000.00" in f.evidence["why"]


def test_idle_cash_requires_both_thresholds_breached():
    """
    Percentage breached but amount not: a small portfolio holding 21% cash is
    only Rs.21,000 - not worth an advisor's call.
    """
    holdings = [
        _holding("h1", "Liquid Fund", "cash", None, "21000", "21.0000"),
        _holding("h2", "Equity Fund", "equity", "Diversified", "79000", "79.0000"),
    ]
    ctx = _portfolio(holdings, "100000", cash="21000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert findings == []


def test_idle_cash_amount_breached_but_pct_not():
    """A large portfolio with Rs.3L cash is at 1.5% - a rounding error, not idle."""
    holdings = [
        _holding("h1", "Liquid Fund", "cash", None, "300000", "1.5000"),
        _holding("h2", "Equity Fund", "equity", "Diversified", "19700000", "98.5000"),
    ]
    ctx = _portfolio(holdings, "20000000", cash="300000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert findings == []


def test_idle_cash_uses_binding_threshold():
    """
    When the percentage threshold implies more reserve than the flat amount, the
    percentage binds - otherwise we would propose deploying cash the pct rule
    immediately wants back.

    10% of Rs.50L = Rs.5,00,000 > Rs.2,00,000 flat -> deployable = 8L - 5L = 3L
    """
    holdings = [
        _holding("h1", "Liquid Fund", "cash", None, "800000", "16.0000"),
        _holding("h2", "Equity Fund", "equity", "Diversified", "4200000", "84.0000"),
    ]
    ctx = _portfolio(holdings, "5000000", cash="800000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert len(findings) == 1
    assert findings[0].affected_amount == Decimal("300000.00")
    assert findings[0].evidence["threshold"]["binding"] == "pct"


def test_idle_cash_falls_back_to_cash_balance_when_not_itemised():
    """
    cash_balance is derived FROM cash holdings by ingestion, so the two must
    never be added. When no cash holding is itemised, the balance stands in.
    """
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "1580000", "79.0000")]
    ctx = _portfolio(holdings, "2000000", cash="420000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert len(findings) == 1
    assert findings[0].observed_value == Decimal("420000.00")


def test_idle_cash_no_cash_returns_empty():
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "2000000", "100.0000")]
    ctx = _portfolio(holdings, "2000000")
    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert findings == []


def test_idle_cash_zero_portfolio_value():
    ctx = _portfolio([], "0")
    findings = IdleCashRule().evaluate(
        ctx, _investor(),
        _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}),
    )
    assert findings == []


def test_idle_cash_missing_param_raises():
    ctx = _portfolio([_holding("h1", "Liquid", "cash", None, "420000", "100.0000")], "420000")
    with pytest.raises(ValueError, match="idle_cash_pct"):
        IdleCashRule().evaluate(ctx, _investor(), _config("IDLE_CASH", {"idle_cash_amount": 200000}))


# =====================================================================
# SINGLE_STOCK_CONCENTRATION  -  Demo Scenario 4
# =====================================================================

def test_single_stock_demo_scenario_4_exact_rupees():
    """
    Readme S14 Scenario 4: one stock at 31% against a 15% threshold on a Rs.20L
    portfolio -> affected Rs.3,20,000.

    (31 - 15) = 16 pp;  16% of Rs.20,00,000 = Rs.3,20,000
    """
    # The remaining Rs.13.8L is spread across six holdings of 11.5% each, so
    # Reliance is the ONLY breach - Scenario 4 expects a single card.
    holdings = [_holding("h1", "Reliance", "equity", "Energy", "620000", "31.0000")]
    holdings += [
        _holding(f"h{i + 2}", f"Fund {i}", "equity", "Diversified", "230000", "11.5000")
        for i in range(6)
    ]
    ctx = _portfolio(holdings, "2000000")

    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(),
        _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 15}),
    )

    assert len(findings) == 1
    f = findings[0]
    assert f.affected_amount == Decimal("320000.00")
    assert f.observed_value == Decimal("31.0000")
    assert f.threshold_value == Decimal("15")
    assert f.breach_magnitude == Decimal("16.0000")
    assert f.dimension_value == "Reliance"
    assert f.dimension == DimensionType.INSTRUMENT
    assert f.threshold_operator == ThresholdOperator.GREATER_THAN


def test_single_stock_reports_largest_breach_first():
    holdings = [
        _holding("h1", "Small Breach", "equity", "Energy", "360000", "18.0000"),
        _holding("h2", "Big Breach", "equity", "Tech", "800000", "40.0000"),
        _holding("h3", "Compliant", "equity", "Pharma", "840000", "42.0000"),
    ]
    # note: h3 is 42% and also breaches - three breaches, ordered by weight
    ctx = _portfolio(holdings, "2000000")

    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(),
        _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 15}),
    )
    weights = [f.observed_value for f in findings]
    assert weights == sorted(weights, reverse=True)
    assert findings[0].dimension_value == "Compliant"  # 42% is the largest


def test_single_stock_no_breach_returns_empty():
    holdings = [
        _holding("h1", "A", "equity", "Energy", "200000", "10.0000"),
        _holding("h2", "B", "equity", "Tech", "1800000", "90.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")
    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(),
        _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 95}),
    )
    assert findings == []


def test_single_stock_applies_to_any_instrument_not_only_equity():
    """
    Readme S7.2 defines the metric as max single INSTRUMENT weight. A portfolio
    that is 60% one debt fund is a concentration worth discussing.

    This is deliberately broader than the scenario engine's volatility premium,
    which counts equity only - see the rule docstring.
    """
    holdings = [
        _holding("h1", "Gilt Fund", "debt", None, "1200000", "60.0000"),
        _holding("h2", "Equity Fund", "equity", "Diversified", "800000", "40.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")
    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(),
        _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 15}),
    )
    assert {f.dimension_value for f in findings} == {"Gilt Fund", "Equity Fund"}


def test_single_stock_zero_portfolio_value():
    ctx = _portfolio([], "0")
    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(),
        _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 15}),
    )
    assert findings == []


# =====================================================================
# ASSET_ALLOCATION_MISMATCH  -  Demo Scenario 3
# =====================================================================

CONSERVATIVE_MODEL = {
    "equity": {"min_pct": 20, "target_pct": 25, "max_pct": 35},
    "debt": {"min_pct": 50, "target_pct": 60, "max_pct": 70},
}


def test_asset_allocation_demo_scenario_3_exact_rupees():
    """
    Readme S14 Scenario 3: conservative investor holding 68% equity against a
    20-35% model band -> rebalancing amount Rs.6,60,000 on a Rs.20L portfolio.

    (68 - 35) = 33 pp;  33% of Rs.20,00,000 = Rs.6,60,000
    """
    holdings = [
        _holding("h1", "Equity Fund", "equity", "Diversified", "1360000", "68.0000"),
        _holding("h2", "Gilt Fund", "debt", None, "640000", "32.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor("conservative"),
        _config("ASSET_ALLOCATION_MISMATCH",
                {"model_allocation": CONSERVATIVE_MODEL},
                scope="risk_category:conservative"),
    )

    equity = [f for f in findings if f.dimension_value == "equity"]
    assert len(equity) == 1
    f = equity[0]
    assert f.affected_amount == Decimal("660000.00")
    assert f.observed_value == Decimal("68.0000")
    assert f.threshold_value == Decimal("35")
    assert f.breach_magnitude == Decimal("33.0000")
    assert f.threshold_operator == ThresholdOperator.OUTSIDE_BAND
    assert f.evidence["breach"]["direction"] == "over"


def test_asset_allocation_flags_underweight_too():
    """
    Debt at 32% against a 50-70% band is 18pp UNDER -> Rs.3,60,000 to reach the
    lower edge. Same portfolio as Scenario 3, the other side of the mismatch.
    """
    holdings = [
        _holding("h1", "Equity Fund", "equity", "Diversified", "1360000", "68.0000"),
        _holding("h2", "Gilt Fund", "debt", None, "640000", "32.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor("conservative"),
        _config("ASSET_ALLOCATION_MISMATCH", {"model_allocation": CONSERVATIVE_MODEL}),
    )
    debt = [f for f in findings if f.dimension_value == "debt"][0]
    assert debt.affected_amount == Decimal("360000.00")
    assert debt.threshold_value == Decimal("50")
    assert debt.evidence["breach"]["direction"] == "under"


def test_asset_allocation_within_band_returns_empty():
    holdings = [
        _holding("h1", "Equity Fund", "equity", "Diversified", "500000", "25.0000"),
        _holding("h2", "Gilt Fund", "debt", None, "1500000", "75.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")
    model = {"equity": {"min_pct": 20, "target_pct": 25, "max_pct": 35},
             "debt": {"min_pct": 70, "target_pct": 75, "max_pct": 80}}

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor("conservative"),
        _config("ASSET_ALLOCATION_MISMATCH", {"model_allocation": model}),
    )
    assert findings == []


def test_asset_allocation_derives_band_from_target_and_tolerance():
    """
    A model expressed only as targets plus a drift tolerance (Readme S16) must
    behave identically: target 25 +/- 7 == band 18-32.
    """
    holdings = [
        _holding("h1", "Equity Fund", "equity", "Diversified", "800000", "40.0000"),
        _holding("h2", "Gilt Fund", "debt", None, "1200000", "60.0000"),
    ]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor(),
        _config("ASSET_ALLOCATION_MISMATCH", {
            "model_allocation": {"equity": {"target_pct": 25}},
            "drift_tolerance_pp": 7,
        }),
    )
    assert len(findings) == 1
    # 40 - 32 = 8 pp -> 8% of 20L = Rs.1,60,000
    assert findings[0].affected_amount == Decimal("160000.00")
    assert findings[0].threshold_value == Decimal("32")


def test_asset_allocation_accepts_bare_target_number():
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "2000000", "100.0000")]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor(),
        _config("ASSET_ALLOCATION_MISMATCH",
                {"model_allocation": {"equity": 55}, "drift_tolerance_pp": 10}),
    )
    assert len(findings) == 1
    assert findings[0].threshold_value == Decimal("65")


def test_asset_allocation_missing_asset_class_is_zero_weight():
    """
    A model expecting debt in a portfolio holding none is a 100%-of-band breach,
    not a silent pass.
    """
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "2000000", "100.0000")]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor("conservative"),
        _config("ASSET_ALLOCATION_MISMATCH", {"model_allocation": CONSERVATIVE_MODEL}),
    )
    debt = [f for f in findings if f.dimension_value == "debt"][0]
    assert debt.observed_value == Decimal("0")
    # 50 pp under -> 50% of 20L = Rs.10,00,000
    assert debt.affected_amount == Decimal("1000000.00")


def test_asset_allocation_uninterpretable_band_is_skipped_not_guessed():
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "2000000", "100.0000")]
    ctx = _portfolio(holdings, "2000000")

    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor(),
        # no min/max and no drift tolerance -> nothing defensible to compare against
        _config("ASSET_ALLOCATION_MISMATCH",
                {"model_allocation": {"equity": {"target_pct": 25}}}),
    )
    assert findings == []


def test_asset_allocation_empty_model_returns_empty():
    holdings = [_holding("h1", "Equity Fund", "equity", "Diversified", "2000000", "100.0000")]
    ctx = _portfolio(holdings, "2000000")
    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor(), _config("ASSET_ALLOCATION_MISMATCH", {"model_allocation": {}}),
    )
    assert findings == []


def test_asset_allocation_zero_portfolio_value():
    ctx = _portfolio([], "0")
    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor(), _config("ASSET_ALLOCATION_MISMATCH",
                                  {"model_allocation": CONSERVATIVE_MODEL}),
    )
    assert findings == []


# =====================================================================
# Registry / contract conformance
# =====================================================================

def test_all_four_rules_registered():
    import app.engine.rules  # noqa: F401  (triggers registration)
    from app.engine.rules.registry import get_all_rules

    codes = set(get_all_rules().keys())
    assert codes == {
        "SECTOR_CONCENTRATION",
        "IDLE_CASH",
        "SINGLE_STOCK_CONCENTRATION",
        "ASSET_ALLOCATION_MISMATCH",
    }


def test_every_finding_carries_a_why_and_fingerprint():
    """
    Explanation text comes from evidence["why"] in this codebase - a finding
    without it renders a generic fallback on the insight card.
    """
    holdings = [
        _holding("h1", "Reliance", "equity", "Energy", "620000", "31.0000"),
        _holding("h2", "Liquid Fund", "cash", None, "420000", "21.0000"),
        _holding("h3", "Rest", "equity", "Diversified", "960000", "48.0000"),
    ]
    ctx = _portfolio(holdings, "2000000", cash="420000")

    findings = []
    findings += SingleStockConcentrationRule().evaluate(
        ctx, _investor(), _config("SINGLE_STOCK_CONCENTRATION", {"max_single_instrument_pct": 15}))
    findings += IdleCashRule().evaluate(
        ctx, _investor(), _config("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10}))
    findings += AssetAllocationMismatchRule().evaluate(
        ctx, _investor(), _config("ASSET_ALLOCATION_MISMATCH",
                                  {"model_allocation": CONSERVATIVE_MODEL}))

    assert findings
    for f in findings:
        assert f.evidence.get("why"), f"{f.rule_code} has no explanation text"
        assert f.evidence.get("config_fingerprint") == "test-fingerprint"
        assert f.affected_amount >= Decimal("0")
        assert f.contributing_holdings is not None
