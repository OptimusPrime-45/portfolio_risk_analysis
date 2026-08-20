from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FundOverlapResult(BaseModel):
    fund_a_id: UUID
    fund_a_name: str
    fund_b_id: UUID
    fund_b_name: str
    overlap_pct: Decimal
    common_holdings_count: int
    overlapping_amount: Decimal
    details_json: list[dict[str, Any]]

    model_config = ConfigDict(from_attributes=True)


class PortfolioOverlapResponse(BaseModel):
    portfolio_id: UUID
    overlaps: list[FundOverlapResult]
