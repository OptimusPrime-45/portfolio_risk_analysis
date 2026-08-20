"""Portfolio container, immutable snapshots, holdings and transactions."""
from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import portfolio_source_enum, txn_type_enum

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.analysis import AnalysisRun, PortfolioMetric
    from app.models.batch import IngestionJob
    from app.models.bonus import Simulation
    from app.models.insight import InsightHolding
    from app.models.instrument import Instrument
    from app.models.investor import Investor


class Portfolio(BaseModel):
    """One investor may hold several portfolios (self, spouse, HUF...)."""

    __tablename__ = "portfolios"
    __table_args__ = (Index("ix_portfolios_investor_id", "investor_id"),)

    investor_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("investors.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    base_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    source: Mapped[C.PortfolioSource] = mapped_column(portfolio_source_enum, nullable=False)
    is_primary: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    investor: Mapped["Investor"] = relationship("Investor", back_populates="portfolios")
    snapshots: Mapped[list["PortfolioSnapshot"]] = relationship(
        "PortfolioSnapshot", back_populates="portfolio", cascade="all, delete-orphan"
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        "Transaction", back_populates="portfolio", cascade="all, delete-orphan"
    )
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="portfolio", cascade="all, delete-orphan"
    )
    simulations: Mapped[list["Simulation"]] = relationship(
        "Simulation", back_populates="portfolio", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Portfolio {self.name}>"


class PortfolioSnapshot(BaseModel):
    """Immutable point-in-time state of a portfolio."""

    __tablename__ = "portfolio_snapshots"
    __table_args__ = (
        Index("ix_portfolio_snapshots_portfolio_id_is_latest", "portfolio_id", "is_latest"),
        Index("ix_portfolio_snapshots_as_of_date", "as_of_date"),
        # Exactly one current snapshot per portfolio.
        Index(
            "uq_portfolio_snapshots_one_latest_per_portfolio",
            "portfolio_id",
            unique=True,
            postgresql_where=text("is_latest"),
        ),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        nullable=False,
    )
    ingestion_job_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("ingestion_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    as_of_date: Mapped[date] = mapped_column(Date, nullable=False)
    total_invested_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    total_current_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    total_unrealised_gain: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    cash_balance: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    holdings_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    is_latest: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    portfolio: Mapped["Portfolio"] = relationship("Portfolio", back_populates="snapshots")
    ingestion_job: Mapped[Optional["IngestionJob"]] = relationship(
        "IngestionJob", back_populates="snapshots"
    )
    holdings: Mapped[list["Holding"]] = relationship(
        "Holding", back_populates="snapshot", cascade="all, delete-orphan"
    )
    metrics: Mapped[list["PortfolioMetric"]] = relationship(
        "PortfolioMetric", back_populates="snapshot", cascade="all, delete-orphan"
    )
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="snapshot", cascade="all, delete-orphan"
    )
    simulations: Mapped[list["Simulation"]] = relationship(
        "Simulation", back_populates="base_snapshot", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<PortfolioSnapshot {self.as_of_date} latest={self.is_latest}>"


class Holding(BaseModel):
    """One instrument position inside a snapshot."""

    __tablename__ = "holdings"
    __table_args__ = (
        Index("ix_holdings_snapshot_id", "snapshot_id"),
        Index("ix_holdings_instrument_id", "instrument_id"),
    )

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolio_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    folio_number: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    units: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    avg_cost_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    current_price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    price_date: Mapped[date] = mapped_column(Date, nullable=False)
    invested_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    current_value: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    unrealised_gain: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    absolute_return_pct: Mapped[Optional[Decimal]] = mapped_column(Numeric(9, 4), nullable=True)
    weight_pct: Mapped[Decimal] = mapped_column(
        Numeric(9, 4), nullable=False, default=0, server_default="0"
    )
    asset_class_override: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    sector_override: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    holding_since: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    snapshot: Mapped["PortfolioSnapshot"] = relationship(
        "PortfolioSnapshot", back_populates="holdings"
    )
    instrument: Mapped["Instrument"] = relationship("Instrument", back_populates="holdings")
    insight_holdings: Mapped[list["InsightHolding"]] = relationship(
        "InsightHolding", back_populates="holding", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Holding instrument={self.instrument_id} units={self.units}>"


class Transaction(BaseModel):
    """Optional enrichment feed - SIP detection and holding period."""

    __tablename__ = "transactions"
    __table_args__ = (
        Index("ix_transactions_portfolio_id_txn_date", "portfolio_id", "txn_date"),
        Index("ix_transactions_instrument_id", "instrument_id"),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolios.id", ondelete="CASCADE"),
        nullable=False,
    )
    instrument_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    txn_type: Mapped[C.TxnType] = mapped_column(txn_type_enum, nullable=False)
    txn_date: Mapped[date] = mapped_column(Date, nullable=False)
    units: Mapped[Decimal] = mapped_column(Numeric(20, 4), nullable=False)
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)

    portfolio: Mapped["Portfolio"] = relationship("Portfolio", back_populates="transactions")
    instrument: Mapped["Instrument"] = relationship("Instrument", back_populates="transactions")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Transaction {self.txn_type} {self.amount}>"
