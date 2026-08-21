"""
Unit tests for triage ranking (TICKET-7).

The ranking is the product's central claim, so it was extracted into a pure
module and is tested directly. What is NOT covered here is the query layer -
scoping, latest-run resolution, joins - which needs a database.
"""

from datetime import date
from decimal import Decimal

import pytest

import app.engine.rules  # noqa: F401
from app.engine.contracts import GoalContext, HoldingContext, PortfolioContext
from app.engine.metrics.aggregator import MetricsAggregator
from app.engine.scenario import goal_pass as gp
from app.engine.scenario.assumptions import default_assumptions
from app.engine.triage import (
    DELTA_NORMALISATION,
    TriageInput,
    rank_clients,
    score_client,
)
from seeds import demo_data as dd


DEFAULT_CAP = Decimal("10000000")


def _client(
    investor_id="i1",
    probability="0.5",
    delta=None,
    value="2000000",
    eligible=None,
    reason=None,
):
    return TriageInput(
        investor_id=investor_id,
        client_code=investor_id.upper(),
        full_name=f"Client {investor_id}",
        risk_category="moderate",
        portfolio_value=Decimal(value),
        probability=Decimal(probability) if probability is not None else None,
        best_delta_probability=Decimal(delta) if delta is not None else None,
        has_eligible_move=(delta is not None) if eligible is None else eligible,
        unranked_reason=reason,
    )


# =====================================================================
# 1. Components
# =====================================================================

def test_goal_risk_is_the_complement_of_probability():
    score = score_client(_client(probability="0.87"))
    assert score.goal_risk == Decimal("0.1300")


def test_recoverable_normalises_against_ten_points():
    """A 10pp recovery is full marks; 5pp is half."""
    assert DELTA_NORMALISATION == Decimal("0.10")
    assert score_client(_client(delta="0.10")).recoverable == Decimal("1.0000")
    assert score_client(_client(delta="0.05")).recoverable == Decimal("0.5000")


def test_recoverable_is_clamped_at_one():
    assert score_client(_client(delta="0.40")).recoverable == Decimal("1.0000")


def test_recoverable_is_zero_without_an_eligible_move():
    """
    A move that raises volatility is never eligible, so its delta must not leak
    into the ranking as recoverable value.
    """
    score = score_client(_client(delta="0.08", eligible=False))
    assert score.recoverable == Decimal("0")


def test_recoverable_is_zero_for_a_negative_delta():
    assert score_client(_client(delta="-0.05")).recoverable == Decimal("0")


def test_value_at_stake_normalises_against_the_cap():
    score = score_client(_client(value="5000000"), value_cap=DEFAULT_CAP)
    assert score.value_at_stake == Decimal("0.5000")


def test_value_at_stake_is_clamped():
    score = score_client(_client(value="99000000"), value_cap=DEFAULT_CAP)
    assert score.value_at_stake == Decimal("1.0000")


def test_zero_value_cap_does_not_divide_by_zero():
    score = score_client(_client(), value_cap=Decimal("0"))
    assert score.value_at_stake == Decimal("0")


def test_score_is_the_weighted_blend():
    # goal_risk 0.5, recoverable 0.5, value 0.2
    # 100 * (0.50*0.5 + 0.30*0.5 + 0.20*0.2) = 100 * (0.25+0.15+0.04) = 44.00
    score = score_client(_client(probability="0.5", delta="0.05", value="2000000"))
    assert score.triage_score == Decimal("44.00")


# =====================================================================
# 2. Unranked clients (PRD M6)
# =====================================================================

def test_client_without_a_projection_is_unranked_not_zero():
    """
    Scoring them zero would read as "on track" when it means "we have no idea".
    """
    score = score_client(_client(probability=None))
    assert score.is_ranked is False
    assert score.triage_score is None
    assert score.goal_risk is None
    assert score.unranked_reason


def test_unranked_reason_is_preserved():
    score = score_client(_client(probability=None, reason="No active goal."))
    assert score.unranked_reason == "No active goal."


def test_unranked_clients_are_returned_never_dropped():
    ordered = rank_clients([
        _client("a", probability="0.9"),
        _client("b", probability=None),
        _client("c", probability="0.2"),
    ])
    assert len(ordered) == 3
    assert [s.investor_id for s in ordered if not s.is_ranked] == ["b"]


def test_unranked_clients_sort_after_ranked_ones():
    ordered = rank_clients([
        _client("unranked", probability=None),
        _client("ranked", probability="0.99"),
    ])
    assert ordered[0].investor_id == "ranked"
    assert ordered[-1].investor_id == "unranked"
    assert ordered[-1].is_ranked is False


# =====================================================================
# 3. Ordering
# =====================================================================

def test_more_at_risk_ranks_higher():
    ordered = rank_clients([
        _client("on_track", probability="0.95"),
        _client("at_risk", probability="0.15"),
    ])
    assert ordered[0].investor_id == "at_risk"


def test_recoverability_breaks_between_equal_risk():
    ordered = rank_clients([
        _client("no_fix", probability="0.40", delta=None),
        _client("fixable", probability="0.40", delta="0.09"),
    ])
    assert ordered[0].investor_id == "fixable"


def test_unrecoverable_client_still_ranks_high():
    """
    PRD Q4. A client badly off track with no eligible move scores zero on
    recoverability but full marks on goal risk. They need a conversation about
    the goal itself, not a trade - so they must not vanish.
    """
    ordered = rank_clients([
        _client("hopeless", probability="0.05", delta=None, value="2000000"),
        _client("comfortable", probability="0.92", delta="0.10", value="2000000"),
    ])
    assert ordered[0].investor_id == "hopeless"


def test_value_does_not_dominate_the_ranking():
    """
    A big portfolio comfortably on track must not outrank a small one in
    trouble, or the queue silently becomes an AUM sort.
    """
    ordered = rank_clients([
        _client("big_and_fine", probability="0.95", value="50000000"),
        _client("small_and_stuck", probability="0.10", value="500000"),
    ])
    assert ordered[0].investor_id == "small_and_stuck"


def test_ranking_is_deterministic():
    clients = [
        _client("a", probability="0.3", delta="0.02"),
        _client("b", probability="0.6", delta="0.08"),
        _client("c", probability=None),
    ]
    first = [s.investor_id for s in rank_clients(clients)]
    second = [s.investor_id for s in rank_clients(clients)]
    assert first == second


def test_empty_book_returns_empty():
    assert rank_clients([]) == []


# =====================================================================
# 4. The claim, on the seeded book
# =====================================================================

def _seeded_probability(investor):
    rows = dd.holding_rows(investor)
    holdings = [
        HoldingContext(f"h{i}", r["instrument_code"], r["instrument"]["name"],
                       r["instrument"]["asset_class"], r["instrument"]["sector"],
                       r["current_value"], r["invested_value"], r["weight_pct"])
        for i, r in enumerate(rows)
    ]
    total = dd.portfolio_total(investor)
    context = PortfolioContext("p", "s", dd.AS_OF_DATE, total, total,
                               dd.cash_balance(investor), holdings)
    MetricsAggregator.calculate_aggregates(context)

    goal_spec = investor["goal"]
    horizon = max(0, round((goal_spec["target_date"] - date.today()).days / 365.25))
    goal = GoalContext("g", investor["client_code"], goal_spec["goal_type"],
                       Decimal(goal_spec["target_amount"]), goal_spec["target_date"],
                       horizon, Decimal(goal_spec["annual_contribution"]), 1)

    result = gp.run_goal_pass(
        portfolio=context, goal=goal, assumptions=default_assumptions(),
        findings=[], seed=1,
        max_sector_pct=Decimal(str(dd.resolved_params(
            investor["risk_category"], "SECTOR_CONCENTRATION")["max_sector_pct"])),
        max_single_pct=Decimal(str(dd.resolved_params(
            investor["risk_category"], "SINGLE_STOCK_CONCENTRATION")["max_single_instrument_pct"])),
    )
    assert result.succeeded, investor["client_code"]
    return result.projection.probability, total


def test_seeded_book_ranks_and_surfaces_clients_severity_cannot_see():
    """
    THE CLAIM, ASSERTED.

    Rank the seeded book by recoverable goal risk and check that clients who
    breach NOTHING - and are therefore invisible to the severity queue, which
    scores them zero - still reach the top of the triage queue.

    If this ever fails, the goal layer has stopped adding information over the
    rules engine and the epic's premise needs revisiting.
    """
    clients = []
    findings_by_code = {}

    for investor in dd.DEMO_INVESTORS:
        probability, total = _seeded_probability(investor)
        findings_by_code[investor["client_code"]] = len(investor["expected_rules"])
        clients.append(
            TriageInput(
                investor_id=investor["client_code"],
                client_code=investor["client_code"],
                full_name=investor["full_name"],
                risk_category=investor["risk_category"],
                portfolio_value=total,
                probability=probability,
                best_delta_probability=None,
                has_eligible_move=False,
            )
        )

    ordered = rank_clients(clients)
    assert len(ordered) == len(dd.DEMO_INVESTORS)
    assert all(s.is_ranked for s in ordered)

    top_five = [s.investor_id for s in ordered[:5]]
    invisible_to_severity = [c for c in top_five if findings_by_code[c] == 0]

    assert len(invisible_to_severity) >= 2, (
        f"top five {top_five} contains only {len(invisible_to_severity)} clients "
        "that breach nothing - the goal layer is adding little over severity"
    )


def test_seeded_book_scores_descend():
    clients = []
    for investor in dd.DEMO_INVESTORS:
        probability, total = _seeded_probability(investor)
        clients.append(TriageInput(
            investor_id=investor["client_code"], client_code=investor["client_code"],
            full_name=investor["full_name"], risk_category=investor["risk_category"],
            portfolio_value=total, probability=probability,
        ))

    scores = [s.triage_score for s in rank_clients(clients)]
    assert scores == sorted(scores, reverse=True)


# =====================================================================
# 5. Purity
# =====================================================================

def test_triage_module_is_pure():
    import subprocess
    import sys

    code = (
        "import sys, app.engine.triage;"
        "bad=[m for m in sys.modules if m.startswith(('sqlalchemy','app.models','app.services'))];"
        "assert not bad, bad; print('pure')"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "pure" in result.stdout
