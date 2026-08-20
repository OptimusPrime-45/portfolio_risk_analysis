import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Insight(Base):
    __tablename__ = "insights"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    investor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("investors.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    rule_definition_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )

    rule_config_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("rule_configs.id", ondelete="RESTRICT"),
        nullable=False,
    )

    insight_fingerprint: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        index=True,
    )

    insight_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    title: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    dimension: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    dimension_value: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    observed_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
    )

    observed_unit: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    observed_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False,
    )

    threshold_value: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
    )

    threshold_operator: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    threshold_source_scope: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )

    breach_magnitude: Mapped[Decimal] = mapped_column(
        Numeric(18, 4),
        nullable=False,
    )

    affected_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False,
    )

    priority_score: Mapped[Decimal] = mapped_column(
        Numeric(6, 2),
        nullable=False,
    )

    severity: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    explanation_text: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    suggested_action: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    evidence_json: Mapped[dict] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
    )

    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="open",
        index=True,
    )

    snoozed_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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

    analysis_run = relationship(
        "AnalysisRun",
        back_populates="insights",
    )

    rule_definition = relationship(
        "RuleDefinition",
        back_populates="insights",
    )

    holdings = relationship(
        "InsightHolding",
        back_populates="insight",
        cascade="all, delete-orphan",
    )

    actions = relationship(
        "InsightAction",
        back_populates="insight",
        cascade="all, delete-orphan",
    )


class InsightHolding(Base):
    __tablename__ = "insight_holdings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    insight_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("insights.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    holding_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("holdings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    contribution_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2),
        nullable=False,
    )

    contribution_weight_pct: Mapped[Decimal] = mapped_column(
        Numeric(9, 4),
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

    insight = relationship(
        "Insight",
        back_populates="holdings",
    )

    holding = relationship(
        "Holding",
        back_populates="insight_links",
    )


class InsightAction(Base):
    __tablename__ = "insight_actions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    insight_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("insights.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    advisor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    action_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    note: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    snooze_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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

    insight = relationship(
        "Insight",
        back_populates="actions",
    )

    advisor = relationship("User")