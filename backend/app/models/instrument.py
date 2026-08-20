"""Instrument master data and mutual-fund look-through constituents."""
from __future__ import annotations

import uuid
from datetime import date
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Date, ForeignKey, Index, Numeric, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import asset_class_enum, instrument_type_enum

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.bonus import OverlapResult
    from app.models.portfolio import Holding, Transaction


class Instrument(BaseModel):
    """Securities, funds and cash lines referenced by holdings."""

    __tablename__ = "instruments"
    __table_args__ = (
        Index("ix_instruments_isin", "isin"),
        Index("ix_instruments_asset_class_sub_category", "asset_class", "sub_category"),
        Index("ix_instruments_sector", "sector"),
    )

    isin: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    scheme_code: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    symbol: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    instrument_type: Mapped[C.InstrumentType] = mapped_column(instrument_type_enum, nullable=False)
    asset_class: Mapped[C.AssetClass] = mapped_column(
        asset_class_enum, nullable=False, default=C.AssetClass.UNCLASSIFIED
    )
    sub_category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sector: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    industry: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    amc_or_issuer: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    benchmark_name: Mapped[Optional[str]] = mapped_column(String(150), nullable=True)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    is_unmapped: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    # -- relationships ------------------------------------------------------
    holdings: Mapped[list["Holding"]] = relationship("Holding", back_populates="instrument")
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="instrument"
    )
    fund_holdings: Mapped[list["FundHolding"]] = relationship(
        "FundHolding",
        back_populates="fund",
        foreign_keys="FundHolding.fund_instrument_id",
        cascade="all, delete-orphan",
    )
    held_in_funds: Mapped[list["FundHolding"]] = relationship(
        "FundHolding",
        back_populates="underlying",
        foreign_keys="FundHolding.underlying_instrument_id",
    )
    overlaps_as_fund_a: Mapped[list["OverlapResult"]] = relationship(
        "OverlapResult",
        back_populates="fund_a",
        foreign_keys="OverlapResult.fund_a_instrument_id",
    )
    overlaps_as_fund_b: Mapped[list["OverlapResult"]] = relationship(
        "OverlapResult",
        back_populates="fund_b",
        foreign_keys="OverlapResult.fund_b_instrument_id",
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Instrument {self.isin or self.symbol or self.name}>"


class FundHolding(BaseModel):
    """A fund's underlying constituent - powers the overlap analysis."""

    __tablename__ = "fund_holdings"
    __table_args__ = (
        Index("ix_fund_holdings_fund_instrument_id", "fund_instrument_id"),
        Index("ix_fund_holdings_underlying_isin", "underlying_isin"),
    )

    fund_instrument_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
    )
    underlying_instrument_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="SET NULL"),
        nullable=True,
    )
    underlying_name: Mapped[str] = mapped_column(String(255), nullable=False)
    underlying_isin: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    sector: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    weight_pct: Mapped[float] = mapped_column(Numeric(9, 4), nullable=False)
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)

    fund: Mapped["Instrument"] = relationship(
        "Instrument", back_populates="fund_holdings", foreign_keys=[fund_instrument_id]
    )
    underlying: Mapped[Optional["Instrument"]] = relationship(
        "Instrument", back_populates="held_in_funds", foreign_keys=[underlying_instrument_id]
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<FundHolding {self.underlying_name} {self.weight_pct}%>"
