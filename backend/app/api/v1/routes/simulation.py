"""``/simulations`` — what-if against a mutated copy of the context."""
from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, Request

from app.core.dependencies import DbSession, client_ip, require_any_role
from app.schemas.simulation import SimulationOut, SimulationRequest
from app.services import simulation_service

router = APIRouter()


@router.post(
    "",
    response_model=SimulationOut,
    summary="Run a what-if (persisted only when is_saved)",
)
async def create_simulation(
    payload: SimulationRequest,
    request: Request,
    db: DbSession,
    user=Depends(require_any_role),
) -> SimulationOut:
    """The engine is pure, so this is the same pipeline over a mutated copy.

    Nothing touches the live snapshot; a row appears in ``simulations`` only when
    ``is_saved`` is true.
    """
    return await simulation_service.run_simulation(
        db, payload, user, ip=client_ip(request)
    )


@router.get(
    "/{simulation_id}",
    response_model=SimulationOut,
    summary="Fetch a saved what-if",
)
async def get_simulation(
    simulation_id: UUID, db: DbSession, user=Depends(require_any_role)
) -> SimulationOut:
    row = await simulation_service.get_saved(db, simulation_id, user)
    stored_insights = row.resulting_insights_json or {}
    stored_metrics = row.resulting_metrics_json or {}
    return SimulationOut(
        id=row.id,
        portfolio_id=row.portfolio_id,
        base_snapshot_id=row.base_snapshot_id,
        name=row.name,
        is_saved=row.is_saved,
        created_at=row.created_at,
        health_score_before=row.health_score_before,
        health_score_after=row.health_score_after,
        input_changes_json=row.input_changes_json or {},
        metrics_before=stored_metrics.get("before", {}),
        metrics_after=stored_metrics.get("after", {}),
        insights_before=stored_insights.get("before", []),
        insights_after=stored_insights.get("after", []),
        deltas=stored_insights.get("deltas", []),
    )
