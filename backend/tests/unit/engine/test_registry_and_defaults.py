"""Rule registry, README section 16 default tables, and engine purity."""
from __future__ import annotations

import ast
import pathlib
from decimal import Decimal

import pytest

from app.core.constants import MVP_RULE_CODES, RiskCategory, RuleCode
from app.engine.contracts import EngineConfig
from app.engine.defaults import (
    DEFAULT_PRIORITY_WEIGHTS,
    DEFAULT_SCORING_SETTINGS,
    DEFAULT_SEVERITY_BANDS,
    GLOBAL_PARAMS,
    MODEL_ALLOCATIONS,
    RISK_CATEGORY_PARAMS,
    RULE_DEFINITIONS,
    default_rule_rows,
    equity_band_for,
)
from app.engine.rules import all_rules, get_rule, iter_enabled, rule_codes
from app.engine.rules.base import BaseRule

from .conftest import build_config, make_investor, override_row

ENGINE_ROOT = pathlib.Path(__file__).resolve().parents[3] / "app" / "engine"


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
def test_importing_the_package_registers_all_ten_rules():
    assert set(rule_codes()) == {c.value for c in RuleCode}
    assert len(all_rules()) == 10


def test_every_mvp_rule_is_registered():
    for code in MVP_RULE_CODES:
        assert get_rule(code.value).code == code.value


def test_get_rule_raises_for_an_unknown_code():
    with pytest.raises(KeyError):
        get_rule("NOT_A_RULE")


def test_all_rules_is_ordered_for_reproducible_runs():
    codes = [r.code for r in all_rules()]
    assert codes == sorted(codes)


def test_every_rule_satisfies_the_plugin_contract():
    for rule in all_rules():
        assert isinstance(rule, BaseRule)
        assert rule.code and rule.name
        assert rule.insight_type and rule.dimension
        assert isinstance(rule.required_params, list)
        assert rule.default_priority_weight > 0
        assert rule.explanation_template and rule.action_template


def test_iter_enabled_yields_rule_and_config_pairs():
    config = build_config(make_investor())
    pairs = list(iter_enabled(config))

    assert len(pairs) == 10
    for rule, cfg in pairs:
        assert rule.code == cfg.rule_code
        assert cfg.is_enabled


def test_iter_enabled_skips_disabled_rules():
    config = build_config(
        make_investor(),
        extra_rows=[override_row(RuleCode.FUND_OVERLAP.value, {}, is_enabled=False)],
    )
    assert RuleCode.FUND_OVERLAP.value not in {r.code for r, _ in iter_enabled(config)}


def test_iter_enabled_skips_rules_with_no_resolved_config():
    """A rule nobody configured must never fire silently on a built-in default."""
    empty = EngineConfig(rules={}, scoring=DEFAULT_SCORING_SETTINGS, fingerprint="x")
    assert list(iter_enabled(empty)) == []


# ---------------------------------------------------------------------------
# README section 16 tables
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "risk,single,sector,amc,idle_pct,min_holdings,drift",
    [
        (RiskCategory.CONSERVATIVE, 10, 25, 30, 10, 8, 5),
        (RiskCategory.MODERATE, 15, 30, 35, 8, 10, 7),
        (RiskCategory.AGGRESSIVE, 20, 35, 40, 5, 12, 10),
    ],
)
def test_risk_category_thresholds_match_the_readme(
    risk, single, sector, amc, idle_pct, min_holdings, drift
):
    config = build_config(make_investor(risk_category=risk))

    assert config.rules[RuleCode.SINGLE_STOCK_CONCENTRATION.value].params[
        "max_single_instrument_pct"
    ] == single
    assert config.rules[RuleCode.SECTOR_CONCENTRATION.value].params["max_sector_pct"] == sector
    assert config.rules[RuleCode.AMC_CONCENTRATION.value].params["max_amc_pct"] == amc
    assert config.rules[RuleCode.IDLE_CASH.value].params["idle_cash_pct"] == idle_pct
    assert config.rules[RuleCode.LOW_DIVERSIFICATION.value].params["min_holdings"] == min_holdings
    assert config.rules[RuleCode.ASSET_ALLOCATION_MISMATCH.value].params[
        "drift_tolerance_pp"
    ] == drift


@pytest.mark.parametrize(
    "risk,expected",
    [
        (RiskCategory.CONSERVATIVE, {"min": 20, "max": 35}),
        (RiskCategory.MODERATE, {"min": 40, "max": 65}),
        (RiskCategory.AGGRESSIVE, {"min": 65, "max": 85}),
    ],
)
def test_equity_bands_match_the_readme(risk, expected):
    assert equity_band_for(risk.value) == expected


@pytest.mark.parametrize(
    "risk,equity,debt,cash,alternate",
    [
        (RiskCategory.CONSERVATIVE, 25, 60, 10, 5),
        (RiskCategory.MODERATE, 55, 35, 7, 3),
        (RiskCategory.AGGRESSIVE, 75, 18, 5, 2),
    ],
)
def test_model_allocation_targets_match_the_readme(risk, equity, debt, cash, alternate):
    bands = MODEL_ALLOCATIONS[risk.value]
    assert bands["equity"]["target"] == equity
    assert bands["debt"]["target"] == debt
    assert bands["cash"]["target"] == cash
    assert bands["alternate"]["target"] == alternate


def test_model_bands_always_bracket_their_target():
    for risk, bands in MODEL_ALLOCATIONS.items():
        for asset_class, band in bands.items():
            assert band["min"] <= band["target"] <= band["max"], (risk, asset_class)


def test_global_defaults_match_the_readme():
    config = build_config(make_investor())
    assert config.rules[RuleCode.IDLE_CASH.value].params["idle_cash_amount"] == 200000
    assert config.rules[RuleCode.SECTOR_CONCENTRATION.value].min_opportunity_amount == Decimal(
        "25000"
    )
    assert DEFAULT_SCORING_SETTINGS.weight_breach == Decimal("0.40")
    assert DEFAULT_SCORING_SETTINGS.weight_amount == Decimal("0.40")
    assert DEFAULT_SCORING_SETTINGS.weight_rule == Decimal("0.20")
    assert DEFAULT_SCORING_SETTINGS.amount_normalisation_cap == Decimal("1000000")


def test_weights_sum_to_one():
    total = (
        DEFAULT_SCORING_SETTINGS.weight_breach
        + DEFAULT_SCORING_SETTINGS.weight_amount
        + DEFAULT_SCORING_SETTINGS.weight_rule
    )
    assert total == Decimal("1.00")


def test_severity_bands_are_contiguous_and_ordered():
    ordered = sorted(DEFAULT_SEVERITY_BANDS, key=lambda b: b.min_score)
    assert [str(b.name) for b in ordered] == ["low", "medium", "high", "critical"]
    assert ordered[0].min_score == Decimal("0")
    assert ordered[-1].max_score == Decimal("100")


def test_every_rule_has_a_definition_and_a_priority_weight():
    assert set(RULE_DEFINITIONS) == {c.value for c in RuleCode}
    assert set(DEFAULT_PRIORITY_WEIGHTS) == {c.value for c in RuleCode}
    for code, weight in DEFAULT_PRIORITY_WEIGHTS.items():
        assert 1 <= weight <= DEFAULT_SCORING_SETTINGS.max_rule_priority_weight, code


def test_registered_rules_agree_with_the_definition_tables():
    for rule in all_rules():
        definition = RULE_DEFINITIONS[rule.code]
        assert definition["default_priority_weight"] == rule.default_priority_weight
        assert definition["insight_type"] == str(rule.insight_type)
        assert set(definition["required_params"]) == set(rule.required_params)


def test_default_rule_rows_are_json_shaped_not_orm():
    rows = default_rule_rows()
    required = {
        "rule_code",
        "rule_definition_id",
        "rule_config_id",
        "scope_type",
        "scope_ref_key",
        "scope_ref_id",
        "params",
        "priority_weight",
        "min_opportunity_amount",
        "is_enabled",
        "version",
    }
    assert rows
    for row in rows:
        assert isinstance(row, dict)
        assert set(row) == required
        assert isinstance(row["params"], dict)


def test_risk_category_rows_only_override_keys_the_readme_varies():
    for risk, per_rule in RISK_CATEGORY_PARAMS.items():
        for code, params in per_rule.items():
            for key in params:
                assert key in GLOBAL_PARAMS[code], f"{risk}/{code}/{key} has no global fallback"


# ---------------------------------------------------------------------------
# Architectural purity -- the rule that makes all of the above testable
# ---------------------------------------------------------------------------
FORBIDDEN_IMPORTS = ("sqlalchemy", "fastapi", "asyncpg", "app.db", "app.models", "requests")


def engine_modules():
    return sorted(ENGINE_ROOT.rglob("*.py"))


def test_engine_modules_exist():
    assert len(engine_modules()) >= 25


@pytest.mark.parametrize("path", engine_modules(), ids=lambda p: p.name)
def test_engine_never_imports_the_persistence_or_web_layer(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
        for name in names:
            for forbidden in FORBIDDEN_IMPORTS:
                assert not name.startswith(forbidden), f"{path.name} imports {name}"


@pytest.mark.parametrize(
    "path",
    sorted((ENGINE_ROOT / "rules").glob("*.py")),
    ids=lambda p: p.name,
)
def test_rule_logic_never_reads_the_clock(path):
    """Dates come from the context, which is what makes a run reproducible."""
    source = path.read_text(encoding="utf-8")
    assert "datetime.now(" not in source, path.name
    assert "date.today(" not in source, path.name
