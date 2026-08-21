import uuid
from typing import List, Optional
from pydantic import BaseModel, Field


class InstrumentResponse(BaseModel):
    id: uuid.UUID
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
    benchmark_name: Optional[str] = None
    currency: str = "INR"

    class Config:
        from_attributes = True


class InstrumentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    isin: Optional[str] = Field(None, max_length=20)
    scheme_code: Optional[str] = Field(None, max_length=100)
    symbol: Optional[str] = Field(None, max_length=100)
    instrument_type: str = Field("mutual_fund", max_length=30)
    asset_class: str = Field("equity", max_length=30)
    sub_category: Optional[str] = Field(None, max_length=100)
    sector: Optional[str] = Field(None, max_length=100)
    amc_or_issuer: Optional[str] = Field(None, max_length=255)


class InstrumentSearchResponse(BaseModel):
    items: List[InstrumentResponse]
    total: int
