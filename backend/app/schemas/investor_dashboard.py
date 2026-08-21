import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class AdvisorContactSummary(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str
    phone: Optional[str] = None
    firm_name: Optional[str] = None


class InvestorProfileSummary(BaseModel):
    id: uuid.UUID
    client_code: str
    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    risk_category: str
    investment_objective: Optional[str] = None
    segment: str
    age_band: str
    kyc_status: Optional[str] = None
    investment_horizon_years: Optional[int] = None
    model_portfolio_name: Optional[str] = None


class PortfolioOverviewSummary(BaseModel):
    portfolio_id: uuid.UUID
    name: str
    total_current_value: Decimal = Decimal("0.00")
    total_invested_value: Decimal = Decimal("0.00")
    total_unrealised_gain: Decimal = Decimal("0.00")
    absolute_return_pct: Decimal = Decimal("0.00")
    cash_balance: Decimal = Decimal("0.00")
    holdings_count: int = 0
    as_of_date: Optional[date] = None
    health_score: Optional[Decimal] = None
    last_analysed_at: Optional[datetime] = None


class AssetAllocationComparison(BaseModel):
    asset_class: str
    current_value: Decimal
    weight_pct: Decimal
    target_weight_pct: Optional[Decimal] = None
    min_weight_pct: Optional[Decimal] = None
    max_weight_pct: Optional[Decimal] = None
    status: str = "in_band"  # in_band, overweight, underweight


class SectorExposureSummary(BaseModel):
    sector: str
    current_value: Decimal
    weight_pct: Decimal


class HoldingItemSummary(BaseModel):
    id: uuid.UUID
    instrument_name: str
    instrument_code: Optional[str] = None
    asset_class: str
    category: Optional[str] = None
    sector: Optional[str] = None
    units: Decimal
    avg_cost_price: Decimal
    current_price: Decimal
    price_date: Optional[date] = None
    invested_value: Decimal
    current_value: Decimal
    unrealised_gain: Decimal
    return_pct: Decimal
    weight_pct: Decimal


class CandidateActionSummary(BaseModel):
    rule_code: str
    description: str
    amount: Decimal
    delta_probability: Optional[Decimal] = None
    probability_after: Optional[Decimal] = None


class InvestorGoalSummary(BaseModel):
    id: uuid.UUID
    name: Optional[str] = None
    goal_type: str
    target_amount: Decimal
    target_date: date
    annual_contribution: Decimal
    horizon_years: int
    priority: int
    probability: Optional[Decimal] = None
    median_wealth: Optional[Decimal] = None
    p5_wealth: Optional[Decimal] = None
    p95_wealth: Optional[Decimal] = None
    expected_terminal_wealth: Optional[Decimal] = None
    on_track_status: str = "unknown"  # on_track, moderate_risk, high_risk, unknown


class InvestorInsightSummary(BaseModel):
    id: uuid.UUID
    rule_code: str
    category: str
    severity: str
    title: str
    description: str
    recommendation: Optional[str] = None
    amount_at_stake: Decimal
    status: str
    candidate_actions: List[CandidateActionSummary] = []


class InvestorDashboardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    investor: InvestorProfileSummary
    advisor: Optional[AdvisorContactSummary] = None
    portfolio: Optional[PortfolioOverviewSummary] = None
    asset_allocation: List[AssetAllocationComparison] = []
    sector_exposure: List[SectorExposureSummary] = []
    holdings: List[HoldingItemSummary] = []
    goals: List[InvestorGoalSummary] = []
    insights: List[InvestorInsightSummary] = []
    generated_at: datetime = Field(default_factory=datetime.utcnow)
