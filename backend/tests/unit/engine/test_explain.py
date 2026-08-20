"""Explainability: template hydration, evidence shape and product framing."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import DISCLAIMER, RuleCode
from app.engine.defaults import RULE_DEFINITIONS
from app.engine.explain.renderer import (
    compact_rupees_tight,
    render,
    trimmed_pct,
)
from app.engine.explain.templates import (
    ACTION_TEMPLATES,
    CONVERSATIONAL_OPENERS,
    EXPLANATION_TEMPLATES,
    WHY_TEMPLATES,
    assert_conversational,
)
from app.engine.pipeline import run_pipeline
from app.engine.rules import all_rules, get_rule

from .conftest import (
    NOW,
    build_config,
    cfg_for,
    demo1_sector_concentration,
    make_investor,
)


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------
def test_compact_rupees_matches_the_readme_demo_copy():
    assert compact_rupees_tight(240000) == "₹2.4L"
    assert compact_rupees_tight(220000) == "₹2.2L"
    assert compact_rupees_tight(660000) == "₹6.6L"
    assert compact_rupees_tight(25000000) == "₹2.5Cr"


def test_threshold_percentages_drop_a_trailing_zero():
    assert trimmed_pct(Decimal("30")) == "30%"
    assert trimmed_pct(Decimal("32.5")) == "32.5%"


# ---------------------------------------------------------------------------
# Evidence payload -- README 7.4, key for key
# ---------------------------------------------------------------------------
def test_evidence_matches_the_readme_shape():
    ctx = demo1_sector_concentration()
    investor = make_investor()
    config = build_config(investor)
    cfg = cfg_for(config, RuleCode.SECTOR_CONCENTRATION)
    finding = get_rule(RuleCode.SECTOR_CONCENTRATION.value).evaluate(ctx, investor, cfg)[0]

    rendered = render(
        finding, cfg, investor, ctx, computed_at=NOW, config_fingerprint="a91c"
    )
    evidence = rendered.evidence

    assert set(evidence) >= {
        "rule_code",
        "dimension",
        "dimension_value",
        "observed",
        "threshold",
        "breach",
        "contributing_holdings",
        "why",
        "computed_at",
        "config_fingerprint",
    }
    assert evidence["rule_code"] == "SECTOR_CONCENTRATION"
    assert evidence["dimension"] == "sector"
    assert evidence["dimension_value"] == "Financial services"
    assert evidence["observed"] == {
        "value": Decimal("42.0"),
        "unit": "pct",
        "amount": Decimal("840000"),
    }
    assert evidence["threshold"]["value"] == Decimal("30")
    assert evidence["threshold"]["operator"] == ">"
    assert evidence["threshold"]["source_scope"] == "risk_category:moderate"
    assert evidence["threshold"]["config_version"] == cfg.config_version
    assert evidence["breach"] == {
        "magnitude_pp": Decimal("12.0"),
        "excess_amount": Decimal("240000"),
    }
    assert evidence["contributing_holdings"][0] == {
        "holding_id": "hold-hdfc-bank",
        "name": "HDFC Bank",
        "value": Decimal("420000"),
        "weight": Decimal("21"),
    }
    assert evidence["why"] == WHY_TEMPLATES[RuleCode.SECTOR_CONCENTRATION.value]
    assert evidence["computed_at"] == "2026-08-20T10:14:22Z"
    assert evidence["config_fingerprint"] == "a91c"
    assert evidence["disclaimer"] == DISCLAIMER


def test_fingerprint_is_stable_across_runs():
    ctx = demo1_sector_concentration()
    investor = make_investor()
    cfg = cfg_for(build_config(investor), RuleCode.SECTOR_CONCENTRATION)
    finding = get_rule(RuleCode.SECTOR_CONCENTRATION.value).evaluate(ctx, investor, cfg)[0]

    first = render(finding, cfg, investor, ctx, computed_at=NOW, config_fingerprint="x")
    second = render(finding, cfg, investor, ctx, computed_at=NOW, config_fingerprint="y")

    assert first.fingerprint == second.fingerprint
    assert first.fingerprint == "SECTOR_CONCENTRATION:sector:financial services"


# ---------------------------------------------------------------------------
# Product framing -- README 17
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("code", [c.value for c in RuleCode])
def test_every_rule_has_both_templates(code):
    assert EXPLANATION_TEMPLATES[code]
    assert ACTION_TEMPLATES[code]
    assert WHY_TEMPLATES[code]


@pytest.mark.parametrize("code,template", sorted(ACTION_TEMPLATES.items()))
def test_every_action_is_a_conversation_prompt_not_a_directive(code, template):
    assert template.split(" ", 1)[0].lower() in CONVERSATIONAL_OPENERS
    assert_conversational(template)


@pytest.mark.parametrize("directive", ["Sell the position", "Buy more equity", "Redeem now"])
def test_directive_phrasing_is_rejected(directive):
    with pytest.raises(ValueError):
        assert_conversational(directive)


def test_every_registered_rule_carries_its_templates():
    for rule in all_rules():
        assert rule.explanation_template, rule.code
        assert rule.action_template, rule.code
        assert rule.why, rule.code


# ---------------------------------------------------------------------------
# Full-render smoke test across every rule
# ---------------------------------------------------------------------------
def test_no_placeholder_survives_rendering_on_a_busy_portfolio():
    """A portfolio designed to trip as many rules as possible must render cleanly."""
    from datetime import timedelta

    from .conftest import (
        AS_OF,
        make_constituent,
        make_ctx,
        make_fund,
        make_holding,
        make_liquid_fund,
    )

    fund_a = make_fund("Alpha Bluechip Fund", 300000, sub_category="large cap", amc="HDFC AMC")
    fund_b = make_fund("Beta Bluechip Fund", 250000, sub_category="large cap", amc="HDFC AMC")
    holdings = [
        make_holding("HDFC Bank", 600000, sector="Financial services"),
        make_holding("ICICI Bank", 250000, sector="Financial services"),
        make_holding(
            "Laggard Ltd",
            120000,
            price=60,
            avg_cost_price=100,
            holding_since=AS_OF - timedelta(days=800),
            sector="Industrials",
        ),
        fund_a,
        fund_b,
        make_liquid_fund("SBI Liquid Fund", 400000, amc="SBI AMC"),
        make_holding("Odd lot A", 5000, sector="FMCG"),
        make_holding("Odd lot B", 5000, sector="FMCG"),
        make_holding("Odd lot C", 5000, sector="FMCG"),
    ]
    constituents = [
        make_constituent(fund_a, "HDFC Bank", 70, sector="Financial services"),
        make_constituent(fund_a, "Infosys", 30, sector="Information Technology"),
        make_constituent(fund_b, "HDFC Bank", 75, sector="Financial services"),
        make_constituent(fund_b, "TCS", 25, sector="Information Technology"),
    ]
    investor = make_investor()
    result = run_pipeline(
        make_ctx(holdings, cash=100000, constituents=constituents),
        investor,
        build_config(investor),
        now=NOW,
    )

    fired = {s.rule_code for s in result.scored} | {f.rule_code for f in result.suppressed}
    assert len(fired) >= 8, sorted(fired)

    for item in result.scored:
        assert "{" not in item.explanation_text, item.explanation_text
        assert "}" not in item.explanation_text, item.explanation_text
        assert "{" not in item.suggested_action, item.suggested_action
        assert "{" not in item.finding.title, item.finding.title
        assert_conversational(item.suggested_action)


def test_defaults_expose_a_param_schema_for_every_rule_param():
    for code, definition in RULE_DEFINITIONS.items():
        schema = definition["param_schema_json"]
        assert schema, code
        for key in definition["default_params_json"]:
            assert key in schema, f"{code}.{key} has no admin form schema"
        for key, field in schema.items():
            assert field["type"] in {"number", "percent", "currency", "integer", "band"}
            assert field["label"] and field["help"]
            assert {"min", "max", "step"} <= set(field)
        for key in definition["required_params"]:
            assert key in definition["default_params_json"], f"{code}.{key} has no default"
