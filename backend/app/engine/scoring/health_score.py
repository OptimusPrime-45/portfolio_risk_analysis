"""Portfolio health score (README section 8).

``health = clamp(100 - Σ deductions, 0, 100)``, with the deduction **capped once
per rule_code**: ten low-severity clutter items must not sink a fundamentally
sound portfolio. Within a rule code only the worst finding's deduction counts.

The breakdown is returned alongside the number so the UI can say
"−25 sector concentration, −15 allocation drift" instead of showing a magic
number.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Sequence

from app.core.constants import SEVERITY_RANK
from app.engine.contracts import ZERO, HealthScoreBreakdown, ScoredFinding

__all__ = ["compute_health", "MAX_SCORE"]

MAX_SCORE = Decimal(100)
_EXP = Decimal("0.01")


def compute_health(
    scored: Sequence[ScoredFinding],
    *,
    formula_version: str = "v1",
) -> HealthScoreBreakdown:
    """Health score plus the per-rule components that produced it."""
    worst: dict[str, ScoredFinding] = {}
    counts: dict[str, int] = {}

    for item in scored:
        code = item.rule_code
        counts[code] = counts.get(code, 0) + 1
        incumbent = worst.get(code)
        if incumbent is None or (
            Decimal(str(item.health_deduction)),
            SEVERITY_RANK.get(item.severity, 0),
            Decimal(str(item.priority_score)),
        ) > (
            Decimal(str(incumbent.health_deduction)),
            SEVERITY_RANK.get(incumbent.severity, 0),
            Decimal(str(incumbent.priority_score)),
        ):
            worst[code] = item

    components: list[dict] = []
    total = ZERO
    for code in sorted(
        worst,
        key=lambda c: (
            -Decimal(str(worst[c].health_deduction)),
            -SEVERITY_RANK.get(worst[c].severity, 0),
            c,
        ),
    ):
        item = worst[code]
        deduction = Decimal(str(item.health_deduction))
        total += deduction
        components.append(
            {
                "rule_code": code,
                "severity": str(item.severity),
                "deduction": deduction,
                "label": item.finding.title or code.replace("_", " ").title(),
                "dimension_value": item.finding.dimension_value,
                "findings_count": counts[code],
                "capped": counts[code] > 1,
            }
        )

    score = MAX_SCORE - total
    if score < ZERO:
        score = ZERO
    elif score > MAX_SCORE:
        score = MAX_SCORE

    return HealthScoreBreakdown(
        score=score.quantize(_EXP),
        total_deduction=total.quantize(_EXP),
        components=components,
        formula_version=formula_version,
    )
