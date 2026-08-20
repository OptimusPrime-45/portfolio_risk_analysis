"""``/analysis-runs`` — run status and the before/after comparison (Demo 5)."""
from __future__ import annotations

from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.dependencies import DbSession, require_any_role
from app.models.insight import Insight
from app.repositories import analysis_repo, insight_repo
from app.schemas.analysis import (
    AnalysisRunDetail,
    AnalysisRunOut,
    HealthBreakdownOut,
    HealthComponent,
    InsightDeltaOut,
    RunCompareOut,
    RunCompareSide,
    SuppressedFindingOut,
)
from app.schemas.portfolio import DataQualityOut
from app.services import analysis_service, insight_service

router = APIRouter()


def _severity_of(insight: Insight) -> str:
    return (
        insight.severity.value
        if hasattr(insight.severity, "value")
        else str(insight.severity)
    )


def _mix(insights: list[Insight]) -> dict[str, int]:
    out: dict[str, int] = {}
    for insight in insights:
        key = _severity_of(insight)
        out[key] = out.get(key, 0) + 1
    return out


# ---------------------------------------------------------------------------
# Comparison must be declared before /{run_id}: "compare" is not a UUID.
# ---------------------------------------------------------------------------
@router.get(
    "/compare",
    response_model=RunCompareOut,
    summary="Before/after two runs — insight delta, severity mix, health movement",
)
async def compare_runs(
    db: DbSession,
    run_a: Annotated[UUID, Query(description="The earlier run")],
    run_b: Annotated[UUID, Query(description="The later run")],
    user=Depends(require_any_role),
) -> RunCompareOut:
    """Demo scenario 5. Rich enough to render the screen without a second call."""
    a = await analysis_repo.get_scoped(db, run_a, user)
    b = await analysis_repo.get_scoped(db, run_b, user)

    insights = await insight_service.insights_for_runs(db, [a.id, b.id])
    a_insights = insights.get(a.id, [])
    b_insights = insights.get(b.id, [])
    a_index = insight_service.index_by_fingerprint(a_insights)
    b_index = insight_service.index_by_fingerprint(b_insights)

    codes = await _rule_codes(db)

    added, removed, severity_changed, unchanged = [], [], [], []
    for fingerprint in sorted(set(a_index) | set(b_index)):
        prior, current = a_index.get(fingerprint), b_index.get(fingerprint)
        sample = current or prior
        delta = InsightDeltaOut(
            insight_fingerprint=fingerprint,
            rule_code=codes.get(sample.rule_definition_id, ""),
            dimension=str(sample.dimension),
            dimension_value=sample.dimension_value,
            change="unchanged",
            title=sample.title,
            severity_before=_severity_of(prior) if prior else None,
            severity_after=_severity_of(current) if current else None,
            observed_before=prior.observed_value if prior else None,
            observed_after=current.observed_value if current else None,
            threshold_before=prior.threshold_value if prior else None,
            threshold_after=current.threshold_value if current else None,
            affected_before=prior.affected_amount if prior else None,
            affected_after=current.affected_amount if current else None,
            priority_before=prior.priority_score if prior else None,
            priority_after=current.priority_score if current else None,
        )
        if prior is None:
            delta.change = "added"
            added.append(delta)
        elif current is None:
            delta.change = "removed"
            removed.append(delta)
        elif _severity_of(prior) != _severity_of(current):
            delta.change = "severity_changed"
            severity_changed.append(delta)
        else:
            unchanged.append(delta)

    mix_a, mix_b = _mix(a_insights), _mix(b_insights)
    mix_delta = {
        key: mix_b.get(key, 0) - mix_a.get(key, 0)
        for key in sorted(set(mix_a) | set(mix_b))
    }
    health_delta = (
        Decimal(str(b.health_score)) - Decimal(str(a.health_score))
        if a.health_score is not None and b.health_score is not None
        else None
    )
    config_changed = a.config_fingerprint != b.config_fingerprint

    parts = []
    if added:
        parts.append(f"{len(added)} new")
    if removed:
        parts.append(f"{len(removed)} resolved")
    if severity_changed:
        parts.append(f"{len(severity_changed)} changed severity")
    if not parts:
        parts.append("no change in findings")
    summary = (
        f"{', '.join(parts)}; health score "
        f"{a.health_score if a.health_score is not None else 'n/a'} to "
        f"{b.health_score if b.health_score is not None else 'n/a'}. "
        + (
            "Thresholds changed between the runs."
            if config_changed
            else "Same configuration on both runs."
        )
    )

    return RunCompareOut(
        run_a=_side(a, len(a_insights), mix_a),
        run_b=_side(b, len(b_insights), mix_b),
        same_snapshot=a.snapshot_id == b.snapshot_id,
        config_changed=config_changed,
        insight_count_delta=len(b_insights) - len(a_insights),
        health_score_delta=health_delta,
        amount_at_risk_delta=Decimal(str(b.total_amount_at_risk or 0))
        - Decimal(str(a.total_amount_at_risk or 0)),
        opportunity_amount_delta=Decimal(str(b.total_opportunity_amount or 0))
        - Decimal(str(a.total_opportunity_amount or 0)),
        severity_mix_delta=mix_delta,
        added=added,
        removed=removed,
        severity_changed=severity_changed,
        unchanged=unchanged,
        summary=summary,
    )


def _side(run, count: int, mix: dict[str, int]) -> RunCompareSide:
    return RunCompareSide(
        run_id=run.id,
        snapshot_id=run.snapshot_id,
        config_fingerprint=run.config_fingerprint,
        created_at=run.created_at,
        completed_at=run.completed_at,
        status=run.status.value if hasattr(run.status, "value") else str(run.status),
        insights_count=count,
        health_score=run.health_score,
        total_amount_at_risk=Decimal(str(run.total_amount_at_risk or 0)),
        total_opportunity_amount=Decimal(str(run.total_opportunity_amount or 0)),
        severity_mix=mix,
    )


async def _rule_codes(db) -> dict[UUID, str]:
    from sqlalchemy import select

    from app.models.config import RuleDefinition

    rows = (await db.execute(select(RuleDefinition.id, RuleDefinition.code))).all()
    return {row[0]: row[1] for row in rows}


@router.get(
    "",
    response_model=list[AnalysisRunOut],
    summary="Recent analysis runs, scoped to the caller's book",
)
async def list_runs(
    db: DbSession,
    portfolio_id: Annotated[UUID | None, Query()] = None,
    investor_id: Annotated[UUID | None, Query()] = None,
    batch_run_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    user=Depends(require_any_role),
) -> list[AnalysisRunOut]:
    runs = await analysis_repo.list_runs(
        db,
        user,
        portfolio_id=portfolio_id,
        investor_id=investor_id,
        batch_run_id=batch_run_id,
        limit=limit,
    )
    return [AnalysisRunOut.model_validate(r) for r in runs]


@router.get(
    "/{run_id}",
    response_model=AnalysisRunDetail,
    summary="Run status, totals and the health-score breakdown",
)
async def get_run(
    run_id: UUID, db: DbSession, user=Depends(require_any_role)
) -> AnalysisRunDetail:
    run = await analysis_repo.get_scoped(db, run_id, user)
    detail = AnalysisRunDetail.model_validate(run)
    investor = run.portfolio.investor
    detail.investor_id = investor.id
    detail.investor_name = investor.full_name

    insights = await insight_repo.for_run(db, run.id)
    detail.severity_mix = _mix(insights)

    extra = await analysis_service.resolve_run_detail(db, run)
    health = extra.get("health")
    if health:
        detail.health = HealthBreakdownOut(
            score=Decimal(str(health.get("score", run.health_score or 0))),
            total_deduction=Decimal(str(health.get("total_deduction", 0))),
            formula_version=str(health.get("formula_version", "v1")),
            components=[
                HealthComponent(
                    rule_code=str(c.get("rule_code", "")),
                    severity=str(c.get("severity")) if c.get("severity") else None,
                    deduction=Decimal(str(c.get("deduction", 0))),
                    label=c.get("label"),
                )
                for c in health.get("components", [])
            ],
        )
    quality = extra.get("data_quality")
    if quality:
        detail.data_quality = DataQualityOut(
            unmapped_instrument_count=int(quality.get("unmapped_instrument_count", 0)),
            missing_cost_basis_count=int(quality.get("missing_cost_basis_count", 0)),
            stale_price_count=int(quality.get("stale_price_count", 0)),
            duplicate_rows_aggregated=int(quality.get("duplicate_rows_aggregated", 0)),
            zero_value_portfolio=bool(quality.get("zero_value_portfolio", False)),
            unclassified_holdings_count=int(
                quality.get("unclassified_holdings_count", 0)
            ),
        )
        detail.data_quality.has_issues = any(
            [
                detail.data_quality.unmapped_instrument_count,
                detail.data_quality.missing_cost_basis_count,
                detail.data_quality.stale_price_count,
                detail.data_quality.zero_value_portfolio,
            ]
        )
    detail.suppressed = [
        SuppressedFindingOut(
            rule_code=str(s.get("rule_code", "")),
            dimension=str(s.get("dimension", "")),
            dimension_value=str(s.get("dimension_value", "")),
            observed_value=Decimal(str(s.get("observed_value", 0))),
            threshold_value=Decimal(str(s.get("threshold_value", 0))),
            affected_amount=Decimal(str(s.get("affected_amount", 0))),
            suppression_reason=s.get("suppression_reason"),
        )
        for s in extra.get("suppressed", [])
    ]
    detail.rule_errors = extra.get("rule_errors", {}) or {}
    detail.resolved_config = extra.get("resolved_config", {}) or {}
    return detail
