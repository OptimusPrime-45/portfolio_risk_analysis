import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class InsightHoldingResponse(BaseModel):
    id: uuid.UUID
    holding_id: uuid.UUID
    instrument_name: Optional[str] = None
    contribution_amount: Decimal
    contribution_weight_pct: Decimal

    model_config = {"from_attributes": True}


class InsightActionResponse(BaseModel):
    id: uuid.UUID
    insight_id: uuid.UUID
    advisor_id: uuid.UUID
    action_type: str
    note: Optional[str] = None
    snooze_until: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InsightResponse(BaseModel):
    id: uuid.UUID
    analysis_run_id: uuid.UUID
    investor_id: uuid.UUID
    rule_definition_id: uuid.UUID
    rule_config_id: uuid.UUID
    insight_fingerprint: str
    insight_type: str
    title: str
    dimension: str
    dimension_value: str
    observed_value: Decimal
    observed_unit: str
    observed_amount: Decimal
    threshold_value: Decimal
    threshold_operator: str
    threshold_source_scope: str
    breach_magnitude: Decimal
    affected_amount: Decimal
    priority_score: Decimal
    severity: str
    explanation_text: str
    suggested_action: str
    status: str
    snoozed_until: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InsightDetailResponse(InsightResponse):
    evidence_json: Dict[str, Any] = Field(default_factory=dict)
    contributing_holdings: List[InsightHoldingResponse] = Field(default_factory=list)
    actions_history: List[InsightActionResponse] = Field(default_factory=list)


class InsightActionCreate(BaseModel):
    action_type: str  # acknowledge, snooze, dismiss, mark_discussed, reopen
    note: Optional[str] = None
    snooze_until: Optional[datetime] = None


class ActionQueueItemResponse(BaseModel):
    insight_id: uuid.UUID
    investor_id: uuid.UUID
    client_code: str
    client_name: str
    risk_category: str
    title: str
    dimension: str
    dimension_value: str
    severity: str
    priority_score: Decimal
    affected_amount: Decimal
    explanation_text: str
    suggested_action: str
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}
