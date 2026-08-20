"""Investor (client-book) schemas."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.core.constants import (
    AgeBand,
    InvestmentObjective,
    KycStatus,
    RiskCategory,
    Segment,
)
from app.schemas.common import APIModel, ORMModel


class ModelAllocationOut(ORMModel):
    asset_class: str
    min_pct: Decimal
    target_pct: Decimal
    max_pct: Decimal


class ModelPortfolioOut(ORMModel):
    id: UUID
    name: str
    risk_category: RiskCategory
    version: int
    description: str | None = None
    allocations: list[ModelAllocationOut] = Field(default_factory=list)


class InvestorCreate(APIModel):
    client_code: str = Field(min_length=1, max_length=50)
    full_name: str = Field(min_length=1, max_length=200)
    age_band: AgeBand
    risk_category: RiskCategory
    segment: Segment
    email: str | None = None
    phone: str | None = None
    investment_objective: InvestmentObjective | None = None
    model_portfolio_id: UUID | None = None
    investment_horizon_years: int | None = Field(default=None, ge=0, le=60)
    kyc_status: KycStatus | None = None
    #: Admins may create on behalf of an advisor; advisors always own their own.
    advisor_id: UUID | None = None


class InvestorUpdate(APIModel):
    full_name: str | None = Field(default=None, max_length=200)
    email: str | None = None
    phone: str | None = None
    age_band: AgeBand | None = None
    risk_category: RiskCategory | None = None
    segment: Segment | None = None
    investment_objective: InvestmentObjective | None = None
    model_portfolio_id: UUID | None = None
    investment_horizon_years: int | None = Field(default=None, ge=0, le=60)
    kyc_status: KycStatus | None = None
    is_active: bool | None = None


class InvestorOut(ORMModel):
    id: UUID
    advisor_id: UUID
    client_code: str
    full_name: str
    email: str | None = None
    phone: str | None = None
    age_band: AgeBand
    risk_category: RiskCategory
    segment: Segment
    investment_objective: InvestmentObjective | None = None
    model_portfolio_id: UUID | None = None
    investment_horizon_years: int | None = None
    kyc_status: KycStatus | None = None
    is_active: bool = True
    created_at: datetime | None = None


class InvestorPortfolioBrief(APIModel):
    id: UUID
    name: str
    is_primary: bool = False
    latest_snapshot_id: UUID | None = None
    as_of_date: date | None = None
    total_current_value: Decimal = Decimal("0")
    holdings_count: int = 0


class InvestorListItem(InvestorOut):
    """Row of the book list: enough for the dashboard table without a fan-out."""

    advisor_name: str | None = None
    model_portfolio_name: str | None = None
    health_score: Decimal | None = None
    open_insights_count: int = 0
    total_current_value: Decimal = Decimal("0")
    last_analysed_at: datetime | None = None


class InvestorDetail(InvestorListItem):
    model_portfolio: ModelPortfolioOut | None = None
    portfolios: list[InvestorPortfolioBrief] = Field(default_factory=list)
    latest_analysis_run_id: UUID | None = None
