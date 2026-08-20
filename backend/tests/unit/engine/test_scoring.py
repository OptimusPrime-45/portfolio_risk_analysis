"""Priority score, severity bands and the explainable health score (README 8)."""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.core.constants import (
    Dimension,
    InsightType,
    ObservedUnit,
    Operator,
    RuleCode,
    Severity,
)
from app.engine.contracts import RuleFinding, ScoredFinding, ScoringSettings
from app.engine.defaults import DEFAULT_SCORING_SETTINGS, DEFAULT_SEVERITY_BANDS
from app.engine.scoring.health_score import compute_health
from app.engine.scoring.prioritiser import (
    amount_norm,
    breach_norm,
    priority_score,
    severity_for,
)

SCORING = DEFAULT_SCORING_SETTINGS


def finding(
    *,
    observed="42",
    threshold="30",
    affected="240000",
    operator=Operator.GT,
    rule_code=RuleCode.SECTOR_CONCENTRATION.value,
) -> RuleFinding:
    return RuleFinding(
        rule_code=rule_code,
        insight_type=InsightType.RISK,
        dimension=Dimension.SECTOR,
        dimension_value="Financial services",
        observed_value=Decimal(observed),
        observed_unit=ObservedUnit.PCT,
        threshold_value=Decimal(threshold),
        threshold_operator=operator,
        breach_magnitude=Decimal(observed) - Decimal(threshold),
        affected_amount=Decimal(affected),
    )


# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------
def test_breach_norm_is_relative_and_clamped():
    assert breach_norm(finding(observed="42", threshold="30")) == Decimal("0.4")
    assert breach_norm(finding(observed="90", threshold="30")) == Decimal("1")  # clamped
    assert breach_norm(finding(observed="20", threshold="30")) == Decimal("0")  # no breach


def test_breach_norm_handles_a_less_than_operator():
    below = finding(observed="4", threshold="10", operator=Operator.LT)
    assert breach_norm(below) == Decimal("0.6")


def test_breach_norm_uses_distance_from_the_nearest_band_edge():
    outside = finding(observed="68", threshold="35", operator=Operator.OUTSIDE_BAND)
    assert breach_norm(outside) == Decimal("0.94285714")

    under = finding(observed="10", threshold="20", operator=Operator.OUTSIDE_BAND)
    assert breach_norm(under) == Decimal("0.5")


def test_zero_threshold_does_not_divide_by_zero():
    """An idle-cash threshold of ₹0: any breach counts as a full one."""
    zero = finding(observed="500000", threshold="0", affected="500000")
    assert breach_norm(zero) == Decimal("1")
    # breach 1.00*0.4 + amount 0.50*0.4 + rule 0.70*0.2 = 0.74
    assert priority_score(zero, 7, SCORING) == Decimal("74.00")


def test_zero_threshold_with_no_breach_scores_zero_breach():
    assert breach_norm(finding(observed="0", threshold="0")) == Decimal("0")


def test_amount_norm_is_capped_at_the_normalisation_cap():
    assert amount_norm(finding(affected="250000"), SCORING) == Decimal("0.25")
    assert amount_norm(finding(affected="5000000"), SCORING) == Decimal("1")


# ---------------------------------------------------------------------------
# Known-input / known-output
# ---------------------------------------------------------------------------
def test_known_inputs_produce_a_known_score_and_band():
    """42 vs 30, ₹2.4L affected, rule weight 8 of 10.

    breach 0.40, amount 0.24, rule 0.80
    -> 100 * (0.4*0.40 + 0.4*0.24 + 0.2*0.80) = 41.60 -> Medium
    """
    score = priority_score(finding(), 8, SCORING)

    assert score == Decimal("41.60")
    assert severity_for(score, SCORING.bands) == Severity.MEDIUM


def test_demo3_style_inputs_land_in_critical():
    outside = finding(
        observed="68",
        threshold="35",
        affected="660000",
        operator=Operator.OUTSIDE_BAND,
        rule_code=RuleCode.ASSET_ALLOCATION_MISMATCH.value,
    )
    score = priority_score(outside, 9, SCORING)

    assert score == Decimal("82.11")
    assert severity_for(score, SCORING.bands) == Severity.CRITICAL


def test_demo4_style_inputs_land_in_high():
    stock = finding(observed="31", threshold="15", affected="320000")
    score = priority_score(stock, 9, SCORING)

    assert score == Decimal("70.80")
    assert severity_for(score, SCORING.bands) == Severity.HIGH


@pytest.mark.parametrize(
    "score,expected",
    [
        ("100", Severity.CRITICAL),
        ("80", Severity.CRITICAL),
        ("79.99", Severity.HIGH),
        ("60", Severity.HIGH),
        ("59.5", Severity.MEDIUM),
        ("35", Severity.MEDIUM),
        ("34.99", Severity.LOW),
        ("0", Severity.LOW),
    ],
)
def test_severity_bands_cover_the_whole_range_including_the_gaps(score, expected):
    assert severity_for(Decimal(score), DEFAULT_SEVERITY_BANDS) == expected


def test_band_deductions_match_the_readme_table():
    deductions = {
        str(b.name): (b.health_deduction, b.colour_token) for b in DEFAULT_SEVERITY_BANDS
    }
    assert deductions["critical"] == (Decimal("25"), "red")
    assert deductions["high"] == (Decimal("15"), "orange")
    assert deductions["medium"] == (Decimal("8"), "amber")
    assert deductions["low"] == (Decimal("3"), "slate")


def test_score_never_exceeds_one_hundred():
    huge = finding(observed="1000", threshold="1", affected="99000000")
    assert priority_score(huge, 10, SCORING) == Decimal("100.00")


def test_admin_tuned_weights_change_the_score():
    tuned = ScoringSettings(
        weight_breach=Decimal("1.00"),
        weight_amount=Decimal("0.00"),
        weight_rule=Decimal("0.00"),
        amount_normalisation_cap=Decimal("1000000"),
        max_rule_priority_weight=10,
        bands=DEFAULT_SEVERITY_BANDS,
    )
    assert priority_score(finding(), 8, tuned) == Decimal("40.00")


# ---------------------------------------------------------------------------
# Health score
# ---------------------------------------------------------------------------
def scored(rule_code: str, severity: Severity, deduction: str, score="50") -> ScoredFinding:
    return ScoredFinding(
        finding=finding(rule_code=rule_code),
        priority_score=Decimal(score),
        severity=severity,
        health_deduction=Decimal(deduction),
        explanation_text="",
        suggested_action="",
        evidence_json={},
        fingerprint=f"{rule_code}:sector:x",
    )


def test_health_is_one_hundred_with_no_findings():
    health = compute_health([])
    assert health.score == Decimal("100")
    assert health.components == []


def test_health_subtracts_one_deduction_per_severity():
    health = compute_health(
        [
            scored(RuleCode.SECTOR_CONCENTRATION.value, Severity.CRITICAL, "25"),
            scored(RuleCode.ASSET_ALLOCATION_MISMATCH.value, Severity.HIGH, "15"),
        ]
    )
    assert health.score == Decimal("60")
    assert health.total_deduction == Decimal("40")
    assert [c["rule_code"] for c in health.components] == [
        RuleCode.SECTOR_CONCENTRATION.value,
        RuleCode.ASSET_ALLOCATION_MISMATCH.value,
    ]


def test_ten_low_findings_on_one_rule_cannot_sink_the_score():
    """README 8: the deduction is capped once per rule_code."""
    findings = [
        scored(RuleCode.SMALL_HOLDING_CLUTTER.value, Severity.LOW, "3") for _ in range(10)
    ]
    health = compute_health(findings)

    assert health.score == Decimal("97")
    assert health.total_deduction == Decimal("3")
    assert len(health.components) == 1
    assert health.components[0]["findings_count"] == 10
    assert health.components[0]["capped"] is True


def test_the_worst_finding_of_a_rule_is_the_one_that_counts():
    health = compute_health(
        [
            scored(RuleCode.SECTOR_CONCENTRATION.value, Severity.LOW, "3"),
            scored(RuleCode.SECTOR_CONCENTRATION.value, Severity.CRITICAL, "25"),
        ]
    )
    assert health.score == Decimal("75")
    assert health.components[0]["severity"] == "critical"


def test_health_is_clamped_at_zero():
    findings = [
        scored(code.value, Severity.CRITICAL, "25") for code in list(RuleCode)[:6]
    ]
    assert compute_health(findings).score == Decimal("0")


def test_health_breakdown_is_explainable():
    health = compute_health(
        [scored(RuleCode.SECTOR_CONCENTRATION.value, Severity.CRITICAL, "25")],
        formula_version="v1",
    )
    component = health.components[0]

    assert component["deduction"] == Decimal("25")
    assert component["label"]
    assert component["dimension_value"] == "Financial services"
    assert health.formula_version == "v1"
