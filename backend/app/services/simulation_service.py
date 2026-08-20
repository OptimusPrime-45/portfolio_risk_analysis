"""What-if simulation: same engine, mutated copy of the context, nothing written.

``app.engine.simulator.whatif.simulate`` deep-copies the context before applying
changes, so the live snapshot is untouched by construction. A row lands in
``simulations`` only when the advisor asks to save it.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.engine.contracts import EngineResult, ScoredFinding
from app.engine.simulator.whatif import SimulationError, simulate
from app.models.bonus import Simulation
from app.models.portfolio import Portfolio
from app.repositories import portfolio_repo
from app.schemas.analysis import HealthBreakdownOut, HealthComponent
from app.schemas.simulation import (
    SimulationDeltaOut,
    SimulationInsightOut,
    SimulationOut,
    SimulationRequest,
)
from app.services import analysis_service, audit_service

logger = get_logger(__name__)


def _insight_out(scored: ScoredFinding) -> SimulationInsightOut:
    finding = scored.finding
    return SimulationInsightOut(
        rule_code=scored.rule_code,
        insight_fingerprint=scored.fingerprint,
        title=finding.title,
        dimension=str(finding.dimension),
        dimension_value=finding.dimension_value,
        severity=str(scored.severity),
        observed_value=Decimal(str(finding.observed_value)),
        threshold_value=Decimal(str(finding.threshold_value)),
        affected_amount=Decimal(str(finding.affected_amount)),
        priority_score=Decimal(str(scored.priority_score)),
        explanation_text=scored.explanation_text,
        suggested_action=scored.suggested_action,
    )


def _health_out(result: EngineResult) -> HealthBreakdownOut | None:
    if result.health is None:
        return None
    return HealthBreakdownOut(
        score=Decimal(str(result.health.score)),
        total_deduction=Decimal(str(result.health.total_deduction)),
        formula_version=result.health.formula_version,
        components=[
            HealthComponent(
                rule_code=str(c.get("rule_code", "")),
                severity=str(c.get("severity")) if c.get("severity") is not None else None,
                deduction=Decimal(str(c.get("deduction", 0))),
                label=c.get("label"),
            )
            for c in result.health.components
        ],
    )


def _metrics_out(result: EngineResult) -> dict[str, Any]:
    out: dict[str, list[dict[str, Any]]] = {}
    for slice_ in result.metrics:
        out.setdefault(slice_.dimension_type, []).append(
            {
                "dimension_value": slice_.dimension_value,
                "current_value": slice_.current_value,
                "invested_value": slice_.invested_value,
                "weight_pct": slice_.weight_pct,
                "holdings_count": slice_.holdings_count,
            }
        )
    return audit_service.jsonable(out)


def _deltas(before: EngineResult, after: EngineResult) -> list[SimulationDeltaOut]:
    b = {s.fingerprint: s for s in before.scored}
    a = {s.fingerprint: s for s in after.scored}
    rows: list[SimulationDeltaOut] = []
    for fingerprint in sorted(set(b) | set(a)):
        prior, current = b.get(fingerprint), a.get(fingerprint)
        sample = current or prior
        if prior is not None and current is None:
            change = "resolved"
        elif prior is None and current is not None:
            change = "added"
        elif str(prior.severity) != str(current.severity):
            change = "severity_changed"
        else:
            change = "unchanged"
        rows.append(
            SimulationDeltaOut(
                insight_fingerprint=fingerprint,
                rule_code=sample.rule_code,
                dimension_value=sample.finding.dimension_value,
                change=change,
                severity_before=str(prior.severity) if prior else None,
                severity_after=str(current.severity) if current else None,
                affected_before=(
                    Decimal(str(prior.finding.affected_amount)) if prior else None
                ),
                affected_after=(
                    Decimal(str(current.finding.affected_amount)) if current else None
                ),
            )
        )
    return rows


def _summary(before: EngineResult, after: EngineResult, deltas) -> str:
    resolved = sum(1 for d in deltas if d.change == "resolved")
    added = sum(1 for d in deltas if d.change == "added")
    health_before = before.health.score if before.health else Decimal("0")
    health_after = after.health.score if after.health else Decimal("0")
    move = health_after - health_before
    direction = "up" if move > 0 else ("down" if move < 0 else "unchanged")
    return (
        f"{resolved} insight(s) would resolve, {added} would appear; "
        f"health score {direction} {abs(move)} points "
        f"({health_before} to {health_after})."
    )


async def run_simulation(
    db: AsyncSession,
    payload: SimulationRequest,
    user: Any,
    *,
    ip: str | None = None,
) -> SimulationOut:
    portfolio: Portfolio = await portfolio_repo.get_scoped(db, payload.portfolio_id, user)

    snapshot = (
        await portfolio_repo.get_snapshot(db, payload.snapshot_id)
        if payload.snapshot_id
        else await portfolio_repo.latest_snapshot(db, portfolio.id)
    )
    if snapshot is None or snapshot.portfolio_id != portfolio.id:
        raise NotFoundError("No snapshot to simulate against for this portfolio")

    ctx, investor_ctx, investor = await analysis_service.build_contexts(db, snapshot)
    config = await analysis_service.build_engine_config(db, investor, investor_ctx)

    changes = [c.to_engine() for c in payload.changes]
    try:
        result = simulate(ctx, investor_ctx, config, changes)
    except SimulationError as exc:
        raise ValidationError(str(exc)) from exc

    deltas = _deltas(result.before, result.after)
    out = SimulationOut(
        portfolio_id=portfolio.id,
        base_snapshot_id=snapshot.id,
        name=payload.name,
        is_saved=payload.is_saved,
        health_score_before=Decimal(str(result.health_before)),
        health_score_after=Decimal(str(result.health_after)),
        health_before=_health_out(result.before),
        health_after=_health_out(result.after),
        input_changes_json=audit_service.jsonable(
            {"changes": changes, "config_fingerprint": config.fingerprint}
        ),
        metrics_before=_metrics_out(result.before),
        metrics_after=_metrics_out(result.after),
        insights_before=[_insight_out(s) for s in result.before.scored],
        insights_after=[_insight_out(s) for s in result.after.scored],
        deltas=deltas,
        total_amount_at_risk_before=Decimal(str(result.before.total_amount_at_risk)),
        total_amount_at_risk_after=Decimal(str(result.after.total_amount_at_risk)),
        summary=_summary(result.before, result.after, deltas),
    )

    if not payload.is_saved:
        return out  # nothing persisted -- the whole point of a what-if

    row = Simulation(
        portfolio_id=portfolio.id,
        base_snapshot_id=snapshot.id,
        created_by=user.id,
        name=payload.name,
        input_changes_json=out.input_changes_json,
        resulting_metrics_json=audit_service.jsonable(
            {"before": out.metrics_before, "after": out.metrics_after}
        ),
        resulting_insights_json=audit_service.jsonable(
            {
                "before": [i.model_dump() for i in out.insights_before],
                "after": [i.model_dump() for i in out.insights_after],
                "deltas": [d.model_dump() for d in out.deltas],
            }
        ),
        health_score_before=out.health_score_before,
        health_score_after=out.health_score_after,
        is_saved=True,
    )
    db.add(row)
    await db.flush()
    await audit_service.log(
        db,
        actor_user_id=user.id,
        action="SIMULATION_SAVED",
        entity_type="simulation",
        entity_id=row.id,
        after={"portfolio_id": portfolio.id, "changes": changes, "name": payload.name},
        ip=ip,
    )
    await db.commit()
    out.id = row.id
    out.created_at = row.created_at
    return out


async def get_saved(db: AsyncSession, simulation_id: UUID, user: Any) -> Simulation:
    simulation = await db.get(Simulation, simulation_id)
    if simulation is None:
        raise NotFoundError(f"Simulation {simulation_id} not found")
    await portfolio_repo.get_scoped(db, simulation.portfolio_id, user)
    return simulation
