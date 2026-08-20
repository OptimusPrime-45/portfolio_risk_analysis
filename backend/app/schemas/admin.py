import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field

from app.schemas.rule import (
    RuleCreate,
    RuleDefinitionBase,
    RuleDefinitionListResponse,
    RuleDefinitionResponse,
    RuleConfigBase,
    RuleConfigCreate,
    RuleConfigListResponse,
    RuleConfigResponse,
    RulePreviewImpactRequest,
    RulePreviewImpactResponse,
)


# ---------------------------------------------------------------------------
# Model Portfolio Schemas
# ---------------------------------------------------------------------------

class ModelAllocationBase(BaseModel):
    asset_class: str = Field(..., min_length=1, max_length=30)
    min_pct: Decimal = Field(..., ge=0, le=100)
    target_pct: Decimal = Field(..., ge=0, le=100)
    max_pct: Decimal = Field(..., ge=0, le=100)


class ModelAllocationResponse(ModelAllocationBase):
    id: uuid.UUID
    model_portfolio_id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)


class ModelPortfolioResponse(BaseModel):
    id: uuid.UUID
    name: str
    risk_category: str
    description: Optional[str] = None
    version: int
    is_active: bool
    allocations: List[ModelAllocationResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ModelPortfolioUpdateRequest(BaseModel):
    model_portfolio_id: uuid.UUID
    name: Optional[str] = None
    description: Optional[str] = None
    allocations: List[ModelAllocationBase]


# ---------------------------------------------------------------------------
# Scoring Setting & Severity Band Schemas
# ---------------------------------------------------------------------------

class SeverityBandBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=30)
    min_score: Decimal = Field(..., ge=0, le=100)
    max_score: Decimal = Field(..., ge=0, le=101)
    health_deduction: Decimal = Field(..., ge=0, le=100)
    colour_token: str = Field(..., min_length=1, max_length=50)
    sort_order: int = Field(..., ge=1)


class SeverityBandResponse(SeverityBandBase):
    id: uuid.UUID

    model_config = ConfigDict(from_attributes=True)


class ScoringSettingBase(BaseModel):
    weight_breach: Decimal = Field(..., ge=0, le=1)
    weight_amount: Decimal = Field(..., ge=0, le=1)
    weight_rule: Decimal = Field(..., ge=0, le=1)
    amount_normalisation_cap: Decimal = Field(..., gt=0)
    health_formula_version: str = Field(default="v1", max_length=50)


class ScoringSettingResponse(ScoringSettingBase):
    id: uuid.UUID
    scope_type: str
    scope_ref_id: Optional[uuid.UUID] = None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class ScoringConfigResponse(BaseModel):
    settings: ScoringSettingResponse
    severity_bands: List[SeverityBandResponse] = Field(default_factory=list)


class ScoringConfigUpdateRequest(BaseModel):
    settings: ScoringSettingBase
    severity_bands: Optional[List[SeverityBandBase]] = None


# ---------------------------------------------------------------------------
# Admin User & Advisor Assignment Schemas
# ---------------------------------------------------------------------------

class AdminInvestorBrief(BaseModel):
    id: uuid.UUID
    client_code: str
    full_name: str
    risk_category: str
    segment: str
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class AdminAdvisorProfileResponse(BaseModel):
    employee_code: str
    branch: str
    segment_focus: str
    can_override_thresholds: bool

    model_config = ConfigDict(from_attributes=True)


class AdminAdvisorUserResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    role: str
    phone: Optional[str] = None
    is_active: bool
    advisor_profile: Optional[AdminAdvisorProfileResponse] = None
    investors: List[AdminInvestorBrief] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class AdminUserCreateRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=6)
    full_name: str = Field(..., min_length=2, max_length=255)
    role: str = Field(default="advisor", description="advisor | admin")
    phone: Optional[str] = None
    employee_code: Optional[str] = "ADV001"
    branch: Optional[str] = "Mumbai"
    segment_focus: Optional[str] = "retail"
    can_override_thresholds: bool = False
    reassign_investor_ids: Optional[List[uuid.UUID]] = None


# ---------------------------------------------------------------------------
# Audit Log Schemas
# ---------------------------------------------------------------------------

class AuditLogResponse(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    action: str
    entity_type: str
    entity_id: uuid.UUID
    before_json: Optional[Dict[str, Any]] = None
    after_json: Optional[Dict[str, Any]] = None
    ip_address: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogListResponse(BaseModel):
    items: List[AuditLogResponse] = Field(default_factory=list)
    total: int = 0


__all__ = [
    "RuleCreate",
    "RuleDefinitionBase",
    "RuleDefinitionResponse",
    "RuleDefinitionListResponse",
    "RuleConfigBase",
    "RuleConfigCreate",
    "RuleConfigResponse",
    "RuleConfigListResponse",
    "RulePreviewImpactRequest",
    "RulePreviewImpactResponse",
    "ModelAllocationBase",
    "ModelAllocationResponse",
    "ModelPortfolioResponse",
    "ModelPortfolioUpdateRequest",
    "SeverityBandBase",
    "SeverityBandResponse",
    "ScoringSettingBase",
    "ScoringSettingResponse",
    "ScoringConfigResponse",
    "ScoringConfigUpdateRequest",
    "AdminInvestorBrief",
    "AdminAdvisorProfileResponse",
    "AdminAdvisorUserResponse",
    "AdminUserCreateRequest",
    "AuditLogResponse",
    "AuditLogListResponse",
]
