"""Admin-owned configuration domain.

``model_portfolios`` / ``model_allocations`` (target asset mixes),
``rule_definitions`` (what a rule *is*), ``rule_configs`` (scoped, versioned
values a rule is *set to*), ``severity_bands`` and ``scoring_settings``.
"""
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
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core import constants as C
from app.db.base import BaseModel
from app.models.user import (
    asset_class_enum,
    dimension_enum,
    insight_type_enum,
    risk_category_enum,
    scope_type_enum,
    severity_enum,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from app.models.insight import Insight
    from app.models.investor import Investor
    from app.models.user import User


class ModelPortfolio(BaseModel):
    """A named target asset mix, e.g. "Moderate Balanced v2"."""

    __tablename__ = "model_portfolios"
    __table_args__ = (
        Index("ix_model_portfolios_risk_category_is_active", "risk_category", "is_active"),
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)
    risk_category: Mapped[C.RiskCategory] = mapped_column(risk_category_enum, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    creator: Mapped["User"] = relationship("User", back_populates="model_portfolios")
    allocations: Mapped[list["ModelAllocation"]] = relationship(
        "ModelAllocation", back_populates="model_portfolio", cascade="all, delete-orphan"
    )
    investors: Mapped[list["Investor"]] = relationship(
        "Investor", back_populates="model_portfolio"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<ModelPortfolio {self.name} v{self.version}>"


class ModelAllocation(BaseModel):
    """Per-asset-class band inside a model portfolio (sum of target = 100)."""

    __tablename__ = "model_allocations"
    __table_args__ = (
        CheckConstraint(
            "min_pct <= target_pct AND target_pct <= max_pct", name="allocation_band_ordered"
        ),
        Index(
            "uq_model_allocations_model_asset_class",
            "model_portfolio_id",
            "asset_class",
            unique=True,
        ),
    )

    model_portfolio_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("model_portfolios.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_class: Mapped[C.AssetClass] = mapped_column(asset_class_enum, nullable=False)
    min_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    target_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)

    model_portfolio: Mapped["ModelPortfolio"] = relationship(
        "ModelPortfolio", back_populates="allocations"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<ModelAllocation {self.asset_class} {self.target_pct}%>"


class RuleDefinition(BaseModel):
    """Catalogue entry: what a rule is, how it explains itself."""

    __tablename__ = "rule_definitions"
    __table_args__ = (
        CheckConstraint(
            "default_priority_weight BETWEEN 1 AND 10", name="priority_weight_range"
        ),
    )

    code: Mapped[str] = mapped_column(String(100), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    insight_type: Mapped[C.InsightType] = mapped_column(insight_type_enum, nullable=False)
    dimension: Mapped[C.Dimension] = mapped_column(dimension_enum, nullable=False)
    default_params_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    param_schema_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    explanation_template: Mapped[str] = mapped_column(Text, nullable=False)
    action_template: Mapped[str] = mapped_column(Text, nullable=False)
    default_priority_weight: Mapped[int] = mapped_column(
        Integer, nullable=False, default=5, server_default="5"
    )
    is_system: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    rule_configs: Mapped[list["RuleConfig"]] = relationship(
        "RuleConfig", back_populates="rule_definition"
    )
    insights: Mapped[list["Insight"]] = relationship(
        "Insight", back_populates="rule_definition"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<RuleDefinition {self.code}>"


class RuleConfig(BaseModel):
    """Scoped, versioned threshold set. Superseded rows are kept forever, so
    the FK back to ``rule_definitions`` / ``users`` never cascades."""

    __tablename__ = "rule_configs"
    __table_args__ = (
        Index(
            "ix_rule_configs_rule_definition_id_scope_type_scope_ref_key",
            "rule_definition_id",
            "scope_type",
            "scope_ref_key",
        ),
        # One enabled config per (rule, scope, scope key). Two partial indexes
        # because Postgres treats NULL scope_ref_key values as distinct.
        Index(
            "uq_rule_configs_active_scoped",
            "rule_definition_id",
            "scope_type",
            "scope_ref_key",
            unique=True,
            postgresql_where=text("is_enabled AND scope_ref_key IS NOT NULL"),
        ),
        Index(
            "uq_rule_configs_active_global",
            "rule_definition_id",
            "scope_type",
            unique=True,
            postgresql_where=text("is_enabled AND scope_ref_key IS NULL"),
        ),
    )

    rule_definition_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("rule_definitions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    scope_type: Mapped[C.ScopeType] = mapped_column(
        scope_type_enum, nullable=False, default=C.ScopeType.GLOBAL
    )
    scope_ref_id: Mapped[Optional[uuid.UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    scope_ref_key: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    params_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    priority_weight: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    min_opportunity_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 2), nullable=True
    )
    is_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    superseded_by_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("rule_configs.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    rule_definition: Mapped["RuleDefinition"] = relationship(
        "RuleDefinition", back_populates="rule_configs"
    )
    creator: Mapped["User"] = relationship(
        "User", back_populates="rule_configs", foreign_keys=[created_by]
    )
    superseded_by: Mapped[Optional["RuleConfig"]] = relationship(
        "RuleConfig",
        remote_side="RuleConfig.id",
        back_populates="supersedes",
        foreign_keys=lambda: [RuleConfig.superseded_by_id],
    )
    supersedes: Mapped[list["RuleConfig"]] = relationship(
        "RuleConfig",
        back_populates="superseded_by",
        foreign_keys=lambda: [RuleConfig.superseded_by_id],
    )
    insights: Mapped[list["Insight"]] = relationship("Insight", back_populates="rule_config")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<RuleConfig rule={self.rule_definition_id} scope={self.scope_type}>"


class SeverityBand(BaseModel):
    """Priority-score band to severity label mapping (README section 8)."""

    __tablename__ = "severity_bands"

    name: Mapped[C.Severity] = mapped_column(severity_enum, nullable=False, unique=True)
    min_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    max_score: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    health_deduction: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    colour_token: Mapped[str] = mapped_column(String(50), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<SeverityBand {self.name} {self.min_score}-{self.max_score}>"


class ScoringSettings(BaseModel):
    """Weights behind the priority score and the health formula version."""

    __tablename__ = "scoring_settings"
    __table_args__ = (
        Index("ix_scoring_settings_scope_type_is_active", "scope_type", "is_active"),
    )

    scope_type: Mapped[C.ScopeType] = mapped_column(
        scope_type_enum, nullable=False, default=C.ScopeType.GLOBAL
    )
    scope_ref_id: Mapped[Optional[uuid.UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    weight_breach: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("0.40"), server_default="0.40"
    )
    weight_amount: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("0.40"), server_default="0.40"
    )
    weight_rule: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, default=Decimal("0.20"), server_default="0.20"
    )
    amount_normalisation_cap: Mapped[Decimal] = mapped_column(
        Numeric(18, 2), nullable=False, default=Decimal("1000000"), server_default="1000000"
    )
    health_formula_version: Mapped[str] = mapped_column(
        String(20), nullable=False, default="v1", server_default="v1"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<ScoringSettings {self.scope_type} active={self.is_active}>"
