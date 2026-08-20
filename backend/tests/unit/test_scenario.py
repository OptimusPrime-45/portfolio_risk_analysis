"""
Unit tests for the scenario engine (TICKET-1).

Follows the convention in test_engine.py: plain sync test functions, contexts
built by hand with Decimal values, and the arithmetic shown in comments so a
reviewer can check the expected number without re-deriving it.
"""

import math
import subprocess
import sys
from datetime import date
from decimal import Decimal

import pytest

from app.engine.contracts import HoldingContext, PortfolioContext
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.scenario.assumptions import default_assumptions
from app.engine.scenario.concentration import (
    adjusted_volatility,
    concentration_factor,
    max_single_holding_weight,
)
from app.engine.scenario.process import (
    UnknownAssetClassError,
    WealthProcess,
    asset_class_weights,
)
from app.engine.scenario.projection import lognormal_params, norm_cdf, norm_ppf, project_analytic
from app.engine.scenario.seeding import derive_seed
from app.engine.scenario.simulator import project_monte_carlo, simulate_terminal_wealth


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


def _portfolio(holdings, total, cash=Decimal("0")):
    ctx = PortfolioContext(
        portfolio_id="p1",
        snapshot_id="s1",
        as_of_date=date(2026, 8, 21),
        total_current_value=Decimal(total),
        total_invested_value=Decimal(total),
        cash_balance=cash,
        holdings=holdings,
    )
    MetricsAggregator.calculate_aggregates(ctx)
    return ctx


def _concentrated_portfolio():
    """42% financials against a 30% limit - the brief's Demo Scenario 1."""
    holdings = [
        _holding("h1", "HDFC Bank", "equity", "Financial Services", "420000", "21.0000"),
        _holding("h2", "ICICI Bank", "equity", "Financial Services", "260000", "13.0000"),
        _holding("h3", "SBI Cards", "equity", "Financial Services", "160000", "8.0000"),
        _holding("h4", "TCS", "equity", "Technology", "300000", "15.0000"),
        _holding("h5", "Govt Bond", "debt", None, "860000", "43.0000"),
    ]
    return _portfolio(holdings, "2000000")


def _compliant_portfolio():
    """Every sector and holding comfortably inside its limits."""
    holdings = [
        _holding("h1", "HDFC Bank", "equity", "Financial Services", "200000", "10.0000"),
        _holding("h2", "TCS", "equity", "Technology", "200000", "10.0000"),
        _holding("h3", "Sun Pharma", "equity", "Healthcare", "200000", "10.0000"),
        _holding("h4", "Reliance", "equity", "Energy", "200000", "10.0000"),
        _holding("h5", "Govt Bond", "debt", None, "1200000", "60.0000"),
    ]
    return _portfolio(holdings, "2000000")


# =====================================================================
# 1. Portfolio moments
# =====================================================================

def test_portfolio_moments_two_asset():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)

    # m_p = 0.6*0.11 + 0.4*0.07 = 0.094
    assert p.m_p == pytest.approx(0.094, abs=1e-12)

    # var = 0.36*0.0256 + 0.16*0.0025 + 2*0.6*0.4*0.15*0.16*0.05
    #     = 0.009216 + 0.000400 + 0.000576 = 0.010192
    assert p.sigma_p == pytest.approx(math.sqrt(0.010192), abs=1e-12)


def test_asset_class_weights_normalise():
    ctx = _concentrated_portfolio()
    w = asset_class_weights(ctx)
    # equity 11.4L / 20L = 57%, debt 8.6L / 20L = 43%
    assert w["equity"] == pytest.approx(0.57, abs=1e-9)
    assert w["debt"] == pytest.approx(0.43, abs=1e-9)
    assert sum(w.values()) == pytest.approx(1.0, abs=1e-12)


def test_unknown_asset_class_raises():
    """A silent zero would understate risk - the worst direction to be wrong in."""
    a = default_assumptions()
    with pytest.raises(UnknownAssetClassError):
        WealthProcess.from_weights({"equity": 0.5, "crypto": 0.5}, a)


# =====================================================================
# 2. Concentration premium
# =====================================================================

def test_concentration_zero_when_within_limits():
    """
    The defensibility property: a compliant portfolio receives NO premium.
    Asserted as exact equality, not approximate - see adjusted_volatility().
    """
    ctx = _compliant_portfolio()
    c = concentration_factor(ctx, Decimal("30"), Decimal("15"))
    assert c == Decimal("0")

    base = 0.1234
    assert adjusted_volatility(base, c, Decimal("0.5")) == base


def test_concentration_increases_with_breach():
    ctx = _concentrated_portfolio()
    # max sector       = 42% vs 30% limit -> e_sector = 12/30 = 0.4
    # max single EQUITY = 21% vs 15% limit -> e_single =  6/15 = 0.4
    #   (the 43% government bond does not count - see _CONCENTRATION_RISK_CLASSES)
    # c = 0.5*0.4 + 0.5*0.4 = 0.4
    c = concentration_factor(ctx, Decimal("30"), Decimal("15"))
    assert c == Decimal("0.4")

    # Monotonic: a tighter limit means a bigger breach
    tighter = concentration_factor(ctx, Decimal("25"), Decimal("15"))
    assert tighter > c


def test_debt_heavy_portfolio_is_not_penalised():
    """
    A 43% government bond is a large position but not idiosyncratic risk.
    Counting it would tag a deliberately conservative portfolio as concentrated.
    """
    ctx = _concentrated_portfolio()
    assert max_single_holding_weight(ctx) == Decimal("21.0000")  # HDFC, not the bond


def test_concentration_clamped_to_one():
    ctx = _concentrated_portfolio()
    c = concentration_factor(ctx, Decimal("1"), Decimal("1"))
    assert c == Decimal("1")


def test_concentration_all_cash_portfolio_no_sectors():
    """
    No classified sectors and no risk-bearing holdings -> no premium, no raise.
    A 100% liquid-fund portfolio is many things, but it is not concentrated in
    the sense this premium prices.
    """
    holdings = [_holding("h1", "Liquid Fund", "cash", None, "500000", "100.0000")]
    ctx = _portfolio(holdings, "500000")
    assert max_single_holding_weight(ctx) == Decimal("0")
    assert concentration_factor(ctx, Decimal("30"), Decimal("15")) == Decimal("0")


def test_concentration_zero_threshold_guardrail():
    ctx = _concentrated_portfolio()
    # Must not raise ZeroDivisionError - mirrors prioritiser's zero-threshold branch
    assert concentration_factor(ctx, Decimal("0"), Decimal("0")) == Decimal("1")


def test_concentration_changes_risk_not_return():
    """The premium moves volatility only - expected return is untouched."""
    a = default_assumptions()
    weights = {"equity": 0.57, "debt": 0.43}

    concentrated = WealthProcess.from_weights(weights, a, Decimal("0.4"))
    clean = WealthProcess.from_weights(weights, a, Decimal("0"))

    assert concentrated.m_p == clean.m_p
    assert concentrated.sigma_adj > clean.sigma_adj


def test_deconcentration_helps_when_goal_is_reachable():
    """
    The reason the premium exists: for a client on track (target at or below the
    median outcome), de-concentrating raises P(goal) even though asset-class
    weights are unchanged.
    """
    a = default_assumptions()
    weights = {"equity": 0.57, "debt": 0.43}
    concentrated = WealthProcess.from_weights(weights, a, Decimal("0.4"))
    clean = WealthProcess.from_weights(weights, a, Decimal("0"))

    w0, contrib = Decimal("2000000"), [Decimal("200000")] * 15
    median = project_analytic(clean, w0, contrib, Decimal("1")).median

    for factor in ("0.5", "0.7", "0.9"):
        target = (median * Decimal(factor)).quantize(Decimal("1"))
        p_conc = project_analytic(concentrated, w0, contrib, target).probability
        p_clean = project_analytic(clean, w0, contrib, target).probability
        assert p_clean > p_conc, f"de-concentration failed to help at {factor} of median"


def test_risk_seeking_crossover_above_the_median():
    """
    DOCUMENTED HAZARD - not a bug, a true property of the model.

    For a target ABOVE the median outcome (a client who is behind), extra
    volatility RAISES P(goal), so de-concentrating LOWERS it. Mean-preserving
    spreads move probability mass past a far-away target.

    Consequence for TICKET-4 / TICKET-7: raw delta-P must NOT be the sole basis
    for proposing or ranking actions, or the queue will happily recommend more
    concentration for exactly the clients who can least afford it. This test pins
    the behaviour so downstream work cannot be surprised by it.
    """
    a = default_assumptions()
    weights = {"equity": 0.57, "debt": 0.43}
    concentrated = WealthProcess.from_weights(weights, a, Decimal("0.4"))
    clean = WealthProcess.from_weights(weights, a, Decimal("0"))

    w0, contrib = Decimal("2000000"), [Decimal("200000")] * 15
    median = project_analytic(clean, w0, contrib, Decimal("1")).median
    stretch = (median * Decimal("1.15")).quantize(Decimal("1"))

    p_conc = project_analytic(concentrated, w0, contrib, stretch).probability
    p_clean = project_analytic(clean, w0, contrib, stretch).probability

    assert p_conc > p_clean, (
        "Expected the risk-seeking reversal above the median. If this now fails, "
        "the model changed and TICKET-4's guardrail assumptions must be revisited."
    )


# =====================================================================
# 3. Lognormal calibration
# =====================================================================

def test_lognormal_calibration_roundtrip():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 1.0}, a)
    # E[G] = exp(mu + sigma^2/2) must recover a
    assert math.exp(p.mu_log + p.sigma_log ** 2 / 2) == pytest.approx(p.a, abs=1e-12)


def test_lognormal_params_from_moments():
    mu, sigma = lognormal_params(100.0, 400.0)   # mean 100, var 400
    assert math.exp(mu + sigma ** 2 / 2) == pytest.approx(100.0, abs=1e-9)
    var = (math.exp(sigma ** 2) - 1) * math.exp(2 * mu + sigma ** 2)
    assert var == pytest.approx(400.0, abs=1e-6)


def test_norm_cdf_and_ppf_are_inverse():
    for q in (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99):
        assert norm_cdf(norm_ppf(q)) == pytest.approx(q, abs=1e-12)


# =====================================================================
# 4. Terminal wealth moments
# =====================================================================

def test_terminal_moments_no_contributions():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)
    mean, var = p.terminal_moments(1_000_000.0, [0.0] * 10)
    assert mean == pytest.approx(1_000_000.0 * p.a ** 10, rel=1e-12)
    assert var > 0


def test_terminal_moments_zero_horizon():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 1.0}, a)
    mean, var = p.terminal_moments(500_000.0, [])
    assert mean == 500_000.0
    assert var == 0.0


def test_terminal_moments_match_mc():
    """The exact moments (step 4) validated against simulation."""
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)

    w0, T = 1_000_000.0, 15
    contrib = [120_000.0] * T
    mean, var = p.terminal_moments(w0, contrib)

    sample = simulate_terminal_wealth(p, w0, contrib, seed=42, n_paths=200_000)
    assert float(sample.mean()) == pytest.approx(mean, rel=0.01)
    assert float(sample.var()) == pytest.approx(var, rel=0.05)


# =====================================================================
# 5. Analytic vs Monte Carlo
# =====================================================================

def test_analytic_exact_when_no_contributions():
    """
    With no contributions terminal wealth IS lognormal, so the analytic path is
    exact rather than an approximation. MC must agree within sampling error.
    """
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)

    w0, tgt, T = Decimal("2000000"), Decimal("8000000"), 20
    zero = [Decimal("0")] * T

    an = project_analytic(p, w0, zero, tgt)
    mc = project_monte_carlo(p, w0, zero, tgt, seed=7, n_paths=200_000)

    assert abs(float(an.probability) - float(mc.probability)) < 0.01


def test_analytic_and_mc_agree_with_contributions():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)

    w0, tgt, T = Decimal("2000000"), Decimal("30000000"), 22
    contrib = [Decimal("240000")] * T

    an = project_analytic(p, w0, contrib, tgt)
    mc = project_monte_carlo(p, w0, contrib, tgt, seed=99, n_paths=100_000)

    assert abs(float(an.probability) - float(mc.probability)) < 0.02


def test_projection_percentiles_ordered():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)
    proj = project_analytic(p, Decimal("1000000"), [Decimal("100000")] * 10, Decimal("5000000"))
    assert proj.p5 < proj.median < proj.p95
    assert Decimal("0") <= proj.probability <= Decimal("1")


# =====================================================================
# 6. Determinism
# =====================================================================

def test_determinism_same_seed():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, a)
    seed = derive_seed("snap-1", "fingerprint-abc")

    args = (p, Decimal("2000000"), [Decimal("200000")] * 12, Decimal("12000000"))
    first = project_monte_carlo(*args, seed=seed, n_paths=20_000)
    second = project_monte_carlo(*args, seed=seed, n_paths=20_000)

    assert first.probability == second.probability
    assert first.median == second.median
    assert first.p5 == second.p5 and first.p95 == second.p95


def test_derive_seed_fits_in_a_signed_int64():
    """
    The seed is persisted as BigInteger (signed). An unsigned 8-byte digest
    overflows it about half the time - a failure that no in-memory test can
    see, and that only surfaces on the first real insert.
    """
    limit = 2 ** 63 - 1
    for i in range(2000):
        seed = derive_seed(f"snapshot-{i}", f"fingerprint-{i}")
        assert 0 <= seed <= limit, f"seed {seed} does not fit in a signed int64"


def test_derive_seed_stable_and_sensitive():
    assert derive_seed("a", "b") == derive_seed("a", "b")
    assert derive_seed("a", "b") != derive_seed("a", "c")
    assert derive_seed("a", "b") != derive_seed("x", "b")


def test_different_fingerprint_changes_draw():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 1.0}, a)
    args = (p, Decimal("1000000"), [Decimal("0")] * 10, Decimal("2500000"))

    one = project_monte_carlo(*args, seed=derive_seed("s", "fp-1"), n_paths=20_000)
    two = project_monte_carlo(*args, seed=derive_seed("s", "fp-2"), n_paths=20_000)
    assert one.median != two.median


# =====================================================================
# 7. Edge cases
# =====================================================================

def test_zero_volatility_is_deterministic():
    a = default_assumptions()
    zero_vol = type(a)(
        assumption_set_id="zero-vol",
        version=1,
        expected_returns={"debt": Decimal("7.0")},
        volatilities={"debt": Decimal("0.0")},
        correlations={},
        concentration_k=Decimal("0.5"),
    )
    p = WealthProcess.from_weights({"debt": 1.0}, zero_vol)
    assert p.sigma_log == 0.0

    proj = project_analytic(p, Decimal("1000000"), [Decimal("0")] * 10, Decimal("1500000"))
    # 1e6 * 1.07^10 = 1,967,151 > 1.5e6 -> certain
    assert proj.probability == Decimal("1.0000")


def test_zero_portfolio_value_does_not_raise():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 1.0}, a)
    proj = project_analytic(p, Decimal("0"), [Decimal("0")] * 10, Decimal("1000000"))
    assert proj.probability == Decimal("0.0000")


def test_unreachable_target_does_not_underflow():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 1.0}, a)
    proj = project_analytic(p, Decimal("100000"), [Decimal("0")] * 5, Decimal("10000000000"))
    assert proj.probability == Decimal("0.0000")
    assert proj.median > Decimal("0")


def test_target_already_met():
    a = default_assumptions()
    p = WealthProcess.from_weights({"equity": 0.5, "debt": 0.5}, a)
    proj = project_analytic(p, Decimal("10000000"), [Decimal("0")] * 5, Decimal("1000000"))
    assert proj.probability > Decimal("0.99")


def test_empty_weights_rejected():
    a = default_assumptions()
    with pytest.raises(ValueError):
        WealthProcess.from_weights({}, a)


# =====================================================================
# 8. Purity
# =====================================================================

def test_scenario_package_is_pure():
    """
    The module must import with no DB running and pull in no ORM.

    Run in a subprocess: this test file itself imports app.models transitively
    via the other engine tests, so an in-process sys.modules check would be
    meaningless.
    """
    code = (
        "import sys;"
        "import app.engine.scenario.projection, app.engine.scenario.simulator;"
        "bad=[m for m in sys.modules if m.startswith(('sqlalchemy','app.models','app.services'))];"
        "assert not bad, bad;"
        "print('pure')"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "pure" in result.stdout
