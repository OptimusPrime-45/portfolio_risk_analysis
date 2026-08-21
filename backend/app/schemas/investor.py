import uuid
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class AgeBand(str, Enum):
    UNDER_25 = "<25"
    AGE_25_35 = "25-35"
    UNDER_30 = "<30"
    AGE_30_45 = "30-45"
    AGE_35_45 = "35-45"
    AGE_45_55 = "45-55"
    AGE_45_60 = "45-60"
    AGE_55_65 = "55-65"
    ABOVE_60 = "60+"
    ABOVE_65 = "65+"


class RiskCategory(str, Enum):
    CONSERVATIVE = "conservative"
    MODERATE = "moderate"
    AGGRESSIVE = "aggressive"


class InvestmentObjective(str, Enum):
    GROWTH = "growth"
    AGGRESSIVE_GROWTH = "aggressive_growth"
    BALANCED_GROWTH = "balanced_growth"
    INCOME = "income"
    PRESERVATION = "preservation"
    TAX_SAVING = "tax_saving"
    WEALTH_CREATION = "wealth_creation"
    RETIREMENT = "retirement"
    CAPITAL_APPRECIATION = "capital_appreciation"


class Segment(str, Enum):
    MASS = "mass"
    AFFLUENT = "affluent"
    HNI = "HNI"
    HNI_LOWER = "hni"
    SUPER_HNI = "super_hni"


class KYCStatus(str, Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class InvestorBase(BaseModel):
    client_code: str = Field(
        ...,
        min_length=2,
        max_length=100,
    )

    full_name: str = Field(
        ...,
        min_length=2,
        max_length=255,
    )

    email: Optional[EmailStr] = None

    phone: Optional[str] = Field(
        default=None,
        max_length=30,
    )

    age_band: str

    risk_category: str

    investment_objective: Optional[str] = None

    segment: str

    model_portfolio_id: Optional[uuid.UUID] = None

    investment_horizon_years: Optional[int] = Field(
        default=None,
        ge=0,
    )

    kyc_status: Optional[str] = None


class InvestorCreate(InvestorBase):
    advisor_id: Optional[uuid.UUID] = None
    password: Optional[str] = Field(default=None, min_length=6, description="Initial login password for investor account")


class InvestorUpdate(BaseModel):
    full_name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=255,
    )

    email: Optional[EmailStr] = None
    password: Optional[str] = Field(default=None, min_length=6, description="Update login password")

    phone: Optional[str] = Field(
        default=None,
        max_length=30,
    )

    age_band: Optional[str] = None

    risk_category: Optional[str] = None

    investment_objective: Optional[str] = None

    segment: Optional[str] = None

    model_portfolio_id: Optional[uuid.UUID] = None

    investment_horizon_years: Optional[int] = Field(
        default=None,
        ge=0,
    )

    kyc_status: Optional[str] = None

    is_active: Optional[bool] = None


class InvestorResponse(InvestorBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    advisor_id: uuid.UUID
    is_active: bool
    created_at: datetime
    updated_at: datetime


class InvestorListItemResponse(InvestorResponse):
    primary_portfolio_id: Optional[uuid.UUID] = None
    total_aum: Decimal = Decimal("0.00")
    health_score: Optional[Decimal] = None
    open_insights_count: int = 0
    last_analysed_at: Optional[datetime] = None
    advisor_name: Optional[str] = None


class InvestorDetailResponse(InvestorListItemResponse):
    pass