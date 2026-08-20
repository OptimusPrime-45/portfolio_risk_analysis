from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class SimulationActionEnum(str, Enum):
    buy = "buy"
    sell = "sell"


class SimulationChange(BaseModel):
    action: SimulationActionEnum
    instrument_id: UUID
    amount: Decimal = Field(..., gt=0)


class SimulationCreate(BaseModel):
    base_snapshot_id: UUID
    changes: list[SimulationChange] = Field(default_factory=list)
    name: str | None = None
    is_saved: bool = False


class SimulationResponse(BaseModel):
    id: UUID | None = None
    portfolio_id: UUID
    base_snapshot_id: UUID
    name: str | None = None
    input_changes_json: list[dict[str, Any]]
    resulting_metrics_json: dict[str, Any]
    resulting_insights_json: dict[str, Any]
    health_score_before: Decimal
    health_score_after: Decimal
    is_saved: bool

    model_config = ConfigDict(from_attributes=True)
