import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.simulator.whatif import run_whatif_simulation
from app.models.bonus import Simulation
from app.models.portfolio import Portfolio, PortfolioSnapshot
from app.schemas.simulation import SimulationCreate, SimulationResponse


async def run_simulation(
    db: AsyncSession,
    user_id: uuid.UUID,
    portfolio_id: uuid.UUID,
    request: SimulationCreate,
) -> SimulationResponse:
    # 1. Verify portfolio exists and user has access
    # Assuming user ownership checks are handled by the caller or here.
    # We fetch the portfolio to ensure it's valid.
    result = await db.execute(
        select(Portfolio).where(Portfolio.id == portfolio_id)
    )
    portfolio = result.scalar_one_or_none()
    if not portfolio:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Portfolio not found",
        )
        
    # Check if investor_id is accessible by user_id
    # (Leaving this out as require_investor_access is typically a route dependency, 
    # but we assume the portfolio belongs to an accessible investor).

    # 2. Verify snapshot exists
    result = await db.execute(
        select(PortfolioSnapshot).where(
            PortfolioSnapshot.id == request.base_snapshot_id,
            PortfolioSnapshot.portfolio_id == portfolio_id,
        )
    )
    snapshot = result.scalar_one_or_none()
    if not snapshot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Base snapshot not found for this portfolio",
        )

    # 3. Call the engine simulator
    changes_dict = [
        {"action": c.action.value, "instrument_id": str(c.instrument_id), "amount": str(c.amount)}
        for c in request.changes
    ]
    
    # This will raise NotImplementedError right now due to missing engine.
    health_before, health_after, metrics_json, insights_json = run_whatif_simulation(
        snapshot_id=request.base_snapshot_id,
        changes=changes_dict,
    )

    simulation_id = None
    
    # 4. Save to DB if requested
    if request.is_saved or request.name:
        simulation_name = request.name or "Untitled Simulation"
        simulation = Simulation(
            portfolio_id=portfolio_id,
            base_snapshot_id=request.base_snapshot_id,
            created_by=user_id,
            name=simulation_name,
            input_changes_json=changes_dict,
            resulting_metrics_json=metrics_json,
            resulting_insights_json=insights_json,
            health_score_before=health_before,
            health_score_after=health_after,
            is_saved=True,
        )
        db.add(simulation)
        await db.commit()
        await db.refresh(simulation)
        simulation_id = simulation.id

    return SimulationResponse(
        id=simulation_id,
        portfolio_id=portfolio_id,
        base_snapshot_id=request.base_snapshot_id,
        name=request.name,
        input_changes_json=changes_dict,
        resulting_metrics_json=metrics_json,
        resulting_insights_json=insights_json,
        health_score_before=health_before,
        health_score_after=health_after,
        is_saved=request.is_saved or bool(request.name),
    )
