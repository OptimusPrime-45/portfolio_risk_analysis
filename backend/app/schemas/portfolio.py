"""Portfolio, snapshot and summary read models."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import Field

from app.core.constants import PortfolioSource
from app.schemas.common import APIModel, ORMModel


class PortfolioOut(ORMModel):
    id: UUID
    investor_id: UUID
    name: str
    base_currency: str = "INR"
    source: PortfolioSource
    is_primary: bool = False
    created_at: datetime | None = None


class SnapshotOut(ORMModel):
    id: UUID
    portfolio_id: UUID
    ingestion_job_id: UUID | None = None
    as_of_date: date
    total_invested_value: Decimal
    total_current_value: Decimal
    total_unrealised_gain: Decimal
    cash_balance: Decimal
    holdings_count: int
    is_latest: bool
    created_at: datetime | None = None


class AllocationSlice(APIModel):
    """One row of an allocation view (asset_class / sector / instrument / …)."""

    dimension_type: str
    dimension_value: str
    invested_value: Decimal
    current_value: Decimal
    weight_pct: Decimal
    holdings_count: int
    #: Present on the asset-class view when the investor has a model portfolio.
    model_min_pct: Decimal | None = None
    model_target_pct: Decimal | None = None
    model_max_pct: Decimal | None = None
    drift_pp: Decimal | None = None


class DataQualityOut(APIModel):
    """README section 17 banners: what the advisor must not be surprised by."""

    unmapped_instrument_count: int = 0
    missing_cost_basis_count: int = 0
    stale_price_count: int = 0
    duplicate_rows_aggregated: int = 0
    zero_value_portfolio: bool = False
    unclassified_holdings_count: int = 0
    stale_price_days: int = 7
    oldest_price_date: date | None = None
    has_issues: bool = False
    notices: list[str] = Field(default_factory=list)


class PortfolioTotals(APIModel):
    total_invested_value: Decimal = Decimal("0")
    total_current_value: Decimal = Decimal("0")
    total_unrealised_gain: Decimal = Decimal("0")
    absolute_return_pct: Decimal = Decimal("0")
    cash_balance: Decimal = Decimal("0")
    holdings_count: int = 0
    as_of_date: date | None = None


class PortfolioSummaryOut(APIModel):
    portfolio: PortfolioOut
    investor_id: UUID
    investor_name: str
    snapshot: SnapshotOut | None = None
    totals: PortfolioTotals = Field(default_factory=PortfolioTotals)
    #: dimension_type -> ordered slices. Always contains the five
    #: ``MetricDimension`` keys, empty list when a snapshot has not been analysed.
    allocation: dict[str, list[AllocationSlice]] = Field(default_factory=dict)
    data_quality: DataQualityOut = Field(default_factory=DataQualityOut)
    latest_analysis_run_id: UUID | None = None
    health_score: Decimal | None = None
    open_insights_count: int = 0


class OverlapPairOut(APIModel):
    fund_a_instrument_id: UUID
    fund_a_name: str
    fund_b_instrument_id: UUID
    fund_b_name: str
    overlap_pct: Decimal
    common_holdings_count: int
    overlapping_amount: Decimal
    common_holdings: list[dict] = Field(default_factory=list)


class OverlapMatrixOut(APIModel):
    portfolio_id: UUID
    snapshot_id: UUID | None = None
    funds: list[dict] = Field(default_factory=list)
    pairs: list[OverlapPairOut] = Field(default_factory=list)
    max_overlap_pct: Decimal | None = None
    note: str | None = None
