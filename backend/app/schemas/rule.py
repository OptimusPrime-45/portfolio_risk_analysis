"""Rule catalogue read models.

The admin *write* surface lives with the admin routes (owned elsewhere); these
are the read shapes the advisor side needs to render an insight's provenance.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.constants import Dimension, InsightType, ScopeType
from app.schemas.common import ORMModel


class RuleDefinitionOut(ORMModel):
    id: UUID
    code: str
    name: str
    description: str | None = None
    insight_type: InsightType
    dimension: Dimension
    default_params_json: dict[str, Any] = Field(default_factory=dict)
    param_schema_json: dict[str, Any] = Field(default_factory=dict)
    explanation_template: str
    action_template: str
    default_priority_weight: int
    is_system: bool = True
    is_active: bool = True


class RuleConfigOut(ORMModel):
    id: UUID
    rule_definition_id: UUID
    scope_type: ScopeType
    scope_ref_id: UUID | None = None
    scope_ref_key: str | None = None
    params_json: dict[str, Any] = Field(default_factory=dict)
    priority_weight: int | None = None
    min_opportunity_amount: Decimal | None = None
    is_enabled: bool = True
    version: int = 1
    effective_from: datetime | None = None
    superseded_by_id: UUID | None = None


class ResolvedConfigOut(ORMModel):
    """The effective config for one rule on one run, as the engine resolved it."""

    rule_code: str
    params: dict[str, Any] = Field(default_factory=dict)
    param_sources: dict[str, str] = Field(default_factory=dict)
    priority_weight: int = 5
    min_opportunity_amount: Decimal = Decimal("0")
    is_enabled: bool = True
    source_scope: str = "global"
    config_version: int = 1
    rule_config_id: UUID | str | None = None
