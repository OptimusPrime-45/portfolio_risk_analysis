import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Numeric,
    String,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Instrument(Base):
    __tablename__ = "instruments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    isin: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
        index=True,
    )

    scheme_code: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    symbol: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    instrument_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    asset_class: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    sub_category: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    sector: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    industry: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    amc_or_issuer: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    benchmark_name: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )

    currency: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="INR",
    )

    is_unmapped: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    holdings = relationship(
        "Holding",
        back_populates="instrument",
    )

    transactions = relationship(
        "Transaction",
        back_populates="instrument",
    )

    fund_holdings_as_fund = relationship(
        "FundHolding",
        foreign_keys="FundHolding.fund_instrument_id",
        back_populates="fund_instrument",
    )

    fund_holdings_as_underlying = relationship(
        "FundHolding",
        foreign_keys="FundHolding.underlying_instrument_id",
        back_populates="underlying_instrument",
    )


class FundHolding(Base):
    __tablename__ = "fund_holdings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    fund_instrument_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    underlying_instrument_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    underlying_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    underlying_isin: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )

    sector: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )

    weight_pct: Mapped[Decimal] = mapped_column(
        Numeric(9, 4),
        nullable=False,
    )

    as_of_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    fund_instrument = relationship(
        "Instrument",
        foreign_keys=[fund_instrument_id],
        back_populates="fund_holdings_as_fund",
    )

    underlying_instrument = relationship(
        "Instrument",
        foreign_keys=[underlying_instrument_id],
        back_populates="fund_holdings_as_underlying",
    )