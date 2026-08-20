"""End-to-end pipeline behaviour and the README section 17 guardrails."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import SEVERITY_RANK, InsightType, RuleCode
from app.engine.pipeline import run_pipeline, total_amount_at_risk
from app.engine.rules import register
from app.engine.rules.base import BaseRule

from .conftest import (
    NOW,
    build_config,
    demo1_sector_concentration,
    make_ctx,
    make_fund,
    make_holding,
    make_investor,
    override_row,
    prepared_ctx,
)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------
def test_pipeline_produces_scored_insights_metrics_and_health():
    investor = make_investor()
    result = run_pipeline(demo1_sector_concentration(), investor, build_config(investor), now=NOW)

    assert result.scored
    assert result.metrics
    assert result.health is not None
    assert result.health.score < Decimal("100")
    assert result.computed_at == NOW
    assert result.config_fingerprint
    assert result.rule_errors == {}
    assert result.insights_count == len(result.scored)


def test_every_scored_finding_is_fully_hydrated():
    investor = make_investor()
    result = run_pipeline(demo1_sector_concentration(), investor, build_config(investor), now=NOW)

    for item in result.scored:
        assert item.explanation_text and "{" not in item.explanation_text
        assert item.suggested_action and "{" not in item.suggested_action
        assert item.fingerprint
        assert item.evidence_json["rule_code"] == item.rule_code
        assert item.rule_definition_id
        assert item.rule_config_id
        assert item.finding.threshold_source_scope


def test_metrics_are_written_onto_the_context_and_returned():
    investor = make_investor()
    ctx = make_ctx([make_holding("HDFC Bank", 1000000, sector="Financial services")])
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    dimensions = {m.dimension_type for m in result.metrics}
    assert dimensions == {"asset_class", "sector", "instrument", "sub_category", "amc"}


def test_ordering_is_severity_then_score_then_amount_then_code():
    investor = make_investor()
    result = run_pipeline(demo1_sector_concentration(), investor, build_config(investor), now=NOW)

    keys = [
        (
            -SEVERITY_RANK[s.severity],
            -s.priority_score,
            -Decimal(str(s.affected_amount)),
            s.rule_code,
        )
        for s in result.scored
    ]
    assert keys == sorted(keys)


def test_running_twice_gives_identical_output():
    investor = make_investor()
    config = build_config(investor)
    a = run_pipeline(demo1_sector_concentration(), investor, config, now=NOW)
    b = run_pipeline(demo1_sector_concentration(), investor, config, now=NOW)

    assert [s.fingerprint for s in a.scored] == [s.fingerprint for s in b.scored]
    assert [s.priority_score for s in a.scored] == [s.priority_score for s in b.scored]
    assert a.health.score == b.health.score
    assert a.total_amount_at_risk == b.total_amount_at_risk


def test_pipeline_does_not_mutate_the_caller_context():
    investor = make_investor()
    ctx = make_ctx([make_holding("HDFC Bank", 1000000, sector="Financial services")])
    run_pipeline(ctx, investor, build_config(investor), now=NOW)

    assert ctx.total_current_value == Decimal("0")
    assert ctx.metrics == {}


def test_disabled_rules_do_not_run():
    investor = make_investor()
    rows = [override_row(RuleCode.SECTOR_CONCENTRATION.value, {}, is_enabled=False)]
    config = build_config(investor, extra_rows=rows)
    result = run_pipeline(demo1_sector_concentration(), investor, config, now=NOW)

    assert RuleCode.SECTOR_CONCENTRATION.value not in {s.rule_code for s in result.scored}


# ---------------------------------------------------------------------------
# README 17 -- suppression
# ---------------------------------------------------------------------------
def test_findings_under_the_minimum_are_suppressed_not_dropped():
    investor = make_investor()
    # A 30.5% sector on a ₹1L book: ₹500 of excess, far under the ₹25,000 floor.
    ctx = prepared_ctx(
        [
            make_holding("HDFC Bank", 30500, sector="Financial services"),
            make_holding("Infosys", 20000, sector="Information Technology"),
            make_holding("Reliance", 20000, sector="Energy"),
            make_holding("Sun Pharma", 19500, sector="Healthcare"),
            make_holding("ITC", 10000, sector="FMCG"),
        ]
    )
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    suppressed = [f for f in result.suppressed if f.rule_code == RuleCode.SECTOR_CONCENTRATION.value]
    assert suppressed, "the finding must be retained for the 'why didn't this fire?' log"
    assert suppressed[0].suppressed is True
    assert "below the configured minimum opportunity amount" in suppressed[0].suppression_reason
    assert RuleCode.SECTOR_CONCENTRATION.value not in {s.rule_code for s in result.scored}


def test_a_material_finding_is_scored_not_suppressed():
    investor = make_investor()
    result = run_pipeline(demo1_sector_concentration(), investor, build_config(investor), now=NOW)

    codes = {s.rule_code for s in result.scored}
    assert RuleCode.SECTOR_CONCENTRATION.value in codes
    assert RuleCode.SECTOR_CONCENTRATION.value not in {f.rule_code for f in result.suppressed}


# ---------------------------------------------------------------------------
# README 17 -- zero-value portfolio
# ---------------------------------------------------------------------------
def test_zero_value_portfolio_produces_no_percentage_findings_and_no_exception():
    investor = make_investor()
    ctx = make_ctx([make_holding("Worthless", 0, price=100)])
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    assert result.data_quality.zero_value_portfolio is True
    assert result.scored == []
    assert result.rule_errors == {}
    assert result.health.score == Decimal("100")


def test_completely_empty_portfolio_is_survivable():
    investor = make_investor()
    result = run_pipeline(make_ctx([]), investor, build_config(investor), now=NOW)

    assert result.scored == []
    assert result.rule_errors == {}
    assert result.total_amount_at_risk == Decimal("0")


# ---------------------------------------------------------------------------
# README 17 -- a raising rule must not kill the run
# ---------------------------------------------------------------------------
class ExplodingRule(BaseRule):
    code = "EXPLODING_TEST_RULE"
    name = "Exploding test rule"
    required_params: list[str] = []

    def evaluate(self, ctx, investor, cfg):
        raise RuntimeError("boom")


@pytest.fixture
def registered_exploding_rule():
    register(ExplodingRule)
    yield ExplodingRule.code
    from app.engine.rules.registry import _REGISTRY

    _REGISTRY.pop(ExplodingRule.code, None)


def test_a_raising_rule_is_captured_and_the_run_continues(registered_exploding_rule):
    investor = make_investor()
    config = build_config(
        investor, extra_rows=[override_row(registered_exploding_rule, {"anything": 1})]
    )
    result = run_pipeline(demo1_sector_concentration(), investor, config, now=NOW)

    assert result.rule_errors[registered_exploding_rule] == "RuntimeError: boom"
    assert f"{registered_exploding_rule}::traceback" in result.rule_errors
    # The rest of the run still produced its insights.
    assert RuleCode.SECTOR_CONCENTRATION.value in {s.rule_code for s in result.scored}


# ---------------------------------------------------------------------------
# README 17 -- de-duplicated amount at risk
# ---------------------------------------------------------------------------
def test_total_amount_at_risk_deduplicates_a_holding_hit_by_two_rules():
    """HDFC Bank breaches both the single-stock and the sector limit."""
    investor = make_investor()
    ctx = prepared_ctx(
        [
            make_holding("HDFC Bank", 840000, sector="Financial services"),
            make_holding("Infosys", 300000, sector="Information Technology"),
            make_fund("Flexi Cap Fund", 860000),
        ]
    )
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    single = next(
        s for s in result.scored if s.rule_code == RuleCode.SINGLE_STOCK_CONCENTRATION.value
    )
    sector = next(
        s for s in result.scored if s.rule_code == RuleCode.SECTOR_CONCENTRATION.value
    )
    # HDFC Bank is the only contributing holding on both findings.
    assert [c.holding_id for c in single.finding.contributing_holdings] == ["hold-hdfc-bank"]
    assert [c.holding_id for c in sector.finding.contributing_holdings] == ["hold-hdfc-bank"]
    assert single.affected_amount == Decimal("540000")  # (42 - 15)% of ₹20L
    assert sector.affected_amount == Decimal("240000")  # (42 - 30)% of ₹20L

    # Counted once, at the larger of the two attributions -- not ₹7,80,000.
    deduplicated = total_amount_at_risk([single, sector])
    assert deduplicated == Decimal("540000")
    assert deduplicated < single.affected_amount + sector.affected_amount

    # The same holds for the whole run: the naive sum over-counts.
    naive_run_total = sum(
        (Decimal(str(s.affected_amount)) for s in result.scored if s.insight_type == InsightType.RISK),
        Decimal("0"),
    )
    assert result.total_amount_at_risk < naive_run_total


def test_total_amount_at_risk_ignores_opportunities():
    investor = make_investor()
    ctx = prepared_ctx([make_holding("Stock", 9000000)], cash=1000000)
    result = run_pipeline(ctx, investor, build_config(investor), now=NOW)

    idle = [s for s in result.scored if s.rule_code == RuleCode.IDLE_CASH.value]
    assert idle and idle[0].insight_type == InsightType.OPPORTUNITY
    assert result.total_opportunity_amount >= idle[0].affected_amount
    assert idle[0].affected_amount not in (result.total_amount_at_risk,)


def test_total_amount_at_risk_is_empty_without_risk_findings():
    assert total_amount_at_risk([]) == Decimal("0")
