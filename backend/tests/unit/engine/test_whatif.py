"""What-if simulator: apply changes to a copy and diff before/after runs."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import RuleCode
from app.engine.simulator.whatif import SimulationError, apply_changes, simulate

from .conftest import (
    NOW,
    build_config,
    demo1_sector_concentration,
    demo2_idle_cash,
    make_ctx,
    make_fund,
    make_holding,
    make_investor,
)


def sector_book():
    return make_ctx(
        [
            make_holding("HDFC Bank", 420000, sector="Financial services"),
            make_holding("ICICI Bank", 260000, sector="Financial services"),
            make_holding("SBI Cards", 160000, sector="Financial services"),
            make_holding("Infosys", 300000, sector="Information Technology"),
            make_holding("Reliance", 260000, sector="Energy"),
            make_fund("Flexi Cap Fund", 600000, amc="PPFAS"),
        ]
    )


# ---------------------------------------------------------------------------
# apply_changes
# ---------------------------------------------------------------------------
def test_apply_changes_never_mutates_the_input():
    ctx = sector_book()
    before_values = [h.current_value for h in ctx.holdings]

    apply_changes(ctx, [{"action": "sell", "holding_id": "hold-hdfc-bank", "amount": 100000}])

    assert [h.current_value for h in ctx.holdings] == before_values
    assert ctx.cash_balance == Decimal("0")


def test_selling_moves_value_into_cash():
    ctx = sector_book()
    out = apply_changes(
        ctx, [{"action": "sell", "holding_id": "hold-hdfc-bank", "amount": 100000}]
    )
    hdfc = next(h for h in out.holdings if h.id == "hold-hdfc-bank")

    assert hdfc.current_value == Decimal("320000")
    assert out.cash_balance == Decimal("100000")


def test_selling_everything_removes_the_position():
    out = apply_changes(
        sector_book(), [{"action": "sell", "instrument_id": "inst-hdfc-bank", "amount": "all"}]
    )

    assert "hold-hdfc-bank" not in {h.id for h in out.holdings}
    assert out.cash_balance == Decimal("420000")


def test_selling_more_than_held_is_capped_at_the_position():
    out = apply_changes(
        sector_book(), [{"action": "sell", "holding_id": "hold-sbi-cards", "amount": 999999}]
    )
    assert out.cash_balance == Decimal("160000")


def test_buying_draws_from_cash():
    ctx = make_ctx([make_holding("Infosys", 300000)], cash=200000)
    out = apply_changes(
        ctx, [{"action": "buy", "instrument_id": "inst-infosys", "amount": 150000}]
    )

    assert out.holdings[0].current_value == Decimal("450000")
    assert out.cash_balance == Decimal("50000")


def test_buying_beyond_the_cash_balance_is_refused():
    ctx = make_ctx([make_holding("Infosys", 300000)], cash=100000)
    with pytest.raises(SimulationError):
        apply_changes(ctx, [{"action": "buy", "instrument_id": "inst-infosys", "amount": 500000}])


def test_set_cash_replaces_the_balance():
    out = apply_changes(sector_book(), [{"action": "set_cash", "amount": 75000}])
    assert out.cash_balance == Decimal("75000")


def test_unknown_holding_and_action_are_refused():
    with pytest.raises(SimulationError):
        apply_changes(sector_book(), [{"action": "sell", "holding_id": "nope", "amount": 1}])
    with pytest.raises(SimulationError):
        apply_changes(sector_book(), [{"action": "teleport", "amount": 1}])


# ---------------------------------------------------------------------------
# simulate
# ---------------------------------------------------------------------------
def test_trimming_a_sector_resolves_the_insight_and_lifts_health():
    investor = make_investor()
    config = build_config(investor)
    result = simulate(
        sector_book(),
        investor,
        config,
        [
            {"action": "sell", "holding_id": "hold-hdfc-bank", "amount": 250000},
            {"action": "buy", "instrument_id": "inst-flexi-cap-fund", "amount": 250000},
        ],
        now=NOW,
    )

    before_codes = {s.rule_code for s in result.before.scored}
    after_codes = {s.rule_code for s in result.after.scored}

    assert RuleCode.SECTOR_CONCENTRATION.value in before_codes
    assert RuleCode.SECTOR_CONCENTRATION.value not in after_codes
    assert result.health_after > result.health_before
    assert result.health_delta > Decimal("0")
    assert any("SECTOR_CONCENTRATION" in f for f in result.resolved_fingerprints)


def test_deploying_idle_cash_resolves_the_opportunity():
    investor = make_investor()
    ctx = demo2_idle_cash()
    result = simulate(
        ctx,
        investor,
        build_config(investor),
        [
            {"action": "set_cash", "amount": 0},
            {"action": "sell", "holding_id": "hold-sbi-liquid-fund", "amount": "all"},
        ],
        now=NOW,
    )

    assert RuleCode.IDLE_CASH.value in {s.rule_code for s in result.before.scored}
    idle_after = [s for s in result.after.scored if s.rule_code == RuleCode.IDLE_CASH.value]
    assert idle_after == []


def test_simulation_summary_is_ready_for_the_ui():
    investor = make_investor()
    result = simulate(
        sector_book(),
        investor,
        build_config(investor),
        [{"action": "sell", "holding_id": "hold-hdfc-bank", "amount": 200000}],
        now=NOW,
    )
    summary = result.summary()

    assert set(summary) >= {
        "health_before",
        "health_after",
        "health_delta",
        "insights_before",
        "insights_after",
        "resolved",
        "introduced",
        "amount_at_risk_delta",
    }
    assert summary["health_delta"] == result.health_after - result.health_before


def test_simulating_nothing_changes_nothing():
    investor = make_investor()
    config = build_config(investor)
    result = simulate(sector_book(), investor, config, [], now=NOW)

    assert result.health_delta == Decimal("0")
    assert result.resolved_fingerprints == []
    assert result.new_fingerprints == []


def test_simulation_never_touches_the_original_snapshot():
    investor = make_investor()
    ctx = demo1_sector_concentration()
    total_before = ctx.total_current_value

    simulate(
        ctx,
        investor,
        build_config(investor),
        [{"action": "sell", "holding_id": "hold-hdfc-bank", "amount": 400000}],
        now=NOW,
    )
    assert ctx.total_current_value == total_before
    assert ctx.cash_balance == Decimal("0")
