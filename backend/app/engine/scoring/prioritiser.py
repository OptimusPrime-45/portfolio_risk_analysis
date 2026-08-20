"""Priority score and severity band lookup (README section 8).

::

    breach_norm    = clamp((observed - threshold) / threshold, 0, 1)
    amount_norm    = min(affected_amount / amount_normalisation_cap, 1)
    rule_norm      = rule_priority_weight / max_rule_priority_weight
    priority_score = 100 * (w_breach*breach_norm + w_amount*amount_norm + w_rule*rule_norm)

Operator-aware refinements:

* ``<``  -- the breach is ``(threshold - observed) / threshold``.
* ``outside_band`` -- ``threshold_value`` carries the nearest band edge, so the
  breach is the distance from that edge relative to the edge itself.
* ``threshold == 0`` (an idle-cash threshold of zero, a band edge at 0%) would
  divide by zero; any breach at all is then treated as a full breach.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.constants import Operator, Severity
from app.engine.contracts import ZERO, RuleFinding, ScoringSettings, SeverityBandDef
from app.engine.defaults import DEFAULT_SEVERITY_BANDS

__all__ = [
    "breach_norm",
    "amount_norm",
    "rule_norm",
    "priority_score",
    "severity_for",
    "band_for",
    "score_finding",
]

ONE = Decimal(1)
SCORE_EXP = Decimal("0.01")
NORM_EXP = Decimal("0.00000001")


def _clamp(value: Decimal, low: Decimal = ZERO, high: Decimal = ONE) -> Decimal:
    return low if value < low else high if value > high else value


def breach_norm(finding: RuleFinding) -> Decimal:
    """Relative size of the breach, on 0..1."""
    observed = Decimal(str(finding.observed_value))
    threshold = Decimal(str(finding.threshold_value))
    operator = finding.threshold_operator

    if operator == Operator.LT:
        gap = threshold - observed
    elif operator == Operator.OUTSIDE_BAND:
        gap = abs(observed - threshold)
    else:  # ">" and anything else
        gap = observed - threshold

    if gap <= ZERO:
        return ZERO
    denominator = abs(threshold)
    if denominator == ZERO:
        # No meaningful relative scale: any breach counts as a full one.
        return ONE
    return _clamp(gap / denominator).quantize(NORM_EXP)


def amount_norm(finding: RuleFinding, scoring: ScoringSettings) -> Decimal:
    cap = Decimal(str(scoring.amount_normalisation_cap))
    if cap <= ZERO:
        return ONE if finding.affected_amount > ZERO else ZERO
    return _clamp(Decimal(str(finding.affected_amount)) / cap).quantize(NORM_EXP)


def rule_norm(priority_weight: int, scoring: ScoringSettings) -> Decimal:
    max_weight = Decimal(str(scoring.max_rule_priority_weight or 0))
    if max_weight <= ZERO:
        return ZERO
    return _clamp(Decimal(str(priority_weight)) / max_weight).quantize(NORM_EXP)


def priority_score(
    finding: RuleFinding, priority_weight: int, scoring: ScoringSettings
) -> Decimal:
    raw = Decimal(100) * (
        Decimal(str(scoring.weight_breach)) * breach_norm(finding)
        + Decimal(str(scoring.weight_amount)) * amount_norm(finding, scoring)
        + Decimal(str(scoring.weight_rule)) * rule_norm(priority_weight, scoring)
    )
    return _clamp(raw, ZERO, Decimal(100)).quantize(SCORE_EXP, rounding=ROUND_HALF_UP)


def band_for(score: Decimal, bands: tuple[SeverityBandDef, ...] = ()) -> SeverityBandDef:
    """Highest band whose ``min_score`` the score reaches.

    Scanning downwards by ``min_score`` means the gaps in README's table
    (34 -> 35, 59 -> 60, 79 -> 80) cannot swallow a fractional score.
    """
    candidates = bands or DEFAULT_SEVERITY_BANDS
    ordered = sorted(candidates, key=lambda b: Decimal(str(b.min_score)), reverse=True)
    value = Decimal(str(score))
    for band in ordered:
        if value >= Decimal(str(band.min_score)):
            return band
    return ordered[-1]


def severity_for(score: Decimal, bands: tuple[SeverityBandDef, ...] = ()) -> Severity:
    return band_for(score, bands).name


def score_finding(
    finding: RuleFinding, priority_weight: int, scoring: ScoringSettings
) -> tuple[Decimal, SeverityBandDef]:
    """``(priority_score, severity band)`` for one finding."""
    score = priority_score(finding, priority_weight, scoring)
    return score, band_for(score, scoring.bands)
