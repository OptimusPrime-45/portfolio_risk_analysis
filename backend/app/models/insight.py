"""Insights plus their evidence links and the advisor workflow trail."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import (
    action_type_enum,
    dimension_enum,
    insight_status_enum,
    insight_type_enum,
    observed_unit_enum,
    operator_enum,
    severity_enum,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.analysis import AnalysisRun
    from app.models.config import RuleConfig, RuleDefinition
    from app.models.investor import Investor
    from app.models.portfolio import Holding
    from app.models.user import User


class Insight(BaseModel):
    """A single rule breach or opportunity produced by an analysis run."""

    __tablename__ = "insights"
    __table_args__ = (
        # Action-queue index: filter by investor + status, sort by severity and
        # priority score descending.
        Index(
            "ix_insights_queue",
            "investor_id",
            "status",
            "severity",
            text("priority_score DESC"),
        ),
        Index("ix_insights_analysis_run_id", "analysis_run_id"),
        Index("ix_insights_insight_fingerprint", "insight_fingerprint"),
        Index("ix_insights_rule_definition_id", "rule_definition_id"),
    )

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False
    )
    investor_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("investors.id", ondelete="CASCADE"), nullable=False
    )
    rule_definition_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("rule_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    rule_config_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("rule_configs.id", ondelete="RESTRICT"), nullable=True
    )
    insight_fingerprint: Mapped[str] = mapped_column(String(255), nullable=False)
    insight_type: Mapped[C.InsightType] = mapped_column(insight_type_enum, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    dimension: Mapped[C.Dimension] = mapped_column(dimension_enum, nullable=False)
    dimension_value: Mapped[str] = mapped_column(String(200), nullable=False)
    observed_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    observed_unit: Mapped[C.ObservedUnit] = mapped_column(observed_unit_enum, nullable=False)
    observed_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    threshold_value: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    threshold_operator: Mapped[C.Operator] = mapped_column(operator_enum, nullable=False)
    threshold_source_scope: Mapped[str] = mapped_column(String(100), nullable=False)
    breach_magnitude: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, default=0, server_default="0"
    )
    affected_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    priority_score: Mapped[Decimal] = mapped_column(
        Numeric(6, 2), nullable=False, default=0, server_default="0"
    )
    severity: Mapped[C.Severity] = mapped_column(severity_enum, nullable=False)
    explanation_text: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_action: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[C.InsightStatus] = mapped_column(
        insight_status_enum, nullable=False, default=C.InsightStatus.OPEN
    )
    snoozed_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    analysis_run: Mapped["AnalysisRun"] = relationship("AnalysisRun", back_populates="insights")
    investor: Mapped["Investor"] = relationship("Investor", back_populates="insights")
    rule_definition: Mapped["RuleDefinition"] = relationship(
        "RuleDefinition", back_populates="insights"
    )
    rule_config: Mapped[Optional["RuleConfig"]] = relationship(
        "RuleConfig", back_populates="insights"
    )
    insight_holdings: Mapped[list["InsightHolding"]] = relationship(
        "InsightHolding", back_populates="insight", cascade="all, delete-orphan"
    )
    actions: Mapped[list["InsightAction"]] = relationship(
        "InsightAction", back_populates="insight", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<Insight {self.insight_fingerprint} {self.severity}>"


class InsightHolding(BaseModel):
    """Which holdings drive an insight, and by how much."""

    __tablename__ = "insight_holdings"
    __table_args__ = (
        Index("ix_insight_holdings_insight_id", "insight_id"),
        Index("ix_insight_holdings_holding_id", "holding_id"),
    )

    insight_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("insights.id", ondelete="CASCADE"), nullable=False
    )
    holding_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("holdings.id", ondelete="CASCADE"), nullable=False
    )
    contribution_amount: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=0, server_default="0"
    )
    contribution_weight_pct: Mapped[Decimal] = mapped_column(
        Numeric(9, 4), nullable=False, default=0, server_default="0"
    )

    insight: Mapped["Insight"] = relationship("Insight", back_populates="insight_holdings")
    holding: Mapped["Holding"] = relationship("Holding", back_populates="insight_holdings")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<InsightHolding insight={self.insight_id} holding={self.holding_id}>"


class InsightAction(BaseModel):
    """Advisor workflow trail - append only, survives re-runs."""

    __tablename__ = "insight_actions"
    __table_args__ = (
        Index("ix_insight_actions_insight_id_created_at", "insight_id", "created_at"),
        Index("ix_insight_actions_advisor_id", "advisor_id"),
    )

    insight_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("insights.id", ondelete="CASCADE"), nullable=False
    )
    advisor_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    action_type: Mapped[C.ActionType] = mapped_column(action_type_enum, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    snooze_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    insight: Mapped["Insight"] = relationship("Insight", back_populates="actions")
    advisor: Mapped["User"] = relationship("User", back_populates="insight_actions")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<InsightAction {self.action_type}>"
