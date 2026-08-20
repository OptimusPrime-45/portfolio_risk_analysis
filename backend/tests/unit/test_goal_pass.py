"""
Unit tests for the goal pass and run fingerprint (TICKET-6).

TICKET-6 is the keystone, and most of it is database wiring that cannot run
here. So the parts that CAN be wrong independently of Postgres were extracted
into pure modules and are tested directly:

  * app/engine/fingerprint.py       - what makes an assumption edit produce a
                                      new, diffable run (Demo Scenario 15)
  * app/engine/scenario/goal_pass.py - the second pass itself, including every
                                      way it can decline to produce a number

What remains untested until a database exists is the persistence: whether the
rows insert, the FKs hold, and the projection round-trips through the API.
"""

from datetime import date
from decimal import Decimal

import pytest

import app.engine.rules  # noqa: F401
from app.engine.contracts import (
    GoalContext,
    HoldingContext,
    InvestorContext,
    PortfolioContext,
    ResolvedConfig,
)
from app.engine.fingerprint import compose_run_fingerprint, goal_fingerprint_payload
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.rules.sector_concentration import SectorConcentrationRule
from app.engine.scenario import goal_pass as gp
from app.engine.scenario.assumptions import default_assumptions, scaled_assumptions
from app.engine.scenario.seeding import derive_seed
from seeds import demo_data as dd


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

def _h(hid, name, ac, sector, value, weight):
    return HoldingContext(hid, f"i-{hid}", name, ac, sector,
                          Decimal(value), Decimal(value), Decimal(weight))


def _ctx(holdings, total, cash="0"):
    c = PortfolioContext("p1", "s1", date(2026, 8, 21), Decimal(total),
                         Decimal(total), Decimal(cash), holdings)
    MetricsAggregator.calculate_aggregates(c)
    return c


def _concentrated():
    return _ctx([
        _h("h1", "HDFC Bank", "equity", "Financial Services", "280000", "14.0000"),
        _h("h2", "ICICI Bank", "equity", "Financial Services", "280000", "14.0000"),
        _h("h3", "SBI Cards", "equity", "Financial Services", "280000", "14.0000"),
        _h("h4", "TCS", "equity", "Technology", "160000", "8.0000"),
        _h("h5", "Sun Pharma", "equity", "Healthcare", "100000", "5.0000"),
        _h("h6", "Gilt Fund", "debt", None, "800000", "40.0000"),
        _h("h7", "Liquid Fund", "cash", None, "100000", "5.0000"),
    ], "2000000", cash="100000")


def _goal(target="30000000", horizon=22, contribution="240000"):
    return GoalContext("g1", "inv-1", "retirement", Decimal(target),
                       date(2048, 8, 21), horizon, Decimal(contribution), 1)


def _findings(context):
    return SectorConcentrationRule().evaluate(
        context,
        InvestorContext("inv-1", "moderate", "affluent"),
        ResolvedConfig("SECTOR_CONCENTRATION", {"max_sector_pct": MAX_SECTOR},
                       7, None, "fp", "risk_category:moderate"),
    )


#: Sentinel so an EXPLICIT None (the state under test) is not mistaken for
#: "use the default".
_UNSET = object()


def _run(context=_UNSET, goal=_UNSET, assumptions=_UNSET, findings=_UNSET, seed=1234, **kwargs):
    context = _concentrated() if context is _UNSET else context
    return gp.run_goal_pass(
        portfolio=context,
        goal=_goal() if goal is _UNSET else goal,
        assumptions=default_assumptions() if assumptions is _UNSET else assumptions,
        findings=_findings(context) if findings is _UNSET else findings,
        seed=seed,
        max_sector_pct=MAX_SECTOR,
        max_single_pct=MAX_SINGLE,
        model_allocation=MODEL,
        **kwargs,
    )


# =====================================================================
# 1. The happy path
# =====================================================================

def test_goal_pass_produces_projection_and_priced_candidates():
    result = _run()

    assert result.succeeded
    assert result.projection is not None
    assert Decimal("0") <= result.projection.probability <= Decimal("1")
    assert result.projection.p5 < result.projection.median < result.projection.p95
    assert result.priced_candidates, "sector breach should yield a candidate"
    assert result.best is not None
    assert result.best.eligible


def test_projection_carries_its_assumption_set():
    """PRD M2 - every probability must resolve to a named assumption set."""
    assumptions = default_assumptions()
    result = _run(assumptions=assumptions)
    assert result.projection.assumption_set_id == assumptions.assumption_set_id


def test_analytic_is_the_default_method():
    """Book-wide ranking needs the fast, sampling-noise-free path."""
    assert _run().projection.method == "analytic"


def test_monte_carlo_path_available_for_detail_view():
    result = _run(monte_carlo=True, n_paths=20_000)
    assert result.projection.method == "monte_carlo"
    assert result.projection.n_paths == 20_000


# =====================================================================
# 2. Every way it declines to produce a number
# =====================================================================
# A projection that cannot be computed must NOT fail the run. The rules half
# still produced real insights; losing them would be the worse outcome.

def test_no_goal_is_a_named_state_not_a_crash():
    result = _run(goal=None)
    assert result.status == gp.STATUS_NO_GOAL
    assert result.projection is None
    assert result.note and "goal" in result.note.lower()


def test_no_assumptions_is_a_named_state():
    result = _run(assumptions=None)
    assert result.status == gp.STATUS_NO_ASSUMPTIONS
    assert result.projection is None
    assert result.note


def test_empty_portfolio_is_a_named_state():
    result = _run(context=_ctx([], "0"))
    assert result.status == gp.STATUS_EMPTY_PORTFOLIO
    assert result.projection is None


def test_unpriceable_asset_class_is_a_named_state():
    """
    Unmapped instruments are bucketed as "Unclassified" upstream (Readme S17)
    and legitimately have no assumption. The honest answer is "we cannot price
    this", not a silent zero that would understate risk.
    """
    context = _ctx([
        _h("h1", "Mystery Holding", "Unclassified", None, "1000000", "50.0000"),
        _h("h2", "Gilt Fund", "debt", None, "1000000", "50.0000"),
    ], "2000000")

    result = _run(context=context, findings=[])
    assert result.status == gp.STATUS_UNPRICEABLE
    assert result.projection is None
    assert "Unclassified" in result.note


@pytest.mark.parametrize("status", [
    gp.STATUS_NO_GOAL, gp.STATUS_NO_ASSUMPTIONS,
    gp.STATUS_EMPTY_PORTFOLIO, gp.STATUS_UNPRICEABLE,
])
def test_every_failure_status_carries_a_note(status):
    """A blank number the advisor cannot explain is worse than a stated reason."""
    results = {
        gp.STATUS_NO_GOAL: _run(goal=None),
        gp.STATUS_NO_ASSUMPTIONS: _run(assumptions=None),
        gp.STATUS_EMPTY_PORTFOLIO: _run(context=_ctx([], "0")),
        gp.STATUS_UNPRICEABLE: _run(
            context=_ctx([_h("h1", "X", "Unclassified", None, "100", "100.0000")], "100"),
            findings=[],
        ),
    }
    result = results[status]
    assert result.status == status
    assert result.note
    assert not result.succeeded


# =====================================================================
# 3. Determinism (PRD M4)
# =====================================================================

def test_same_seed_same_probability():
    first = _run(seed=99, monte_carlo=True, n_paths=20_000)
    second = _run(seed=99, monte_carlo=True, n_paths=20_000)
    assert first.projection.probability == second.projection.probability
    assert first.projection.median == second.projection.median


def test_different_seed_changes_the_simulation():
    first = _run(seed=1, monte_carlo=True, n_paths=20_000)
    second = _run(seed=2, monte_carlo=True, n_paths=20_000)
    assert first.projection.median != second.projection.median


# =====================================================================
# 4. The fingerprint - what makes Demo Scenario 15 work
# =====================================================================

def _payload(assumption_set):
    from app.services.assumption_service import AssumptionService
    return AssumptionService.fingerprint_payload(assumption_set)


def test_fingerprint_is_stable_for_identical_inputs():
    a = compose_run_fingerprint(["x", "y"], {"k": "0.5"}, {"g": "1"})
    b = compose_run_fingerprint(["x", "y"], {"k": "0.5"}, {"g": "1"})
    assert a == b


def test_fingerprint_ignores_config_ordering():
    """Two runs with the same configs in a different order are the same run."""
    assert compose_run_fingerprint(["x", "y"]) == compose_run_fingerprint(["y", "x"])


def test_fingerprint_ignores_dict_key_ordering():
    a = compose_run_fingerprint(["x"], {"a": 1, "b": 2})
    b = compose_run_fingerprint(["x"], {"b": 2, "a": 1})
    assert a == b


def test_changing_an_assumption_changes_the_fingerprint():
    """
    THE DEMO'S CLOSING SCENE. Lower the equity return, re-run, show before/after.
    If the fingerprint did not move, the re-run would silently reuse the old run
    and the comparison would show nothing.
    """
    base = compose_run_fingerprint(["cfg"], {"equity_return": "11.0"})
    lowered = compose_run_fingerprint(["cfg"], {"equity_return": "8.0"})
    assert base != lowered


def test_changing_a_rule_config_changes_the_fingerprint():
    assert compose_run_fingerprint(["cfg-v1"]) != compose_run_fingerprint(["cfg-v2"])


def test_changing_the_goal_changes_the_fingerprint():
    base = compose_run_fingerprint(["cfg"], None, goal_fingerprint_payload(
        "g1", Decimal("30000000"), date(2048, 8, 21), Decimal("240000"), 22))
    raised = compose_run_fingerprint(["cfg"], None, goal_fingerprint_payload(
        "g1", Decimal("35000000"), date(2048, 8, 21), Decimal("240000"), 22))
    assert base != raised


def test_goal_payload_excludes_cosmetic_fields():
    """
    Renaming a goal must not invalidate a run - the label does not change the
    number. The payload only carries inputs that do.
    """
    payload = goal_fingerprint_payload(
        "g1", Decimal("30000000"), date(2048, 8, 21), Decimal("240000"), 22)
    assert set(payload) == {
        "goal_id", "target_amount", "target_date", "annual_contribution", "horizon_years"
    }


def test_run_with_no_goal_still_fingerprints():
    """A run without a goal must still produce a stable, comparable fingerprint."""
    assert compose_run_fingerprint(["cfg"], None, None)


def test_fingerprint_drives_a_different_seed():
    """
    Reproducibility depends on the seed following the fingerprint. If assumptions
    were left out of the fingerprint, two runs with different return
    expectations would share a seed and look identical.
    """
    base = compose_run_fingerprint(["cfg"], {"equity_return": "11.0"})
    lowered = compose_run_fingerprint(["cfg"], {"equity_return": "8.0"})
    assert derive_seed("snap-1", base) != derive_seed("snap-1", lowered)


# =====================================================================
# 5. End to end on the seeded book
# =====================================================================

def _seeded_context(investor):
    rows = dd.holding_rows(investor)
    holdings = [
        HoldingContext(f"h{i}", r["instrument_code"], r["instrument"]["name"],
                       r["instrument"]["asset_class"], r["instrument"]["sector"],
                       r["current_value"], r["invested_value"], r["weight_pct"])
        for i, r in enumerate(rows)
    ]
    total = dd.portfolio_total(investor)
    c = PortfolioContext(f"p-{investor['client_code']}", f"s-{investor['client_code']}",
                         dd.AS_OF_DATE, total, total, dd.cash_balance(investor), holdings)
    MetricsAggregator.calculate_aggregates(c)
    return c


def test_goal_pass_runs_over_the_whole_seeded_book():
    """Every seeded investor must project without error."""
    assumptions = default_assumptions()

    for investor in dd.DEMO_INVESTORS:
        context = _seeded_context(investor)
        goal_spec = investor["goal"]
        horizon = max(0, round((goal_spec["target_date"] - date.today()).days / 365.25))
        goal = GoalContext(
            f"g-{investor['client_code']}", investor["client_code"],
            goal_spec["goal_type"], Decimal(goal_spec["target_amount"]),
            goal_spec["target_date"], horizon,
            Decimal(goal_spec["annual_contribution"]), 1,
        )
        result = gp.run_goal_pass(
            portfolio=context, goal=goal, assumptions=assumptions, findings=[],
            seed=derive_seed(context.snapshot_id, "fp"),
            max_sector_pct=Decimal(str(dd.resolved_params(
                investor["risk_category"], "SECTOR_CONCENTRATION")["max_sector_pct"])),
            max_single_pct=Decimal(str(dd.resolved_params(
                investor["risk_category"], "SINGLE_STOCK_CONCENTRATION")["max_single_instrument_pct"])),
            model_allocation=dd.resolved_params(
                investor["risk_category"], "ASSET_ALLOCATION_MISMATCH")["model_allocation"],
        )
        assert result.succeeded, f"{investor['client_code']}: {result.status} - {result.note}"
        assert Decimal("0") <= result.projection.probability <= Decimal("1")


def test_lowering_the_equity_assumption_lowers_the_book():
    """
    Demo Scenario 15, extended: the admin lowers equity 11% -> 8% and clients
    move toward at-risk. Asserted across the whole seeded book.
    """
    base = default_assumptions()
    lowered = scaled_assumptions(base, Decimal("8.0"), version=2)

    worse = 0
    for investor in dd.DEMO_INVESTORS:
        context = _seeded_context(investor)
        goal_spec = investor["goal"]
        horizon = max(0, round((goal_spec["target_date"] - date.today()).days / 365.25))
        goal = GoalContext("g", investor["client_code"], goal_spec["goal_type"],
                           Decimal(goal_spec["target_amount"]), goal_spec["target_date"],
                           horizon, Decimal(goal_spec["annual_contribution"]), 1)

        def probability(assumptions):
            return gp.run_goal_pass(
                portfolio=context, goal=goal, assumptions=assumptions, findings=[],
                seed=1, max_sector_pct=Decimal("100"), max_single_pct=Decimal("100"),
            ).projection.probability

        if probability(lowered) < probability(base):
            worse += 1

    assert worse >= len(dd.DEMO_INVESTORS) - 1, (
        "lowering the equity return should push almost every client's odds down"
    )


# =====================================================================
# 6. Purity - the goal pass must not drag the ORM into the engine
# =====================================================================

def test_goal_pass_is_pure():
    import subprocess
    import sys

    code = (
        "import sys, app.engine.scenario.goal_pass, app.engine.fingerprint;"
        "bad=[m for m in sys.modules if m.startswith(('sqlalchemy','app.models','app.services'))];"
        "assert not bad, bad; print('pure')"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "pure" in result.stdout
