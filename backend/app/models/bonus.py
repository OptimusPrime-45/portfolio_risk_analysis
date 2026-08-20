"""Bonus-feature tables: fund overlap, what-if simulations, generated reports."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import report_status_enum, report_type_enum

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.analysis import AnalysisRun
    from app.models.instrument import Instrument
    from app.models.investor import Investor
    from app.models.portfolio import Portfolio, PortfolioSnapshot
    from app.models.user import User


class OverlapResult(BaseModel):
    """Pairwise look-through overlap between two funds in one run."""

    __tablename__ = "overlap_results"
    __table_args__ = (
        CheckConstraint(
            "fund_a_instrument_id <> fund_b_instrument_id", name="overlap_distinct_funds"
        ),
        Index(
            "uq_overlap_results_run_fund_pair",
            "analysis_run_id",
            "fund_a_instrument_id",
            "fund_b_instrument_id",
            unique=True,
        ),
    )

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    fund_a_instrument_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("instruments.id", ondelete="RESTRICT"), nullable=False
    )
    fund_b_instrument_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("instruments.id", ondelete="RESTRICT"), nullable=False
    )
    overlap_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    common_holdings_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    overlapping_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    details_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    analysis_run: Mapped["AnalysisRun"] = relationship(
        "AnalysisRun", back_populates="overlap_results"
    )
    fund_a: Mapped["Instrument"] = relationship(
        "Instrument", back_populates="overlaps_as_fund_a", foreign_keys=[fund_a_instrument_id]
    )
    fund_b: Mapped["Instrument"] = relationship(
        "Instrument", back_populates="overlaps_as_fund_b", foreign_keys=[fund_b_instrument_id]
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<OverlapResult {self.overlap_pct}%>"


class Simulation(BaseModel):
    """What-if / rebalancing scenario evaluated against a base snapshot."""

    __tablename__ = "simulations"
    __table_args__ = (
        Index("ix_simulations_portfolio_id_created_at", "portfolio_id", "created_at"),
        Index("ix_simulations_base_snapshot_id", "base_snapshot_id"),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    base_snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolio_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    input_changes_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    resulting_metrics_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    resulting_insights_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    health_score_before: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    health_score_after: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    is_saved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    portfolio: Mapped["Portfolio"] = relationship("Portfolio", back_populates="simulations")
    base_snapshot: Mapped["PortfolioSnapshot"] = relationship(
        "PortfolioSnapshot", back_populates="simulations"
    )
    creator: Mapped["User"] = relationship("User", back_populates="simulations")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Simulation {self.name}>"


class Report(BaseModel):
    """A generated PDF/HTML artefact for a client or advisor."""

    __tablename__ = "reports"
    __table_args__ = (
        Index("ix_reports_investor_id_created_at", "investor_id", "created_at"),
        Index("ix_reports_analysis_run_id", "analysis_run_id"),
    )

    investor_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("investors.id", ondelete="CASCADE"), nullable=False
    )
    analysis_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="SET NULL"), nullable=True
    )
    report_type: Mapped[C.ReportType] = mapped_column(report_type_enum, nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[C.ReportStatus] = mapped_column(
        report_status_enum, nullable=False, default=C.ReportStatus.GENERATING
    )
    generated_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    generated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    investor: Mapped["Investor"] = relationship("Investor", back_populates="reports")
    analysis_run: Mapped[Optional["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="reports"
    )
    generator: Mapped["User"] = relationship("User", back_populates="reports")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Report {self.report_type} status={self.status}>"
