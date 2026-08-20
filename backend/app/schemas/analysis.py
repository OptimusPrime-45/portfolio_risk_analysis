"""Analysis run status, health breakdown and the before/after comparison."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import Field

from app.core.constants import RunStatus, Severity, TriggerType
from app.schemas.common import APIModel, ORMModel
from app.schemas.portfolio import DataQualityOut


class AnalyseRequest(APIModel):
    """Optional body for ``POST /portfolios/{id}/analyse``."""

    snapshot_id: UUID | None = None
    trigger_type: TriggerType = TriggerType.MANUAL


class AnalysisRunAccepted(APIModel):
    """202 payload: the run id the UI polls."""

    run_id: UUID
    status: RunStatus
    portfolio_id: UUID
    snapshot_id: UUID
    config_fingerprint: str | None = None
    message: str = "Analysis run accepted"


class HealthComponent(APIModel):
    rule_code: str
    severity: str | None = None
    deduction: Decimal
    label: str | None = None


class HealthBreakdownOut(APIModel):
    score: Decimal
    total_deduction: Decimal
    formula_version: str = "v1"
    components: list[HealthComponent] = Field(default_factory=list)


class SuppressedFindingOut(APIModel):
    """README 17: 'why didn't this fire?' survives the run."""

    rule_code: str
    dimension: str
    dimension_value: str
    observed_value: Decimal
    threshold_value: Decimal
    affected_amount: Decimal
    suppression_reason: str | None = None


class AnalysisRunOut(ORMModel):
    id: UUID
    portfolio_id: UUID
    snapshot_id: UUID
    batch_run_id: UUID | None = None
    triggered_by: UUID
    trigger_type: TriggerType
    config_fingerprint: str
    status: RunStatus
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    insights_count: int = 0
    total_amount_at_risk: Decimal = Decimal("0")
    total_opportunity_amount: Decimal = Decimal("0")
    health_score: Decimal | None = None
    error_message: str | None = None
    created_at: datetime | None = None


class AnalysisRunDetail(AnalysisRunOut):
    investor_id: UUID | None = None
    investor_name: str | None = None
    severity_mix: dict[str, int] = Field(default_factory=dict)
    health: HealthBreakdownOut | None = None
    data_quality: DataQualityOut | None = None
    suppressed: list[SuppressedFindingOut] = Field(default_factory=list)
    rule_errors: dict[str, str] = Field(default_factory=dict)
    resolved_config: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Demo scenario 5 — before/after
# ---------------------------------------------------------------------------
class InsightDeltaOut(APIModel):
    insight_fingerprint: str
    rule_code: str
    dimension: str
    dimension_value: str
    change: str  # added | removed | severity_changed | unchanged
    severity_before: Severity | None = None
    severity_after: Severity | None = None
    observed_before: Decimal | None = None
    observed_after: Decimal | None = None
    threshold_before: Decimal | None = None
    threshold_after: Decimal | None = None
    affected_before: Decimal | None = None
    affected_after: Decimal | None = None
    priority_before: Decimal | None = None
    priority_after: Decimal | None = None
    title: str | None = None


class RunCompareSide(APIModel):
    run_id: UUID
    snapshot_id: UUID
    config_fingerprint: str
    created_at: datetime | None = None
    completed_at: datetime | None = None
    status: str
    insights_count: int = 0
    health_score: Decimal | None = None
    total_amount_at_risk: Decimal = Decimal("0")
    total_opportunity_amount: Decimal = Decimal("0")
    severity_mix: dict[str, int] = Field(default_factory=dict)


class RunCompareOut(APIModel):
    run_a: RunCompareSide
    run_b: RunCompareSide
    same_snapshot: bool
    config_changed: bool
    insight_count_delta: int
    health_score_delta: Decimal | None = None
    amount_at_risk_delta: Decimal = Decimal("0")
    opportunity_amount_delta: Decimal = Decimal("0")
    severity_mix_delta: dict[str, int] = Field(default_factory=dict)
    added: list[InsightDeltaOut] = Field(default_factory=list)
    removed: list[InsightDeltaOut] = Field(default_factory=list)
    severity_changed: list[InsightDeltaOut] = Field(default_factory=list)
    unchanged: list[InsightDeltaOut] = Field(default_factory=list)
    summary: str = ""
