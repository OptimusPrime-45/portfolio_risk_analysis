"""
Unit tests for candidate moves and the pure what-if (TICKET-4).

The most important tests here are the GUARDRAIL ones. TICKET-1 established that
raw delta-P favours added risk whenever a client's target sits above their median
outcome. If that leaks into candidate pricing, the product recommends more
concentration to the people furthest behind. These tests pin it shut.
"""

from datetime import date
from decimal import Decimal
from typing import List

import pytest

from app.engine.contracts import (
    CandidateMove,
    DimensionType,
    GoalContext,
    HoldingContext,
    InsightType,
    InvestorContext,
    MoveLeg,
    PortfolioContext,
    ResolvedConfig,
    ThresholdOperator,
    RuleFinding,
)
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.rules.asset_allocation_mismatch import AssetAllocationMismatchRule
from app.engine.rules.idle_cash import IdleCashRule
from app.engine.rules.sector_concentration import SectorConcentrationRule
from app.engine.rules.single_stock_concentration import SingleStockConcentrationRule
from app.engine.scenario.assumptions import default_assumptions
from app.engine.scenario.candidates import (
    KIND_CROSS_CLASS,
    KIND_INTRA_CLASS,
    best_candidate,
    generate_candidates,
    price_candidate,
    price_candidates,
)
from app.engine.simulator.whatif import (
    SYNTHETIC_HOLDING_PREFIX,
    apply_move,
    pro_rata_legs,
)


MAX_SECTOR = Decimal("30")
MAX_SINGLE = Decimal("15")

MODEL = {
    "equity": {"min_pct": 40, "target_pct": 55, "max_pct": 65},
    "debt": {"min_pct": 25, "target_pct": 35, "max_pct": 45},
    "cash": {"min_pct": 3, "target_pct": 7, "max_pct": 12},
}


# =====================================================================
# Helpers
# =====================================================================

def _h(hid, name, asset_class, sector, value, weight):
    return HoldingContext(
        holding_id=hid, instrument_id=f"i-{hid}", instrument_name=name,
        asset_class=asset_class, sector=sector,
        current_value=Decimal(value), invested_value=Decimal(value),
        weight_pct=Decimal(weight),
    )


def _ctx(holdings, total, cash="0"):
    c = PortfolioContext(
        portfolio_id="p1", snapshot_id="s1", as_of_date=date(2026, 8, 21),
        total_current_value=Decimal(total), total_invested_value=Decimal(total),
        cash_balance=Decimal(cash), holdings=holdings,
    )
    MetricsAggregator.calculate_aggregates(c)
    return c


def _concentrated():
    """42% financials, HDFC at 21% - the brief's Scenario 1 portfolio."""
    return _ctx([
        _h("h1", "HDFC Bank", "equity", "Financial Services", "420000", "21.0000"),
        _h("h2", "ICICI Bank", "equity", "Financial Services", "260000", "13.0000"),
        _h("h3", "SBI Cards", "equity", "Financial Services", "160000", "8.0000"),
        _h("h4", "TCS", "equity", "Technology", "300000", "15.0000"),
        _h("h5", "Govt Bond", "debt", None, "860000", "43.0000"),
    ], "2000000")


def _investor(risk="moderate"):
    return InvestorContext(investor_id="inv-1", risk_category=risk, segment="affluent")


def _cfg(code, params):
    return ResolvedConfig(code, params, 7, None, "fp", "risk_category:moderate")


def _goal(target="12000000", horizon=15, contribution="200000"):
    return GoalContext(
        goal_id="g1", investor_id="inv-1", goal_type="retirement",
        target_amount=Decimal(target), target_date=date(2041, 8, 21),
        horizon_years=horizon, annual_contribution=Decimal(contribution), priority=1,
    )


def _sector_findings(ctx):
    return SectorConcentrationRule().evaluate(
        ctx, _investor(), _cfg("SECTOR_CONCENTRATION", {"max_sector_pct": MAX_SECTOR})
    )


def _weights_sum(ctx) -> Decimal:
    return sum(ctx.weights_by_asset_class.values(), Decimal("0"))


# =====================================================================
# 1. Pure what-if invariants
# =====================================================================

def test_apply_move_does_not_mutate_input():
    ctx = _concentrated()
    before = [(h.holding_id, h.current_value, h.weight_pct) for h in ctx.holdings]
    before_total = ctx.total_current_value
    before_sectors = dict(ctx.weights_by_sector)

    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    apply_move(ctx, moves[0])

    assert [(h.holding_id, h.current_value, h.weight_pct) for h in ctx.holdings] == before
    assert ctx.total_current_value == before_total
    assert ctx.weights_by_sector == before_sectors


def test_apply_move_preserves_total_value():
    """A move is a reallocation. If the total changed, probability would improve
    for the wrong reason."""
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    after = apply_move(ctx, moves[0])
    assert after.total_current_value == ctx.total_current_value


def test_apply_move_recomputes_weights_to_100():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    after = apply_move(ctx, moves[0])

    assert abs(_weights_sum(after) - Decimal("100")) <= Decimal("0.01")
    holding_sum = sum((h.weight_pct for h in after.holdings), Decimal("0"))
    assert abs(holding_sum - Decimal("100")) <= Decimal("0.01")


def test_apply_move_caps_sell_at_available_value():
    ctx = _ctx([_h("h1", "Small", "equity", "Tech", "10000", "100.0000")], "10000")
    move = CandidateMove(
        move_id="m", source_rule_code="TEST", dimension=DimensionType.INSTRUMENT,
        dimension_value="Small", amount=Decimal("999999"),
        sells=[MoveLeg("h1", "Small", "equity", Decimal("999999"), "Tech")],
        buys=[MoveLeg("synthetic:debt", "Model - debt", "debt", Decimal("10000"))],
        kind=KIND_CROSS_CLASS, rationale="test",
    )
    after = apply_move(ctx, move)
    assert all(h.current_value >= Decimal("0") for h in after.holdings)


def test_apply_move_drops_fully_liquidated_holdings():
    ctx = _ctx([
        _h("h1", "Gone", "equity", "Tech", "100000", "50.0000"),
        _h("h2", "Stays", "debt", None, "100000", "50.0000"),
    ], "200000")
    move = CandidateMove(
        move_id="m", source_rule_code="TEST", dimension=DimensionType.INSTRUMENT,
        dimension_value="Gone", amount=Decimal("100000"),
        sells=[MoveLeg("h1", "Gone", "equity", Decimal("100000"), "Tech")],
        buys=[MoveLeg("h2", "Stays", "debt", Decimal("100000"))],
        kind=KIND_CROSS_CLASS, rationale="test",
    )
    after = apply_move(ctx, move)
    assert [h.holding_id for h in after.holdings] == ["h2"]
    assert after.total_current_value == Decimal("200000.00")


def test_apply_move_creates_synthetic_placeholder():
    ctx = _ctx([_h("h1", "Equity Fund", "equity", "Tech", "200000", "100.0000")], "200000")
    move = CandidateMove(
        move_id="m", source_rule_code="TEST", dimension=DimensionType.ASSET_CLASS,
        dimension_value="equity", amount=Decimal("50000"),
        sells=[MoveLeg("h1", "Equity Fund", "equity", Decimal("50000"), "Tech")],
        buys=[MoveLeg("synthetic:debt", "Model allocation - debt", "debt", Decimal("50000"))],
        kind=KIND_CROSS_CLASS, rationale="test",
    )
    after = apply_move(ctx, move)
    created = [h for h in after.holdings if h.holding_id.startswith(SYNTHETIC_HOLDING_PREFIX)]
    assert len(created) == 1
    assert created[0].asset_class == "debt"
    assert after.weights_by_asset_class["debt"] == Decimal("25.0000")


def test_pro_rata_legs_sum_exactly_to_amount():
    """Rounding residue must land on a leg, or the portfolio total drifts."""
    holdings = [
        _h("h1", "A", "equity", "Tech", "420000", "42.0000"),
        _h("h2", "B", "equity", "Tech", "260000", "26.0000"),
        _h("h3", "C", "equity", "Tech", "160000", "16.0000"),
    ]
    legs = pro_rata_legs(holdings, Decimal("240000.00"))
    assert sum((l.amount for l in legs), Decimal("0")) == Decimal("240000.00")


def test_pro_rata_legs_empty_for_zero_amount():
    assert pro_rata_legs([_h("h1", "A", "equity", "Tech", "100", "100")], Decimal("0")) == []


# =====================================================================
# 2. Candidate generation - one per rule code
# =====================================================================

def test_sector_concentration_produces_intra_class_move():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)

    assert len(moves) == 1
    m = moves[0]
    assert m.kind == KIND_INTRA_CLASS
    assert m.source_rule_code == "SECTOR_CONCENTRATION"
    assert m.amount == Decimal("240000.00")
    assert sum((l.amount for l in m.sells), Decimal("0")) == m.amount
    assert sum((l.amount for l in m.buys), Decimal("0")) == m.amount


def test_intra_class_move_preserves_asset_class_weights():
    """
    The whole reason the concentration premium exists: this move changes nothing
    at asset-class level, so without the premium it would price at exactly zero.
    """
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    after = apply_move(ctx, moves[0])

    for asset_class, weight in ctx.weights_by_asset_class.items():
        assert abs(after.weights_by_asset_class[asset_class] - weight) <= Decimal("0.01")


def test_intra_class_move_does_not_create_a_new_breach():
    """
    Naive pro-rata redeployment piles into whatever few holdings exist - fixing a
    42% sector breach by pushing one holding from 15% to 27% is the same risk in
    a different place. Destinations are capped at the single-holding limit.
    """
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    after = apply_move(ctx, moves[0])

    worst = max(h.weight_pct for h in after.holdings if h.asset_class == "equity")
    assert worst <= MAX_SINGLE + Decimal("0.01")
    assert after.weights_by_sector.get("Financial Services", Decimal("0")) <= MAX_SECTOR + Decimal("0.01")


def test_single_stock_produces_candidate():
    ctx = _concentrated()
    findings = SingleStockConcentrationRule().evaluate(
        ctx, _investor(), _cfg("SINGLE_STOCK_CONCENTRATION",
                               {"max_single_instrument_pct": MAX_SINGLE})
    )
    moves = generate_candidates(findings, ctx, MODEL, max_single_pct=MAX_SINGLE)
    assert moves
    assert all(m.kind == KIND_INTRA_CLASS for m in moves)
    assert all(m.sells and m.buys for m in moves)


def test_idle_cash_produces_cross_class_move():
    ctx = _ctx([
        _h("h1", "Liquid Fund", "cash", None, "420000", "21.0000"),
        _h("h2", "Equity Fund", "equity", "Diversified", "800000", "40.0000"),
        _h("h3", "Gilt Fund", "debt", None, "780000", "39.0000"),
    ], "2000000", cash="420000")

    findings = IdleCashRule().evaluate(
        ctx, _investor(), _cfg("IDLE_CASH", {"idle_cash_amount": 200000, "idle_cash_pct": 10})
    )
    moves = generate_candidates(findings, ctx, MODEL, max_single_pct=MAX_SINGLE)

    assert len(moves) == 1
    m = moves[0]
    assert m.kind == KIND_CROSS_CLASS
    assert all(leg.asset_class == "cash" for leg in m.sells)
    assert all(leg.asset_class != "cash" for leg in m.buys)

    after = apply_move(ctx, m)
    assert after.weights_by_asset_class["cash"] < ctx.weights_by_asset_class["cash"]


def test_allocation_mismatch_overweight_produces_move():
    ctx = _ctx([
        _h("h1", "Equity Fund", "equity", "Diversified", "1360000", "68.0000"),
        _h("h2", "Gilt Fund", "debt", None, "640000", "32.0000"),
    ], "2000000")
    conservative = {
        "equity": {"min_pct": 20, "target_pct": 25, "max_pct": 35},
        "debt": {"min_pct": 50, "target_pct": 60, "max_pct": 70},
    }
    findings = AssetAllocationMismatchRule().evaluate(
        ctx, _investor("conservative"),
        _cfg("ASSET_ALLOCATION_MISMATCH", {"model_allocation": conservative}),
    )
    over = [f for f in findings if f.dimension_value == "equity"]
    moves = generate_candidates(over, ctx, conservative, max_single_pct=MAX_SINGLE)

    assert len(moves) == 1
    m = moves[0]
    assert m.kind == KIND_CROSS_CLASS
    assert m.amount == Decimal("660000.00")

    after = apply_move(ctx, m)
    assert after.weights_by_asset_class["equity"] < ctx.weights_by_asset_class["equity"]
    assert after.weights_by_asset_class["debt"] > ctx.weights_by_asset_class["debt"]


def test_finding_with_no_expressible_move_is_skipped():
    """A finding whose position no longer exists yields nothing, not an empty action."""
    ctx = _concentrated()
    orphan = RuleFinding(
        rule_code="SINGLE_STOCK_CONCENTRATION",
        insight_type=InsightType.RISK,
        dimension=DimensionType.INSTRUMENT,
        dimension_value="Nonexistent Holding",
        observed_value=Decimal("40"), observed_unit="pct",
        threshold_value=Decimal("15"),
        threshold_operator=ThresholdOperator.GREATER_THAN,
        breach_magnitude=Decimal("25"), affected_amount=Decimal("500000"),
        contributing_holdings=[],
    )
    assert generate_candidates([orphan], ctx, MODEL, max_single_pct=MAX_SINGLE) == []


def test_zero_affected_amount_produces_no_move():
    ctx = _concentrated()
    zero = RuleFinding(
        rule_code="SECTOR_CONCENTRATION", insight_type=InsightType.RISK,
        dimension=DimensionType.SECTOR, dimension_value="Financial Services",
        observed_value=Decimal("30"), observed_unit="pct",
        threshold_value=Decimal("30"),
        threshold_operator=ThresholdOperator.GREATER_THAN,
        breach_magnitude=Decimal("0"), affected_amount=Decimal("0"),
        contributing_holdings=[],
    )
    assert generate_candidates([zero], ctx, MODEL, max_single_pct=MAX_SINGLE) == []


# =====================================================================
# 3. Pricing
# =====================================================================

def test_deconcentration_is_priced_and_eligible():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    priced = price_candidates(moves, ctx, _goal(), default_assumptions(), MAX_SECTOR, MAX_SINGLE)

    p = priced[0]
    assert p.eligible
    assert p.delta_probability > Decimal("0")
    assert p.volatility_after < p.volatility_before
    assert p.concentration_after < p.concentration_before


def test_pricing_reports_both_sides():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    p = price_candidates(moves, ctx, _goal(), default_assumptions(), MAX_SECTOR, MAX_SINGLE)[0]

    assert p.delta_probability == (p.probability_after - p.probability_before)
    assert Decimal("0") <= p.probability_before <= Decimal("1")
    assert Decimal("0") <= p.probability_after <= Decimal("1")


# =====================================================================
# 4. THE GUARDRAIL
# =====================================================================

def _risk_increasing_move() -> CandidateMove:
    """Sell debt, buy equity - raises expected return AND volatility."""
    return CandidateMove(
        move_id="risky", source_rule_code="MANUAL",
        dimension=DimensionType.ASSET_CLASS, dimension_value="equity",
        amount=Decimal("500000"),
        sells=[MoveLeg("h5", "Govt Bond", "debt", Decimal("500000"))],
        buys=[MoveLeg("h4", "TCS", "equity", Decimal("500000"), "Technology")],
        kind=KIND_CROSS_CLASS, rationale="deliberately risk-increasing",
    )


def test_volatility_increasing_move_is_never_eligible():
    """
    THE GUARDRAIL. TICKET-1 proved that for a target above the median outcome,
    added volatility RAISES P(goal). Without this check the queue would
    recommend more risk to the clients furthest behind.
    """
    ctx = _concentrated()
    # Stretch target: well above the median outcome, so the client is behind.
    stretch = _goal(target="40000000")
    p = price_candidate(
        _risk_increasing_move(), ctx, stretch, default_assumptions(),
        MAX_SECTOR, MAX_SINGLE,
    )

    assert p.volatility_after > p.volatility_before
    assert not p.eligible
    assert "volatility" in (p.ineligible_reason or "").lower()


def test_guardrail_holds_even_when_delta_probability_is_positive():
    """
    The case that makes the guardrail necessary rather than merely tidy: a
    positive delta-P that comes entirely from added risk must still be refused.
    """
    ctx = _concentrated()
    stretch = _goal(target="40000000")
    p = price_candidate(
        _risk_increasing_move(), ctx, stretch, default_assumptions(),
        MAX_SECTOR, MAX_SINGLE,
    )

    assert p.delta_probability > Decimal("0"), (
        "fixture no longer reproduces the risk-seeking case; pick a target "
        "further above the median outcome"
    )
    assert not p.eligible


def test_volatility_increasing_move_is_allowed_when_client_is_on_track():
    """
    The counterpart to the guardrail, and the reason it is conditional.

    Deploying idle cash ALWAYS raises volatility. Refusing every such move made
    IDLE_CASH unrecommendable to anyone - discovered by running against a real
    seeded book, not by any in-memory test. Below the median, added variance
    REDUCES P(goal), so a vol-increasing move that still helps is helping
    through expected return: ordinary, defensible advice.
    """
    ctx = _concentrated()
    # Comfortably reachable target -> the client is ahead of their median.
    on_track = _goal(target="6000000")
    p = price_candidate(
        _risk_increasing_move(), ctx, on_track, default_assumptions(),
        MAX_SECTOR, MAX_SINGLE,
    )

    assert p.volatility_after > p.volatility_before
    assert p.eligible, "an on-track client may be advised to take sensible risk"


def test_best_candidate_returns_none_when_nothing_eligible():
    """
    'No defensible action' is a real answer and must be surfaced, never
    silently replaced by the best ineligible move.
    """
    ctx = _concentrated()
    priced = price_candidates(
        [_risk_increasing_move()], ctx, _goal(target="40000000"),
        default_assumptions(), MAX_SECTOR, MAX_SINGLE,
    )
    assert all(not p.eligible for p in priced)
    assert best_candidate(priced) is None


def test_best_candidate_picks_highest_eligible_delta():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    priced = price_candidates(moves, ctx, _goal(), default_assumptions(), MAX_SECTOR, MAX_SINGLE)
    priced.append(
        price_candidate(_risk_increasing_move(), ctx, _goal(), default_assumptions(),
                        MAX_SECTOR, MAX_SINGLE)
    )

    best = best_candidate(priced)
    assert best is not None
    assert best.eligible
    assert best.move.source_rule_code == "SECTOR_CONCENTRATION"


def test_eligible_candidates_sort_before_ineligible():
    ctx = _concentrated()
    moves = generate_candidates(_sector_findings(ctx), ctx, MODEL, max_single_pct=MAX_SINGLE)
    moves.append(_risk_increasing_move())
    priced = price_candidates(moves, ctx, _goal(), default_assumptions(), MAX_SECTOR, MAX_SINGLE)

    eligibility = [p.eligible for p in priced]
    assert eligibility == sorted(eligibility, reverse=True)


# =====================================================================
# 5. Purity
# =====================================================================

def test_candidates_module_is_pure():
    import subprocess
    import sys

    code = (
        "import sys, app.engine.scenario.candidates, app.engine.simulator.whatif;"
        "bad=[m for m in sys.modules if m.startswith(('sqlalchemy','app.models','app.services'))];"
        "assert not bad, bad; print('pure')"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "pure" in result.stdout
