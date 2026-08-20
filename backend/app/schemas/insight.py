"""Insight cards, the explainability payload and the advisor action loop."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.constants import (
    DISCLAIMER,
    ActionType,
    Dimension,
    InsightStatus,
    InsightType,
    ObservedUnit,
    Operator,
    Severity,
)
from app.schemas.common import APIModel, ORMModel


class ContributingHoldingOut(APIModel):
    holding_id: UUID | str | None = None
    instrument_id: UUID | str | None = None
    name: str
    value: Decimal
    weight_pct: Decimal
    contribution_amount: Decimal | None = None
    contribution_weight_pct: Decimal | None = None


class InsightOut(ORMModel):
    """The card. Everything the action queue needs without a second call."""

    id: UUID
    analysis_run_id: UUID
    investor_id: UUID
    rule_definition_id: UUID
    rule_config_id: UUID | None = None
    rule_code: str | None = None
    insight_fingerprint: str
    insight_type: InsightType
    title: str
    dimension: Dimension
    dimension_value: str
    observed_value: Decimal
    observed_unit: ObservedUnit
    observed_amount: Decimal
    threshold_value: Decimal
    threshold_operator: Operator
    threshold_source_scope: str
    breach_magnitude: Decimal
    affected_amount: Decimal
    priority_score: Decimal
    severity: Severity
    severity_rank: int = 0
    explanation_text: str
    suggested_action: str
    status: InsightStatus
    snoozed_until: datetime | None = None
    created_at: datetime | None = None
    investor_name: str | None = None
    client_code: str | None = None
    disclaimer: str = DISCLAIMER


class InsightActionOut(ORMModel):
    id: UUID
    insight_id: UUID
    advisor_id: UUID
    action_type: ActionType
    note: str | None = None
    snooze_until: datetime | None = None
    created_at: datetime | None = None
    advisor_name: str | None = None


class InsightDetailOut(InsightOut):
    """README 7.4: the full explainability payload, ready to render."""

    evidence_json: dict[str, Any] = Field(default_factory=dict)
    contributing_holdings: list[ContributingHoldingOut] = Field(default_factory=list)
    actions: list[InsightActionOut] = Field(default_factory=list)
    rule_name: str | None = None
    rule_description: str | None = None
    config_fingerprint: str | None = None
    config_version: int | None = None
    why: str | None = None
    computed_at: datetime | None = None


class InsightActionRequest(APIModel):
    action_type: ActionType
    note: str | None = Field(default=None, max_length=2000)
    #: Required for ``snooze``; ignored otherwise.
    snooze_until: datetime | None = None


class InsightActionResponse(APIModel):
    insight: InsightOut
    action: InsightActionOut


# ---------------------------------------------------------------------------
# Action queue (README 6.1 STEP 9)
# ---------------------------------------------------------------------------
class ActionQueueGroup(APIModel):
    """One investor's slice of the queue: the 'Call Ramesh first' line."""

    investor_id: UUID
    investor_name: str
    client_code: str
    risk_category: str | None = None
    segment: str | None = None
    open_insights_count: int = 0
    critical_count: int = 0
    high_count: int = 0
    medium_count: int = 0
    low_count: int = 0
    total_affected_amount: Decimal = Decimal("0")
    top_severity: Severity | None = None
    top_priority_score: Decimal = Decimal("0")
    headline: str = ""
    insight_ids: list[UUID] = Field(default_factory=list)


class ActionQueueOut(APIModel):
    generated_at: datetime
    total_open_insights: int = 0
    total_investors: int = 0
    total_affected_amount: Decimal = Decimal("0")
    severity_mix: dict[str, int] = Field(default_factory=dict)
    groups: list[ActionQueueGroup] = Field(default_factory=list)
    items: list[InsightOut] = Field(default_factory=list)
    disclaimer: str = DISCLAIMER
