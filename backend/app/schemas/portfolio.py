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