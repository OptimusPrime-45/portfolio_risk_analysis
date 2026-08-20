import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Rule Definition Schemas
# ---------------------------------------------------------------------------

class RuleDefinitionBase(BaseModel):
    code: str = Field(..., min_length=1, max_length=100)
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    insight_type: str = Field(..., min_length=1, max_length=30)
    dimension: str = Field(..., min_length=1, max_length=50)
    default_params_json: Dict[str, Any] = Field(default_factory=dict)
    param_schema_json: Dict[str, Any] = Field(default_factory=dict)
    explanation_template: str
    action_template: str
    default_priority_weight: int = Field(default=1, ge=1)
    is_system: bool = False
    is_active: bool = True


class RuleCreate(RuleDefinitionBase):
    pass


class RuleDefinitionResponse(RuleDefinitionBase):
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RuleDefinitionListResponse(BaseModel):
    items: List[RuleDefinitionResponse] = Field(default_factory=list)
    total: int = 0


# ---------------------------------------------------------------------------
# Rule Config Schemas
# ---------------------------------------------------------------------------

class RuleConfigBase(BaseModel):
    scope_type: str = Field(..., description="global | segment | risk_category | advisor | investor")
    scope_ref_id: Optional[uuid.UUID] = None
    scope_ref_key: Optional[str] = None
    params_json: Dict[str, Any] = Field(default_factory=dict)
    priority_weight: Optional[int] = None
    min_opportunity_amount: Optional[Decimal] = None
    is_enabled: bool = True


class RuleConfigCreate(RuleConfigBase):
    pass


class RuleConfigResponse(RuleConfigBase):
    id: uuid.UUID
    rule_definition_id: uuid.UUID
    version: int
    effective_from: datetime
    superseded_by_id: Optional[uuid.UUID] = None
    created_by: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RuleConfigListResponse(BaseModel):
    rule_code: str
    items: List[RuleConfigResponse] = Field(default_factory=list)
    total: int = 0


# ---------------------------------------------------------------------------
# Rule Preview Impact Schemas
# ---------------------------------------------------------------------------

class RulePreviewImpactRequest(BaseModel):
    params_json: Dict[str, Any] = Field(default_factory=dict)
    scope_type: Optional[str] = "global"
    scope_ref_id: Optional[uuid.UUID] = None
    scope_ref_key: Optional[str] = None


class RulePreviewImpactResponse(BaseModel):
    rule_code: str
    current_configuration: Dict[str, Any]
    proposed_configuration: Dict[str, Any]
    affected_portfolios: int
    insights_would_change: int
    new_insights: int
    resolved_insights: int
