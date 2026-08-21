from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated

from app.core.dependencies import get_db, get_current_user
from app.models.user import User
from app.schemas.simulation import SimulationCreate, SimulationResponse
from app.services.simulation_service import SimulationService

router = APIRouter(prefix="/simulations", tags=["simulations"])

@router.post("", response_model=SimulationResponse)
async def run_simulation(
    data: SimulationCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)]
):
    """
    Run a what-if simulation by passing mutated holdings into the engine
    and returning the expected delta in the portfolio's health score.
    """
    return await SimulationService.run_simulation(
        db=db,
        data=data,
        current_user=current_user
    )
