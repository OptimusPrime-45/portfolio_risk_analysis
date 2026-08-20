"""Bulk orchestration: ``batch_runs`` and ``ingestion_jobs``."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import (
    batch_scope_enum,
    batch_status_enum,
    file_type_enum,
    ingestion_status_enum,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.analysis import AnalysisRun
    from app.models.investor import Investor
    from app.models.portfolio import PortfolioSnapshot
    from app.models.user import User


class BatchRun(BaseModel):
    """Fan-out analysis across a book, the firm or a segment."""

    __tablename__ = "batch_runs"
    __table_args__ = (
        Index("ix_batch_runs_initiated_by_created_at", "initiated_by", "created_at"),
        Index("ix_batch_runs_status", "status"),
    )

    initiated_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    scope: Mapped[C.BatchScope] = mapped_column(batch_scope_enum, nullable=False)
    scope_ref_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    investor_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    completed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    failed_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    status: Mapped[C.BatchStatus] = mapped_column(
        batch_status_enum, nullable=False, default=C.BatchStatus.QUEUED
    )
    summary_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    initiator: Mapped["User"] = relationship("User", back_populates="batch_runs")
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="batch_run"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<BatchRun {self.scope} status={self.status}>"


class IngestionJob(BaseModel):
    """One uploaded CAS / holdings file and its validation outcome."""

    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        Index("ix_ingestion_jobs_uploaded_by_created_at", "uploaded_by", "created_at"),
        Index("ix_ingestion_jobs_investor_id", "investor_id"),
        Index("ix_ingestion_jobs_status", "status"),
    )

    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    investor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("investors.id", ondelete="SET NULL"), nullable=True
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_type: Mapped[C.FileType] = mapped_column(file_type_enum, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    error_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    status: Mapped[C.IngestionStatus] = mapped_column(
        ingestion_status_enum, nullable=False, default=C.IngestionStatus.PENDING
    )
    error_report_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )

    uploader: Mapped["User"] = relationship("User", back_populates="ingestion_jobs")
    investor: Mapped[Optional["Investor"]] = relationship(
        "Investor", back_populates="ingestion_jobs"
    )
    snapshots: Mapped[list["PortfolioSnapshot"]] = relationship(
        "PortfolioSnapshot", back_populates="ingestion_job"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<IngestionJob {self.file_name} status={self.status}>"
