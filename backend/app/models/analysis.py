"""Analysis execution records and cached per-snapshot aggregates."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import metric_dimension_enum, run_status_enum, trigger_type_enum

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.batch import BatchRun
    from app.models.bonus import OverlapResult, Report
    from app.models.insight import Insight
    from app.models.portfolio import Portfolio, PortfolioSnapshot
    from app.models.user import User


class AnalysisRun(BaseModel):
    """One execution of the rule engine over a snapshot."""

    __tablename__ = "analysis_runs"
    __table_args__ = (
        Index("ix_analysis_runs_portfolio_id_created_at", "portfolio_id", "created_at"),
        Index("ix_analysis_runs_snapshot_id", "snapshot_id"),
        Index("ix_analysis_runs_batch_run_id", "batch_run_id"),
        Index("ix_analysis_runs_status", "status"),
    )

    portfolio_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("portfolios.id", ondelete="CASCADE"), nullable=False
    )
    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolio_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    batch_run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("batch_runs.id", ondelete="SET NULL"), nullable=True
    )
    triggered_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    trigger_type: Mapped[C.TriggerType] = mapped_column(trigger_type_enum, nullable=False)
    config_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[C.RunStatus] = mapped_column(
        run_status_enum, nullable=False, default=C.RunStatus.QUEUED
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    insights_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    total_amount_at_risk: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    total_opportunity_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    health_score: Mapped[Optional[Decimal]] = mapped_column(Numeric(6, 2), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    portfolio: Mapped["Portfolio"] = relationship("Portfolio", back_populates="analysis_runs")
    snapshot: Mapped["PortfolioSnapshot"] = relationship(
        "PortfolioSnapshot", back_populates="analysis_runs"
    )
    batch_run: Mapped[Optional["BatchRun"]] = relationship(
        "BatchRun", back_populates="analysis_runs"
    )
    triggered_by_user: Mapped["User"] = relationship("User", back_populates="analysis_runs")
    insights: Mapped[list["Insight"]] = relationship(
        "Insight", back_populates="analysis_run", cascade="all, delete-orphan"
    )
    overlap_results: Mapped[list["OverlapResult"]] = relationship(
        "OverlapResult", back_populates="analysis_run", cascade="all, delete-orphan"
    )
    reports: Mapped[list["Report"]] = relationship("Report", back_populates="analysis_run")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<AnalysisRun {self.id} status={self.status}>"


class PortfolioMetric(BaseModel):
    """Cached normalised aggregate for one dimension slice of a snapshot."""

    __tablename__ = "portfolio_metrics"
    __table_args__ = (
        UniqueConstraint(
            "snapshot_id",
            "dimension_type",
            "dimension_value",
            name="uq_portfolio_metrics_snapshot_dimension",
        ),
        Index("ix_portfolio_metrics_snapshot_id_dimension_type", "snapshot_id", "dimension_type"),
    )

    snapshot_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("portfolio_snapshots.id", ondelete="CASCADE"),
        nullable=False,
    )
    dimension_type: Mapped[C.MetricDimension] = mapped_column(
        metric_dimension_enum, nullable=False
    )
    dimension_value: Mapped[str] = mapped_column(String(200), nullable=False)
    invested_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    current_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    weight_pct: Mapped[Decimal] = mapped_column(
        Numeric(9, 4), nullable=False, default=0, server_default="0"
    )
    holdings_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )

    snapshot: Mapped["PortfolioSnapshot"] = relationship(
        "PortfolioSnapshot", back_populates="metrics"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<PortfolioMetric {self.dimension_type}={self.dimension_value}>"
