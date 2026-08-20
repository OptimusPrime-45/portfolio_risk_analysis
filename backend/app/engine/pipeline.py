"""The engine run: normalise -> metrics -> rules -> suppress -> score -> explain.

Pure. Give it dataclasses, get an :class:`EngineResult` back; nothing here opens
a session, a socket or a file. That is what lets ``simulator/whatif.py`` re-run
the whole thing against a mutated copy of the context for free.

Guardrails implemented here (README section 17):

* A zero-value portfolio yields no percentage findings and no ``ZeroDivisionError``;
  the run carries a data-quality notice instead.
* A finding under ``min_opportunity_amount`` is **not dropped** -- it is marked
  ``suppressed`` with a reason and returned in ``EngineResult.suppressed``, so an
  advisor can ask "why didn't this fire?".
* A rule that raises is captured in ``EngineResult.rule_errors`` and the run
  continues.
* ``total_amount_at_risk`` de-duplicates by contributing holding, so a stock hit
  by both a single-stock and a sector rule is counted once.
"""
from __future__ import annotations

import time
import traceback
from datetime import datetime, timezone
from decimal import Decimal
from typing import Iterable

from app.core.constants import SEVERITY_RANK, InsightType
from app.engine.contracts import (
    ZERO,
    EngineConfig,
    EngineResult,
    InvestorContext,
    Money,
    PortfolioContext,
    ResolvedConfig,
    RuleFinding,
    ScoredFinding,
)
from app.engine.explain.renderer import render
from app.engine.metrics.aggregator import attach_metrics, flatten
from app.engine.normalisation.normaliser import normalise, quantise_money
from app.engine.rules import iter_enabled  # noqa: F401  (imports register every rule)
from app.engine.scoring.health_score import compute_health
from app.engine.scoring.prioritiser import score_finding

__all__ = ["run_pipeline", "prepare_context", "total_amount_at_risk", "SUPPRESSION_REASON"]

SUPPRESSION_REASON = (
    "affected amount {affected} is below the configured minimum opportunity "
    "amount {minimum}"
)


def prepare_context(ctx: PortfolioContext, *, now: datetime | None = None) -> PortfolioContext:
    """Normalise and attach metrics. Returns a new context; input untouched."""
    prepared = normalise(ctx)
    attach_metrics(prepared)
    return prepared


# ---------------------------------------------------------------------------
# Totals
# ---------------------------------------------------------------------------
def total_amount_at_risk(findings: Iterable[ScoredFinding]) -> Money:
    """Sum of risk exposure, de-duplicated by contributing holding (README 17).

    Each finding's affected amount is attributed across its contributing
    holdings in proportion to their value; a holding then counts once, at the
    largest amount any single rule attributed to it. Portfolio-level findings
    with no contributing holdings are keyed by rule code instead, so they are
    neither dropped nor double-counted.
    """
    per_key: dict[str, Decimal] = {}

    for item in findings:
        finding = item.finding
        if finding.insight_type != InsightType.RISK:
            continue
        affected = Decimal(str(finding.affected_amount))
        if affected <= ZERO:
            continue

        contributors = finding.contributing_holdings
        basis = sum((Decimal(str(c.value)) for c in contributors), ZERO)
        if not contributors or basis <= ZERO:
            key = f"rule:{finding.rule_code}:{finding.dimension_value}"
            per_key[key] = max(per_key.get(key, ZERO), affected)
            continue

        for contributor in contributors:
            share = affected * Decimal(str(contributor.value)) / basis
            key = f"holding:{contributor.holding_id}"
            per_key[key] = max(per_key.get(key, ZERO), share)

    return quantise_money(sum(per_key.values(), ZERO))


def _total_opportunity(findings: Iterable[ScoredFinding]) -> Money:
    total = sum(
        (
            Decimal(str(item.finding.affected_amount))
            for item in findings
            if item.finding.insight_type == InsightType.OPPORTUNITY
        ),
        ZERO,
    )
    return quantise_money(total)


# ---------------------------------------------------------------------------
# Suppression
# ---------------------------------------------------------------------------
def _apply_suppression(finding: RuleFinding, cfg: ResolvedConfig) -> bool:
    """Mark and report whether the finding falls under the minimum amount."""
    if finding.suppressed:
        return True
    minimum = Decimal(str(cfg.min_opportunity_amount or 0))
    if minimum > ZERO and Decimal(str(finding.affected_amount)) < minimum:
        finding.suppressed = True
        finding.suppression_reason = SUPPRESSION_REASON.format(
            affected=finding.affected_amount, minimum=minimum
        )
        return True
    return False


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def run_pipeline(
    ctx: PortfolioContext,
    investor: InvestorContext,
    config: EngineConfig,
    *,
    now: datetime | None = None,
) -> EngineResult:
    """Run one analysis end to end and return everything ready for persistence."""
    started = time.perf_counter()
    computed_at = now or datetime.now(timezone.utc)

    prepared = prepare_context(ctx, now=computed_at)
    metrics = flatten(prepared.metrics)

    result = EngineResult(
        snapshot_id=prepared.snapshot_id,
        config_fingerprint=config.fingerprint,
        metrics=metrics,
        data_quality=prepared.data_quality,
        computed_at=computed_at,
    )

    scored: list[ScoredFinding] = []
    for rule, cfg in iter_enabled(config):
        try:
            findings = rule.evaluate(prepared, investor, cfg) or []
        except Exception as exc:  # a bad rule must not kill the run
            result.rule_errors[rule.code] = f"{type(exc).__name__}: {exc}".strip()
            result.rule_errors.setdefault(f"{rule.code}::traceback", traceback.format_exc())
            continue

        for finding in findings:
            if _apply_suppression(finding, cfg):
                result.suppressed.append(finding)
                continue

            score, band = score_finding(finding, cfg.priority_weight, config.scoring)
            rendered = render(
                finding,
                cfg,
                investor,
                prepared,
                computed_at=computed_at,
                config_fingerprint=config.fingerprint,
                explanation_template=rule.explanation_template,
                action_template=rule.action_template,
            )
            finding.title = rendered.title or finding.title
            scored.append(
                ScoredFinding(
                    finding=finding,
                    priority_score=score,
                    severity=band.name,
                    health_deduction=Decimal(str(band.health_deduction)),
                    explanation_text=rendered.explanation,
                    suggested_action=rendered.action,
                    evidence_json=rendered.evidence,
                    fingerprint=rendered.fingerprint,
                    rule_config_id=cfg.rule_config_id,
                    rule_definition_id=cfg.rule_definition_id,
                )
            )

    # Deterministic action-queue order (README 6.1 step 9).
    scored.sort(
        key=lambda s: (
            -SEVERITY_RANK.get(s.severity, 0),
            -s.priority_score,
            -Decimal(str(s.finding.affected_amount)),
            s.rule_code,
            s.finding.dimension_value,
        )
    )

    result.scored = scored
    result.total_amount_at_risk = total_amount_at_risk(scored)
    result.total_opportunity_amount = _total_opportunity(scored)
    result.health = compute_health(
        scored, formula_version=config.scoring.health_formula_version
    )
    result.duration_ms = int((time.perf_counter() - started) * 1000)
    return result
