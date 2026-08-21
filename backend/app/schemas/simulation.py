from pydantic import BaseModel, Field
from typing import List, Optional
import uuid
from decimal import Decimal

class SimulationMutation(BaseModel):
    holding_id: uuid.UUID
    # Amount to add (positive) or remove (negative) in units or value
    delta_units: Optional[Decimal] = None
    delta_value: Optional[Decimal] = None

class SimulationCreate(BaseModel):
    portfolio_id: uuid.UUID
    mutations: List[SimulationMutation]

class SimulationResponse(BaseModel):
    portfolio_id: uuid.UUID
    health_score_before: Decimal
    health_score_after: Decimal
    health_delta: Decimal
    probability_before: Optional[float] = None
    probability_after: Optional[float] = None
