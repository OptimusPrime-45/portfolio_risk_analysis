"""Scope precedence, key-level merging and config fingerprinting (README 7.3)."""
from __future__ import annotations

from decimal import Decimal

from app.core.constants import RiskCategory, RuleCode, ScopeType, Segment
from app.engine.config_resolver import config_fingerprint, resolve_config, scope_label
from app.engine.contracts import ScoringSettings
from app.engine.defaults import DEFAULT_SCORING_SETTINGS, default_rule_rows

from .conftest import ADVISOR_ID, INVESTOR_ID, build_config, make_investor, override_row

SECTOR = RuleCode.SECTOR_CONCENTRATION.value
SINGLE = RuleCode.SINGLE_STOCK_CONCENTRATION.value


def resolve(rows, investor=None, **kwargs):
    investor = investor or make_investor()
    return resolve_config(rows, DEFAULT_SCORING_SETTINGS, investor, **kwargs)


# ---------------------------------------------------------------------------
# Precedence
# ---------------------------------------------------------------------------
def test_global_is_the_fallback():
    config = resolve(default_rule_rows(include_risk_categories=False))

    cfg = config.rules[SECTOR]
    assert cfg.params["max_sector_pct"] == 30
    assert cfg.source_of("max_sector_pct") == "global"
    assert cfg.source_scope == "global"


def test_risk_category_beats_global():
    investor = make_investor(risk_category=RiskCategory.CONSERVATIVE)
    config = resolve(default_rule_rows(), investor)

    cfg = config.rules[SECTOR]
    assert cfg.params["max_sector_pct"] == 25
    assert cfg.source_of("max_sector_pct") == "risk_category:conservative"


def test_scope_ladder_runs_global_to_investor():
    rows = [
        override_row(SECTOR, {"max_sector_pct": 30}, scope_type=ScopeType.GLOBAL, scope_ref_id=None),
        override_row(
            SECTOR,
            {"max_sector_pct": 28},
            scope_type=ScopeType.RISK_CATEGORY,
            scope_ref_key="moderate",
            scope_ref_id=None,
        ),
        override_row(
            SECTOR,
            {"max_sector_pct": 26},
            scope_type=ScopeType.SEGMENT,
            scope_ref_key=Segment.AFFLUENT.value,
            scope_ref_id=None,
        ),
        override_row(
            SECTOR,
            {"max_sector_pct": 24},
            scope_type=ScopeType.ADVISOR,
            scope_ref_id=ADVISOR_ID,
        ),
        override_row(SECTOR, {"max_sector_pct": 22}, scope_type=ScopeType.INVESTOR),
    ]
    cfg = resolve(rows).rules[SECTOR]

    assert cfg.params["max_sector_pct"] == 22
    assert cfg.source_of("max_sector_pct") == f"investor:{INVESTOR_ID}"


def test_rows_for_another_investor_are_ignored():
    rows = default_rule_rows() + [
        override_row(SECTOR, {"max_sector_pct": 5}, scope_ref_id="someone-else")
    ]
    cfg = resolve(rows).rules[SECTOR]

    assert cfg.params["max_sector_pct"] == 30
    assert cfg.source_of("max_sector_pct") == "risk_category:moderate"


def test_highest_version_wins_inside_one_scope():
    rows = [
        override_row(SECTOR, {"max_sector_pct": 30}, scope_type=ScopeType.GLOBAL, scope_ref_id=None, version=1),
        override_row(SECTOR, {"max_sector_pct": 40}, scope_type=ScopeType.GLOBAL, scope_ref_id=None, version=3),
        override_row(SECTOR, {"max_sector_pct": 35}, scope_type=ScopeType.GLOBAL, scope_ref_id=None, version=2),
    ]
    cfg = resolve(rows).rules[SECTOR]

    assert cfg.params["max_sector_pct"] == 40
    assert cfg.config_version == 3


# ---------------------------------------------------------------------------
# Key-level merge -- the headline requirement of README 7.3
# ---------------------------------------------------------------------------
def test_investor_override_changes_one_key_and_inherits_the_rest():
    investor = make_investor()
    config = build_config(investor, overrides={SECTOR: {"max_sector_pct": 20}})
    cfg = config.rules[SECTOR]

    # The overridden key comes from the investor...
    assert cfg.params["max_sector_pct"] == 20
    assert cfg.source_of("max_sector_pct") == f"investor:{INVESTOR_ID}"

    # ...while everything else on that rule still inherits.
    assert cfg.priority_weight == 8
    assert cfg.source_of("priority_weight") == "global"
    assert cfg.min_opportunity_amount == Decimal("25000")
    assert cfg.source_of("min_opportunity_amount") == "global"

    # ...and other rules are untouched.
    other = config.rules[SINGLE]
    assert other.params["max_single_instrument_pct"] == 15
    assert other.source_of("max_single_instrument_pct") == "risk_category:moderate"


def test_multi_key_rule_merges_key_by_key_not_whole_object():
    """An investor who tunes only idle_cash_amount keeps the profile's idle_cash_pct."""
    config = build_config(
        make_investor(risk_category=RiskCategory.CONSERVATIVE),
        overrides={RuleCode.IDLE_CASH.value: {"idle_cash_amount": 500000}},
    )
    cfg = config.rules[RuleCode.IDLE_CASH.value]

    assert cfg.params["idle_cash_amount"] == 500000
    assert cfg.source_of("idle_cash_amount") == f"investor:{INVESTOR_ID}"
    assert cfg.params["idle_cash_pct"] == 10  # conservative default, still inherited
    assert cfg.source_of("idle_cash_pct") == "risk_category:conservative"


def test_a_null_param_means_inherit_not_unset():
    rows = default_rule_rows() + [override_row(SECTOR, {"max_sector_pct": None})]
    cfg = resolve(rows).rules[SECTOR]

    assert cfg.params["max_sector_pct"] == 30
    assert cfg.source_of("max_sector_pct") == "risk_category:moderate"


def test_priority_weight_and_enabled_flag_can_be_overridden():
    rows = default_rule_rows() + [
        override_row(SECTOR, {}, priority_weight=3, min_opportunity_amount="99000", is_enabled=False)
    ]
    cfg = resolve(rows).rules[SECTOR]

    assert cfg.priority_weight == 3
    assert cfg.min_opportunity_amount == Decimal("99000")
    assert cfg.is_enabled is False
    assert cfg.source_of("priority_weight") == f"investor:{INVESTOR_ID}"


def test_scope_label_formats():
    assert scope_label("global") == "global"
    assert scope_label("risk_category", "moderate") == "risk_category:moderate"
    assert scope_label("investor", None, "abc") == "investor:abc"


def test_every_seeded_rule_resolves():
    config = build_config(make_investor())
    assert set(config.rules) == {c.value for c in RuleCode}
    assert all(cfg.is_enabled for cfg in config.rules.values())


# ---------------------------------------------------------------------------
# Fingerprint
# ---------------------------------------------------------------------------
def test_same_thresholds_hash_the_same_every_time():
    a = build_config(make_investor())
    b = build_config(make_investor())

    assert a.fingerprint == b.fingerprint
    assert len(a.fingerprint) == 64


def test_a_threshold_change_changes_the_fingerprint():
    base = build_config(make_investor())
    changed = build_config(make_investor(), overrides={SECTOR: {"max_sector_pct": 40}})

    assert base.fingerprint != changed.fingerprint


def test_two_different_threshold_sets_produce_two_different_fingerprints():
    thirty = build_config(make_investor(), overrides={SECTOR: {"max_sector_pct": 30}})
    forty = build_config(make_investor(), overrides={SECTOR: {"max_sector_pct": 40}})
    thirty_again = build_config(make_investor(), overrides={SECTOR: {"max_sector_pct": 30}})

    assert thirty.fingerprint != forty.fingerprint
    assert thirty.fingerprint == thirty_again.fingerprint


def test_scoring_weights_are_part_of_the_fingerprint():
    base = build_config(make_investor())
    tweaked = build_config(
        make_investor(),
        scoring=ScoringSettings(
            weight_breach=Decimal("0.50"),
            weight_amount=Decimal("0.30"),
            weight_rule=Decimal("0.20"),
            bands=DEFAULT_SCORING_SETTINGS.bands,
        ),
    )
    assert base.fingerprint != tweaked.fingerprint


def test_row_ids_do_not_leak_into_the_fingerprint():
    """Identical thresholds must hash alike across environments."""
    investor = make_investor()
    rows_a = default_rule_rows()
    rows_b = [dict(r, rule_config_id=f"other-{i}", version=r["version"] + 10)
              for i, r in enumerate(default_rule_rows())]

    assert resolve(rows_a, investor).fingerprint == resolve(rows_b, investor).fingerprint


def test_fingerprint_helper_is_order_independent():
    config = build_config(make_investor())
    shuffled = dict(reversed(list(config.rules.items())))

    assert config_fingerprint(shuffled, config.scoring) == config.fingerprint


def test_different_risk_categories_resolve_to_different_fingerprints():
    moderate = build_config(make_investor())
    conservative = build_config(make_investor(risk_category=RiskCategory.CONSERVATIVE))

    assert moderate.fingerprint != conservative.fingerprint
