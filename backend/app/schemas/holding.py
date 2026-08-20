"""Normalised holding + instrument read models."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID

from app.core.constants import AssetClass, InstrumentType
from app.schemas.common import ORMModel


class InstrumentOut(ORMModel):
    id: UUID
    name: str
    isin: str | None = None
    scheme_code: str | None = None
    symbol: str | None = None
    instrument_type: InstrumentType
    asset_class: AssetClass
    sub_category: str | None = None
    sector: str | None = None
    industry: str | None = None
    amc_or_issuer: str | None = None
    benchmark_name: str | None = None
    is_unmapped: bool = False


class HoldingOut(ORMModel):
    id: UUID
    snapshot_id: UUID
    instrument_id: UUID
    folio_number: str | None = None
    units: Decimal
    avg_cost_price: Decimal | None = None
    current_price: Decimal
    price_date: date
    invested_value: Decimal
    current_value: Decimal
    unrealised_gain: Decimal
    absolute_return_pct: Decimal | None = None
    weight_pct: Decimal
    asset_class_override: str | None = None
    sector_override: str | None = None
    holding_since: date | None = None
    instrument: InstrumentOut

    @property
    def effective_asset_class(self) -> str:
        return self.asset_class_override or self.instrument.asset_class
