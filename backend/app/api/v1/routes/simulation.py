import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
# Note: we stub a fake user ID for now since dependencies.py is empty.
# In a real scenario, we'd use `from app.core.dependencies import get_current_user`
from app.schemas.simulation import SimulationCreate, SimulationResponse
from app.services.simulation_service import run_simulation

router = APIRouter(tags=["Simulations"])


# Mock user dependency
async def get_current_user():
    return uuid.uuid4()


@router.post(
    "/{portfolio_id}",
    response_model=SimulationResponse,
    summary="Run a what-if simulation on a portfolio",
    status_code=200,
)
async def create_simulation(
    portfolio_id: uuid.UUID,
    request: SimulationCreate,
    db: AsyncSession = Depends(get_db),
    user_id: uuid.UUID = Depends(get_current_user),
) -> SimulationResponse:
    """
    Run a what-if simulation by applying buy/sell actions to a base snapshot.
    If `is_saved` is True or `name` is provided, the simulation is persisted.
    """
    return await run_simulation(
        db=db,
        user_id=user_id,
        portfolio_id=portfolio_id,
        request=request,
    )
