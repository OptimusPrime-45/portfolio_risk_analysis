"""
Unit tests for the goals and assumptions domain (TICKET-2).

DB-free by design. These cover the three things that can be wrong without a
database: schema validation at the edge, the converters that bridge persisted
rows to the pure scenario engine, and the fingerprint payload that TICKET-6
depends on to make an assumption change produce a NEW, diffable run.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.engine.scenario.process import WealthProcess
from app.engine.scenario.projection import project_analytic
from app.models.assumption import AssumptionEntry, AssumptionSet
from app.models.goal import Goal
from app.schemas.assumption import AssumptionSetCreate
from app.schemas.goal import GoalCreate, GoalType, GoalUpdate
from app.services.assumption_service import AssumptionService
from app.services.goal_service import GoalService


TODAY = date(2026, 8, 21)


# =====================================================================
# Helpers
# =====================================================================

def _goal(target_date=date(2048, 8, 21), amount="30000000", contribution="240000", priority=1):
    return Goal(
        id=uuid.uuid4(),
        investor_id=uuid.uuid4(),
        goal_type="retirement",
        name="Retirement",
        target_amount=Decimal(amount),
        target_date=target_date,
        annual_contribution=Decimal(contribution),
        priority=priority,
        is_active=True,
        created_by=uuid.uuid4(),
    )


def _assumption_set(equity_return="11.0", k="0.5"):
    s = AssumptionSet(
        id=uuid.uuid4(),
        name="Seed defaults",
        version=1,
        concentration_k=Decimal(k),
        correlations_json={
            "equity|debt": "0.15",
            "equity|cash": "0.00",
            "debt|cash": "0.30",
        },
        is_active=True,
        effective_from=datetime.now(timezone.utc),
        created_by=uuid.uuid4(),
    )
    s.entries = [
        AssumptionEntry(id=uuid.uuid4(), asset_class="equity",
                        expected_return_pct=Decimal(equity_return), volatility_pct=Decimal("16.0")),
        AssumptionEntry(id=uuid.uuid4(), asset_class="debt",
                        expected_return_pct=Decimal("7.0"), volatility_pct=Decimal("5.0")),
        AssumptionEntry(id=uuid.uuid4(), asset_class="cash",
                        expected_return_pct=Decimal("5.0"), volatility_pct=Decimal("1.0")),
    ]
    return s


# =====================================================================
# 1. Goal schema validation
# =====================================================================

def test_goal_create_rejects_past_target_date():
    with pytest.raises(ValidationError, match="future"):
        GoalCreate(
            goal_type=GoalType.RETIREMENT,
            target_amount=Decimal("1000000"),
            target_date=date.today() - timedelta(days=1),
        )


def test_goal_create_rejects_today():
    """A zero horizon cannot be projected - reject at the edge."""
    with pytest.raises(ValidationError):
        GoalCreate(
            goal_type=GoalType.HOUSE,
            target_amount=Decimal("1000000"),
            target_date=date.today(),
        )


def test_goal_create_rejects_non_positive_target():
    with pytest.raises(ValidationError):
        GoalCreate(
            goal_type=GoalType.WEALTH,
            target_amount=Decimal("0"),
            target_date=date.today() + timedelta(days=365),
        )


def test_goal_create_rejects_negative_contribution():
    with pytest.raises(ValidationError):
        GoalCreate(
            goal_type=GoalType.WEALTH,
            target_amount=Decimal("1000000"),
            target_date=date.today() + timedelta(days=365),
            annual_contribution=Decimal("-1"),
        )


def test_goal_create_accepts_valid():
    g = GoalCreate(
        goal_type=GoalType.RETIREMENT,
        target_amount=Decimal("30000000"),
        target_date=date.today() + timedelta(days=365 * 22),
        annual_contribution=Decimal("240000"),
    )
    assert g.priority == 1
    assert g.annual_contribution == Decimal("240000")


def test_goal_update_allows_partial():
    u = GoalUpdate(target_amount=Decimal("500000"))
    assert u.model_dump(exclude_unset=True) == {"target_amount": Decimal("500000")}


# =====================================================================
# 2. Assumption schema validation
# =====================================================================

def _valid_entries():
    return [
        {"asset_class": "equity", "expected_return_pct": "11.0", "volatility_pct": "16.0"},
        {"asset_class": "debt", "expected_return_pct": "7.0", "volatility_pct": "5.0"},
    ]


def test_assumption_set_rejects_duplicate_asset_classes():
    entries = _valid_entries() + [
        {"asset_class": "equity", "expected_return_pct": "9.0", "volatility_pct": "14.0"}
    ]
    with pytest.raises(ValidationError, match="Duplicate asset classes"):
        AssumptionSetCreate(name="dup", entries=entries)


def test_assumption_set_rejects_malformed_correlation_key():
    with pytest.raises(ValidationError, match="must be of the form"):
        AssumptionSetCreate(
            name="bad key",
            entries=_valid_entries(),
            correlations={"equity-debt": Decimal("0.15")},
        )


def test_assumption_set_rejects_out_of_range_correlation():
    with pytest.raises(ValidationError, match="between -1 and 1"):
        AssumptionSetCreate(
            name="bad rho",
            entries=_valid_entries(),
            correlations={"equity|debt": Decimal("1.5")},
        )


def test_assumption_set_rejects_correlation_for_unknown_asset_class():
    """A correlation nobody reads is a silent typo, not a harmless extra."""
    with pytest.raises(ValidationError, match="no entry"):
        AssumptionSetCreate(
            name="orphan rho",
            entries=_valid_entries(),
            correlations={"equity|crypto": Decimal("0.2")},
        )


def test_assumption_set_rejects_negative_volatility():
    with pytest.raises(ValidationError):
        AssumptionSetCreate(
            name="neg vol",
            entries=[{"asset_class": "equity", "expected_return_pct": "11.0",
                      "volatility_pct": "-1.0"}],
        )


def test_assumption_set_requires_at_least_one_entry():
    with pytest.raises(ValidationError):
        AssumptionSetCreate(name="empty", entries=[])


def test_assumption_set_accepts_valid():
    s = AssumptionSetCreate(
        name="ok",
        entries=_valid_entries(),
        correlations={"equity|debt": Decimal("0.15")},
    )
    assert s.concentration_k == Decimal("0.5")
    assert len(s.entries) == 2


# =====================================================================
# 3. Goal -> engine contract
# =====================================================================

def test_horizon_years_rounds_to_nearest():
    assert GoalService.horizon_years(date(2048, 8, 21), TODAY) == 22
    assert GoalService.horizon_years(date(2027, 8, 21), TODAY) == 1
    # 11 months must not collapse to zero and report certainty
    assert GoalService.horizon_years(date(2027, 7, 21), TODAY) == 1


def test_horizon_years_never_negative():
    assert GoalService.horizon_years(date(2020, 1, 1), TODAY) == 0
    assert GoalService.horizon_years(TODAY, TODAY) == 0


def test_to_goal_context_maps_fields():
    goal = _goal()
    ctx = GoalService.to_goal_context(goal, TODAY)
    assert ctx.goal_id == str(goal.id)
    assert ctx.target_amount == Decimal("30000000")
    assert ctx.horizon_years == 22
    assert ctx.annual_contribution == Decimal("240000")
    assert ctx.priority == 1


def test_contribution_schedule_length_matches_horizon():
    ctx = GoalService.to_goal_context(_goal(), TODAY)
    schedule = GoalService.contribution_schedule(ctx)
    assert len(schedule) == 22
    assert all(c == Decimal("240000") for c in schedule)


def test_contribution_schedule_empty_for_zero_horizon():
    ctx = GoalService.to_goal_context(_goal(target_date=date(2020, 1, 1)), TODAY)
    assert GoalService.contribution_schedule(ctx) == []


# =====================================================================
# 4. Assumptions -> engine contract
# =====================================================================

def test_to_capital_market_assumptions_maps_entries():
    cma = AssumptionService.to_capital_market_assumptions(_assumption_set())
    assert cma.expected_returns["equity"] == Decimal("11.0")
    assert cma.volatilities["debt"] == Decimal("5.0")
    assert cma.concentration_k == Decimal("0.5")
    assert cma.version == 1


def test_to_capital_market_assumptions_correlations_order_insensitive():
    cma = AssumptionService.to_capital_market_assumptions(_assumption_set())
    assert cma.correlation("equity", "debt") == Decimal("0.15")
    assert cma.correlation("debt", "equity") == Decimal("0.15")
    assert cma.correlation("equity", "equity") == Decimal("1")


def test_missing_correlation_raises_rather_than_defaulting():
    s = _assumption_set()
    s.correlations_json = {"equity|debt": "0.15"}
    cma = AssumptionService.to_capital_market_assumptions(s)
    with pytest.raises(KeyError):
        cma.correlation("equity", "cash")


# =====================================================================
# 5. Fingerprint payload - TICKET-6 depends on this
# =====================================================================

def test_fingerprint_payload_is_stable_for_identical_input():
    a = AssumptionService.fingerprint_payload(_assumption_set())
    b = AssumptionService.fingerprint_payload(_assumption_set())
    # ids differ per instance; everything that affects the maths must not
    a.pop("assumption_set_id")
    b.pop("assumption_set_id")
    assert a == b


def test_fingerprint_payload_changes_when_a_return_changes():
    """
    The linchpin: lowering the equity return must change the fingerprint, or the
    demo's closing scene (11% -> 8% -> re-run -> before/after) silently reuses
    the old run.
    """
    base = AssumptionService.fingerprint_payload(_assumption_set(equity_return="11.0"))
    lowered = AssumptionService.fingerprint_payload(_assumption_set(equity_return="8.0"))
    base.pop("assumption_set_id")
    lowered.pop("assumption_set_id")
    assert base != lowered


def test_fingerprint_payload_changes_when_k_changes():
    base = AssumptionService.fingerprint_payload(_assumption_set(k="0.5"))
    tweaked = AssumptionService.fingerprint_payload(_assumption_set(k="0.75"))
    base.pop("assumption_set_id")
    tweaked.pop("assumption_set_id")
    assert base != tweaked


# =====================================================================
# 6. End to end: persisted shapes drive the engine
# =====================================================================

def test_persisted_shapes_produce_a_projection():
    """
    Proves TICKET-2 and TICKET-1 actually fit together: an ORM assumption set and
    an ORM goal, converted through the service bridges, produce a real
    probability with no database involved.
    """
    cma = AssumptionService.to_capital_market_assumptions(_assumption_set())
    ctx = GoalService.to_goal_context(_goal(), TODAY)

    process = WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, cma)
    projection = project_analytic(
        process,
        Decimal("2000000"),
        GoalService.contribution_schedule(ctx),
        ctx.target_amount,
    )

    assert Decimal("0") <= projection.probability <= Decimal("1")
    assert projection.p5 < projection.median < projection.p95
    assert projection.assumption_set_id == cma.assumption_set_id


def test_lowering_equity_return_lowers_probability():
    """The demo's closing scene, asserted."""
    ctx = GoalService.to_goal_context(_goal(), TODAY)
    contributions = GoalService.contribution_schedule(ctx)

    high = AssumptionService.to_capital_market_assumptions(_assumption_set(equity_return="11.0"))
    low = AssumptionService.to_capital_market_assumptions(_assumption_set(equity_return="8.0"))

    p_high = project_analytic(
        WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, high),
        Decimal("2000000"), contributions, ctx.target_amount,
    ).probability
    p_low = project_analytic(
        WealthProcess.from_weights({"equity": 0.6, "debt": 0.4}, low),
        Decimal("2000000"), contributions, ctx.target_amount,
    ).probability

    assert p_low < p_high
