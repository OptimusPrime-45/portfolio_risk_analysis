import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class GoalType(str, Enum):
    RETIREMENT = "retirement"
    HOUSE = "house"
    EDUCATION = "education"
    WEALTH = "wealth"
    OTHER = "other"


class GoalBase(BaseModel):
    goal_type: GoalType
    name: Optional[str] = Field(None, max_length=255)
    target_amount: Decimal = Field(..., gt=0, description="Nominal rupee target")
    target_date: date
    annual_contribution: Decimal = Field(
        default=Decimal("0"),
        ge=0,
        description="Applied at the END of each year by the scenario engine",
    )
    priority: int = Field(default=1, ge=1, description="1 = primary; the MVP ranks on the primary goal")
    notes: Optional[str] = None


class GoalCreate(GoalBase):
    @field_validator("target_date")
    @classmethod
    def target_date_not_in_past(cls, v: date) -> date:
        """
        A goal whose date has passed cannot be projected - the horizon would be
        negative. Rejected at the edge rather than producing a nonsense
        probability downstream.
        """
        if v <= date.today():
            raise ValueError("target_date must be in the future")
        return v


class GoalUpdate(BaseModel):
    goal_type: Optional[GoalType] = None
    name: Optional[str] = Field(None, max_length=255)
    target_amount: Optional[Decimal] = Field(None, gt=0)
    target_date: Optional[date] = None
    annual_contribution: Optional[Decimal] = Field(None, ge=0)
    priority: Optional[int] = Field(None, ge=1)
    notes: Optional[str] = None
    is_active: Optional[bool] = None


class GoalResponse(GoalBase):
    id: uuid.UUID
    investor_id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class GoalListResponse(BaseModel):
    items: List[GoalResponse] = Field(default_factory=list)
    total: int = 0
