import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HoldingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    snapshot_id: uuid.UUID
    instrument_id: uuid.UUID

    # Instrument information
    isin: Optional[str] = None
    scheme_code: Optional[str] = None
    symbol: Optional[str] = None
    name: str
    instrument_type: str
    asset_class: str
    sub_category: Optional[str] = None
    sector: Optional[str] = None
    industry: Optional[str] = None
    amc_or_issuer: Optional[str] = None

    # Holding information
    folio_number: Optional[str] = None
    units: Decimal
    avg_cost_price: Optional[Decimal] = None
    current_price: Decimal
    price_date: date
    invested_value: Decimal
    current_value: Decimal
    unrealised_gain: Decimal
    absolute_return_pct: Decimal
    weight_pct: Decimal

    is_unmapped: bool = False


class PortfolioSnapshotResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    portfolio_id: uuid.UUID
    ingestion_job_id: Optional[uuid.UUID] = None

    as_of_date: date

    total_invested_value: Decimal
    total_current_value: Decimal
    total_unrealised_gain: Decimal
    cash_balance: Decimal

    holdings_count: int
    is_latest: bool
    created_at: datetime


class PortfolioMetricResponse(BaseModel):
    id: uuid.UUID
    dimension_type: str
    dimension_value: str
    invested_value: Decimal
    current_value: Decimal
    weight_pct: Decimal
    holdings_count: int

    model_config = ConfigDict(from_attributes=True)


class FundOverlapPair(BaseModel):
    fund_a_id: str
    fund_a_name: str
    fund_b_id: str
    fund_b_name: str
    overlap_pct: str
    shared_holdings_count: int


class FundOverlapMatrix(BaseModel):
    portfolio_id: str
    pairs: List[FundOverlapPair]


class MetricItem(BaseModel):
    name: str
    invested_value: Decimal
    current_value: Decimal
    weight_pct: Decimal
    holdings_count: int


class PortfolioSummaryResponse(BaseModel):
    portfolio_id: uuid.UUID
    snapshot_id: Optional[uuid.UUID] = None
    as_of_date: Optional[date] = None

    total_invested: Decimal
    total_current_value: Decimal
    total_unrealised_gain: Decimal
    absolute_return_pct: Decimal
    cash_balance: Decimal
    holdings_count: int

    health_score: Optional[Decimal] = None

    asset_allocation: List[MetricItem] = Field(
        default_factory=list
    )

    sector_allocation: List[MetricItem] = Field(
        default_factory=list
    )

    category_allocation: List[MetricItem] = Field(
        default_factory=list
    )

    top_holdings: List[HoldingResponse] = Field(
        default_factory=list
    )


# --- Schemas for Editing Portfolio ---

class HoldingInput(BaseModel):
    id: Optional[uuid.UUID] = None
    instrument_id: Optional[uuid.UUID] = None
    name: Optional[str] = None
    scheme_code: Optional[str] = None
    isin: Optional[str] = None
    symbol: Optional[str] = None
    asset_class: Optional[str] = "equity"
    sub_category: Optional[str] = None
    sector: Optional[str] = None
    units: Decimal = Field(..., gt=0)
    avg_cost_price: Optional[Decimal] = Field(None, ge=0)
    current_price: Decimal = Field(..., ge=0)
    folio_number: Optional[str] = None


class HoldingCreateRequest(BaseModel):
    instrument_id: Optional[uuid.UUID] = None
    name: Optional[str] = None
    scheme_code: Optional[str] = None
    isin: Optional[str] = None
    symbol: Optional[str] = None
    asset_class: str = Field("equity")
    sub_category: Optional[str] = None
    sector: Optional[str] = None
    units: Decimal = Field(..., gt=0)
    avg_cost_price: Optional[Decimal] = Field(None, ge=0)
    current_price: Decimal = Field(..., ge=0)
    folio_number: Optional[str] = None


class HoldingUpdateRequest(BaseModel):
    units: Optional[Decimal] = Field(None, gt=0)
    avg_cost_price: Optional[Decimal] = Field(None, ge=0)
    current_price: Optional[Decimal] = Field(None, ge=0)
    asset_class_override: Optional[str] = None
    sector_override: Optional[str] = None
    folio_number: Optional[str] = None


class CashBalanceUpdateRequest(BaseModel):
    cash_balance: Decimal = Field(..., ge=0)


class PortfolioBatchUpdateRequest(BaseModel):
    holdings: List[HoldingInput]
    cash_balance: Optional[Decimal] = Field(None, ge=0)


class PortfolioEditResponse(BaseModel):
    message: str
    portfolio_id: uuid.UUID
    snapshot_id: uuid.UUID
    analysis_run_id: Optional[uuid.UUID] = None
    total_invested_value: Decimal
    total_current_value: Decimal
    total_unrealised_gain: Decimal
    cash_balance: Decimal
    holdings_count: int
    health_score: Optional[Decimal] = None
    summary: Optional[PortfolioSummaryResponse] = None