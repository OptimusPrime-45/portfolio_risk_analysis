"""Identity tables: ``users`` and ``advisor_profiles``.

This module is also the single home for every shared SQLAlchemy ``Enum`` type
object. Declaring each native Postgres enum exactly once (and importing that
instance everywhere it is needed) guarantees one ``CREATE TYPE`` per enum in
``Base.metadata`` no matter how many tables reference it.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, String
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.analysis import AnalysisRun
    from app.models.audit import AuditLog
    from app.models.batch import BatchRun, IngestionJob
    from app.models.bonus import Report, Simulation
    from app.models.config import ModelPortfolio, RuleConfig
    from app.models.insight import InsightAction
    from app.models.investor import Investor


def pg_enum(enum_cls: Any, name: str) -> SAEnum:
    """Native Postgres enum that persists the *value*, not the member name."""
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=True,
        create_type=True,
        values_callable=lambda e: [m.value for m in e],
    )


# --------------------------------------------------------------------------
# Shared enum type objects (one instance == one Postgres type)
# --------------------------------------------------------------------------
role_enum = pg_enum(C.Role, "role")
segment_enum = pg_enum(C.Segment, "segment")
risk_category_enum = pg_enum(C.RiskCategory, "risk_category")
age_band_enum = pg_enum(C.AgeBand, "age_band")
investment_objective_enum = pg_enum(C.InvestmentObjective, "investment_objective")
kyc_status_enum = pg_enum(C.KycStatus, "kyc_status")

asset_class_enum = pg_enum(C.AssetClass, "asset_class")
instrument_type_enum = pg_enum(C.InstrumentType, "instrument_type")
portfolio_source_enum = pg_enum(C.PortfolioSource, "portfolio_source")
txn_type_enum = pg_enum(C.TxnType, "txn_type")
file_type_enum = pg_enum(C.FileType, "file_type")
ingestion_status_enum = pg_enum(C.IngestionStatus, "ingestion_status")

insight_type_enum = pg_enum(C.InsightType, "insight_type")
dimension_enum = pg_enum(C.Dimension, "dimension")
metric_dimension_enum = pg_enum(C.MetricDimension, "metric_dimension")
scope_type_enum = pg_enum(C.ScopeType, "scope_type")
operator_enum = pg_enum(C.Operator, "threshold_operator")
observed_unit_enum = pg_enum(C.ObservedUnit, "observed_unit")

severity_enum = pg_enum(C.Severity, "severity")
run_status_enum = pg_enum(C.RunStatus, "run_status")
batch_status_enum = pg_enum(C.BatchStatus, "batch_status")
trigger_type_enum = pg_enum(C.TriggerType, "trigger_type")
insight_status_enum = pg_enum(C.InsightStatus, "insight_status")
action_type_enum = pg_enum(C.ActionType, "action_type")
batch_scope_enum = pg_enum(C.BatchScope, "batch_scope")
report_type_enum = pg_enum(C.ReportType, "report_type")
report_status_enum = pg_enum(C.ReportStatus, "report_status")


class User(BaseModel):
    """Advisor or admin. Governance history must survive, so nothing that
    references a user cascades on delete."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    role: Mapped[C.Role] = mapped_column(role_enum, nullable=False, default=C.Role.ADVISOR)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    # -- relationships ------------------------------------------------------
    creator: Mapped[Optional["User"]] = relationship(
        "User",
        remote_side="User.id",
        back_populates="created_users",
        foreign_keys=lambda: [User.created_by],
    )
    created_users: Mapped[list["User"]] = relationship(
        "User",
        back_populates="creator",
        foreign_keys=lambda: [User.created_by],
    )

    advisor_profile: Mapped[Optional["AdvisorProfile"]] = relationship(
        "AdvisorProfile", back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    investors: Mapped[list["Investor"]] = relationship("Investor", back_populates="advisor")
    ingestion_jobs: Mapped[list["IngestionJob"]] = relationship(
        "IngestionJob", back_populates="uploader"
    )
    model_portfolios: Mapped[list["ModelPortfolio"]] = relationship(
        "ModelPortfolio", back_populates="creator"
    )
    rule_configs: Mapped[list["RuleConfig"]] = relationship(
        "RuleConfig", back_populates="creator", foreign_keys="RuleConfig.created_by"
    )
    analysis_runs: Mapped[list["AnalysisRun"]] = relationship(
        "AnalysisRun", back_populates="triggered_by_user"
    )
    insight_actions: Mapped[list["InsightAction"]] = relationship(
        "InsightAction", back_populates="advisor"
    )
    batch_runs: Mapped[list["BatchRun"]] = relationship("BatchRun", back_populates="initiator")
    simulations: Mapped[list["Simulation"]] = relationship("Simulation", back_populates="creator")
    reports: Mapped[list["Report"]] = relationship("Report", back_populates="generator")
    audit_logs: Mapped[list["AuditLog"]] = relationship("AuditLog", back_populates="actor")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<User {self.email} role={self.role}>"


class AdvisorProfile(BaseModel):
    """1:1 extension of ``users`` for rows where ``role = advisor``."""

    __tablename__ = "advisor_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    employee_code: Mapped[str] = mapped_column(String(50), nullable=False)
    branch: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    segment_focus: Mapped[Optional[C.Segment]] = mapped_column(segment_enum, nullable=True)
    can_override_thresholds: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )

    user: Mapped["User"] = relationship("User", back_populates="advisor_profile")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<AdvisorProfile {self.employee_code}>"
