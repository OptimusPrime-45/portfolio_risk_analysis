"""Request/response schemas for the admin console (README section 11, admin rows).

Everything here is admin-owned governance: rule catalogue, scoped threshold
versions, model portfolios, scoring settings, user management and the audit
trail. Advisor-facing schemas live elsewhere.

Money and percentages are ``Decimal`` on the way in and out - the acceptance bar
is "correct to the rupee" and binary floats cannot meet it (architecture 4.8).
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.core.constants import (
    AssetClass,
    Dimension,
    InsightType,
    RiskCategory,
    Role,
    ScopeType,
    Segment,
    Severity,
)


class AdminSchema(BaseModel):
    """Base: ORM-friendly, ignores unknown keys on the way in."""

    model_config = ConfigDict(from_attributes=True, use_enum_values=True)


# ---------------------------------------------------------------------------
# Rule catalogue
# ---------------------------------------------------------------------------
class ScopeRef(AdminSchema):
    """The (scope_type, key/id) pair a config row is pinned to."""

    scope_type: ScopeType = ScopeType.GLOBAL
    scope_ref_key: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Enum-ish key for keyed scopes: 'moderate', 'HNI'.",
    )
    scope_ref_id: Optional[UUID] = Field(
        default=None, description="Row id for advisor / investor scopes."
    )

    @property
    def label(self) -> str:
        if self.scope_type == ScopeType.GLOBAL:
            return ScopeType.GLOBAL.value
        ref = self.scope_ref_key or (str(self.scope_ref_id) if self.scope_ref_id else None)
        return f"{self.scope_type}:{ref}" if ref else str(self.scope_type)


class ActiveScopeSummary(AdminSchema):
    """One live config row, flattened for the rule-catalogue list."""

    rule_config_id: UUID
    scope_type: ScopeType
    scope_ref_key: Optional[str] = None
    scope_ref_id: Optional[UUID] = None
    scope_label: str
    params_json: dict[str, Any] = Field(default_factory=dict)
    priority_weight: Optional[int] = None
    min_opportunity_amount: Optional[Decimal] = None
    is_enabled: bool = True
    version: int = 1
    effective_from: Optional[datetime] = None


class RuleSummary(AdminSchema):
    """Rule catalogue row: the definition + its live scopes + how often it fired."""

    id: UUID
    code: str
    name: str
    description: Optional[str] = None
    insight_type: InsightType
    dimension: Dimension
    default_params_json: dict[str, Any] = Field(default_factory=dict)
    default_priority_weight: int = 5
    is_system: bool = True
    is_active: bool = True
    active_scopes: list[ActiveScopeSummary] = Field(default_factory=list)
    config_count: int = 0
    fired_count: int = Field(default=0, description="Insights ever produced by this rule.")
    open_count: int = Field(default=0, description="Insights currently open.")


class RuleDetail(RuleSummary):
    """Rule catalogue row plus the schema that drives the admin threshold form."""

    param_schema_json: dict[str, Any] = Field(default_factory=dict)
    explanation_template: str = ""
    action_template: str = ""


class RuleCreate(AdminSchema):
    """Admin-defined (non-system) rule. ``code`` must match a registered engine rule
    or the rule will be catalogued but never evaluated - the response says so."""

    code: str = Field(min_length=3, max_length=100, pattern=r"^[A-Z][A-Z0-9_]*$")
    name: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    insight_type: InsightType = InsightType.RISK
    dimension: Dimension = Dimension.PORTFOLIO
    default_params_json: dict[str, Any] = Field(default_factory=dict)
    param_schema_json: dict[str, Any] = Field(default_factory=dict)
    explanation_template: str = Field(min_length=1)
    action_template: str = Field(min_length=1)
    default_priority_weight: int = Field(default=5, ge=1, le=10)
    seed_global_config: bool = Field(
        default=True,
        description="Also write the matching global rule_config from default_params_json.",
    )


class RuleUpdate(AdminSchema):
    """PATCH: enable/disable and edit copy. System rules keep their code and
    can never be deleted, only disabled (README section 17)."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    explanation_template: Optional[str] = Field(default=None, min_length=1)
    action_template: Optional[str] = Field(default=None, min_length=1)
    default_priority_weight: Optional[int] = Field(default=None, ge=1, le=10)
    default_params_json: Optional[dict[str, Any]] = None
    param_schema_json: Optional[dict[str, Any]] = None
    is_active: Optional[bool] = None


class RuleConfigVersion(AdminSchema):
    """One row from the version chain, current or superseded."""

    id: UUID
    rule_definition_id: UUID
    rule_code: str
    scope_type: ScopeType
    scope_ref_key: Optional[str] = None
    scope_ref_id: Optional[UUID] = None
    scope_label: str
    params_json: dict[str, Any] = Field(default_factory=dict)
    priority_weight: Optional[int] = None
    min_opportunity_amount: Optional[Decimal] = None
    is_enabled: bool = True
    version: int = 1
    effective_from: Optional[datetime] = None
    superseded_by_id: Optional[UUID] = None
    is_current: bool = True
    created_by: Optional[UUID] = None
    created_by_email: Optional[str] = None
    created_at: Optional[datetime] = None


class RuleConfigsResponse(AdminSchema):
    """GET /admin/rules/{code}/configs - live rows plus the full history chain."""

    rule_code: str
    rule_definition_id: UUID
    default_params_json: dict[str, Any] = Field(default_factory=dict)
    param_schema_json: dict[str, Any] = Field(default_factory=dict)
    current: list[RuleConfigVersion] = Field(default_factory=list)
    history: list[RuleConfigVersion] = Field(default_factory=list)


class RuleConfigUpsert(AdminSchema):
    """PUT /admin/rules/{code}/configs.

    ``params`` is a **partial override**: only the keys the admin actually set
    are persisted, so an investor-scope override of ``max_sector_pct`` still
    inherits every other key from the risk-category and global rows.
    """

    scope_type: ScopeType = ScopeType.GLOBAL
    scope_ref_key: Optional[str] = Field(default=None, max_length=100)
    scope_ref_id: Optional[UUID] = None
    params: dict[str, Any] = Field(default_factory=dict)
    priority_weight: Optional[int] = Field(default=None, ge=1, le=10)
    min_opportunity_amount: Optional[Decimal] = Field(default=None, ge=0)
    is_enabled: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# Impact preview (Demo Scenario 5)
# ---------------------------------------------------------------------------
class PreviewImpactRequest(RuleConfigUpsert):
    """Same body as an upsert - the whole point is "what would saving this do?"."""

    max_investors: int = Field(
        default=200, ge=1, le=2000, description="Safety cap on firm-wide previews."
    )


class InsightDelta(AdminSchema):
    """One insight that would appear or disappear."""

    insight_fingerprint: str
    insight_id: Optional[UUID] = Field(
        default=None, description="Set when this maps to a persisted open insight."
    )
    rule_code: str
    dimension: str
    dimension_value: str
    severity: Severity
    observed_value: Decimal
    threshold_value: Decimal
    affected_amount: Decimal
    title: str = ""


class SeverityChange(AdminSchema):
    """An insight that survives the change but moves band."""

    insight_fingerprint: str
    insight_id: Optional[UUID] = None
    rule_code: str
    dimension_value: str
    severity_before: Severity
    severity_after: Severity
    threshold_before: Decimal
    threshold_after: Decimal
    affected_amount_before: Decimal
    affected_amount_after: Decimal
    priority_score_before: Decimal
    priority_score_after: Decimal


class InvestorImpact(AdminSchema):
    """Per-investor rollup of the same diff."""

    investor_id: UUID
    client_code: str
    full_name: str
    risk_category: RiskCategory
    segment: Segment
    advisor_id: UUID
    insights_before: int = 0
    insights_after: int = 0
    insights_resolved: list[InsightDelta] = Field(default_factory=list)
    insights_added: list[InsightDelta] = Field(default_factory=list)
    severity_changes: list[SeverityChange] = Field(default_factory=list)
    health_score_before: Optional[Decimal] = None
    health_score_after: Optional[Decimal] = None
    health_score_delta: Optional[Decimal] = None
    amount_at_risk_before: Decimal = Decimal("0")
    amount_at_risk_after: Decimal = Decimal("0")
    threshold_before: Optional[Decimal] = None
    threshold_after: Optional[Decimal] = None


class PreviewImpactResponse(AdminSchema):
    """"N insights would change" - computed, never persisted."""

    rule_code: str
    scope_label: str
    persisted: bool = False
    investors_in_scope: int = 0
    investors_evaluated: int = 0
    investors_skipped: int = 0
    insights_resolved: int = 0
    insights_added: int = 0
    severity_changes_count: int = 0
    net_insight_change: int = 0
    total_amount_at_risk_before: Decimal = Decimal("0")
    total_amount_at_risk_after: Decimal = Decimal("0")
    total_amount_at_risk_delta: Decimal = Decimal("0")
    average_health_score_delta: Decimal = Decimal("0")
    config_fingerprint_before: str = ""
    config_fingerprint_after: str = ""
    params_before: dict[str, Any] = Field(default_factory=dict)
    params_after: dict[str, Any] = Field(default_factory=dict)
    summary: str = ""
    per_investor: list[InvestorImpact] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Model portfolios
# ---------------------------------------------------------------------------
class AllocationBand(AdminSchema):
    asset_class: AssetClass
    min_pct: Decimal = Field(ge=0, le=100)
    target_pct: Decimal = Field(ge=0, le=100)
    max_pct: Decimal = Field(ge=0, le=100)


class ModelPortfolioCreate(AdminSchema):
    name: str = Field(min_length=1, max_length=150)
    risk_category: RiskCategory
    description: Optional[str] = None
    version: int = Field(default=1, ge=1)
    is_active: bool = True
    allocations: list[AllocationBand] = Field(min_length=1)

    @field_validator("allocations")
    @classmethod
    def _unique_asset_classes(cls, value: list[AllocationBand]) -> list[AllocationBand]:
        seen = [b.asset_class for b in value]
        if len(set(seen)) != len(seen):
            raise ValueError("each asset_class may appear at most once per model portfolio")
        return value


class ModelPortfolioUpdate(AdminSchema):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    description: Optional[str] = None
    risk_category: Optional[RiskCategory] = None
    is_active: Optional[bool] = None
    allocations: Optional[list[AllocationBand]] = None


class ModelPortfolioOut(AdminSchema):
    id: UUID
    name: str
    risk_category: RiskCategory
    description: Optional[str] = None
    version: int
    is_active: bool
    created_by: Optional[UUID] = None
    allocations: list[AllocationBand] = Field(default_factory=list)
    total_target_pct: Decimal = Decimal("0")
    investor_count: int = 0


# ---------------------------------------------------------------------------
# Scoring settings & severity bands
# ---------------------------------------------------------------------------
class SeverityBandOut(AdminSchema):
    id: Optional[UUID] = None
    name: Severity
    min_score: Decimal
    max_score: Decimal
    health_deduction: Decimal
    colour_token: str
    sort_order: int = 0


class SeverityBandIn(AdminSchema):
    name: Severity
    min_score: Decimal = Field(ge=0, le=100)
    max_score: Decimal = Field(ge=0, le=100)
    health_deduction: Decimal = Field(ge=0, le=100)
    colour_token: str = Field(min_length=1, max_length=50)
    sort_order: int = 0


class ScoringSettingsOut(AdminSchema):
    id: Optional[UUID] = None
    scope_type: ScopeType = ScopeType.GLOBAL
    weight_breach: Decimal
    weight_amount: Decimal
    weight_rule: Decimal
    amount_normalisation_cap: Decimal
    health_formula_version: str = "v1"
    is_active: bool = True
    severity_bands: list[SeverityBandOut] = Field(default_factory=list)
    weights_total: Decimal = Decimal("1")


class ScoringSettingsUpdate(AdminSchema):
    weight_breach: Optional[Decimal] = Field(default=None, ge=0, le=1)
    weight_amount: Optional[Decimal] = Field(default=None, ge=0, le=1)
    weight_rule: Optional[Decimal] = Field(default=None, ge=0, le=1)
    amount_normalisation_cap: Optional[Decimal] = Field(default=None, gt=0)
    health_formula_version: Optional[str] = Field(default=None, max_length=20)
    severity_bands: Optional[list[SeverityBandIn]] = None


# ---------------------------------------------------------------------------
# Users & assignment
# ---------------------------------------------------------------------------
class AdvisorProfileIn(AdminSchema):
    employee_code: str = Field(min_length=1, max_length=50)
    branch: Optional[str] = Field(default=None, max_length=120)
    segment_focus: Optional[Segment] = None
    can_override_thresholds: bool = False


class UserCreate(AdminSchema):
    email: EmailStr
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=8, max_length=128)
    role: Role = Role.ADVISOR
    phone: Optional[str] = Field(default=None, max_length=32)
    is_active: bool = True
    profile: Optional[AdvisorProfileIn] = None


class UserUpdate(AdminSchema):
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    phone: Optional[str] = Field(default=None, max_length=32)
    is_active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=8, max_length=128)
    branch: Optional[str] = Field(default=None, max_length=120)
    segment_focus: Optional[Segment] = None
    can_override_thresholds: Optional[bool] = Field(
        default=None,
        description="Delegation flag: lets this advisor write investor-scope thresholds.",
    )


class UserOut(AdminSchema):
    id: UUID
    email: str
    full_name: str
    role: Role
    phone: Optional[str] = None
    is_active: bool
    last_login_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    employee_code: Optional[str] = None
    branch: Optional[str] = None
    segment_focus: Optional[Segment] = None
    can_override_thresholds: bool = False
    investor_count: int = 0


class InvestorAssignment(AdminSchema):
    investor_ids: list[UUID] = Field(min_length=1)


class AssignedInvestor(AdminSchema):
    investor_id: UUID
    client_code: str
    full_name: str
    previous_advisor_id: Optional[UUID] = None


class InvestorAssignmentResult(AdminSchema):
    advisor_id: UUID
    advisor_name: str
    reassigned_count: int
    unchanged_count: int
    reassigned: list[AssignedInvestor] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Audit trail
# ---------------------------------------------------------------------------
class AuditLogOut(AdminSchema):
    id: UUID
    actor_user_id: UUID
    actor_email: Optional[str] = None
    actor_name: Optional[str] = None
    action: str
    entity_type: str
    entity_id: UUID
    before_json: Optional[dict[str, Any]] = None
    after_json: Optional[dict[str, Any]] = None
    ip_address: Optional[str] = None
    created_at: datetime


class AuditLogPage(AdminSchema):
    items: list[AuditLogOut] = Field(default_factory=list)
    total: int = 0
    limit: int = 50
    offset: int = 0
    actions: list[str] = Field(default_factory=list, description="Distinct verbs, for the filter.")
    entity_types: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Firm-wide overview
# ---------------------------------------------------------------------------
class SeverityCount(AdminSchema):
    severity: Severity
    count: int = 0
    amount: Decimal = Decimal("0")


class TopRule(AdminSchema):
    rule_code: str
    rule_name: str
    insight_type: InsightType
    count: int = 0
    open_count: int = 0
    amount: Decimal = Decimal("0")


class AdvisorLoad(AdminSchema):
    advisor_id: UUID
    full_name: str
    email: str
    investor_count: int = 0
    open_insight_count: int = 0
    can_override_thresholds: bool = False


class AdminOverview(AdminSchema):
    advisors: int = 0
    admins: int = 0
    investors: int = 0
    portfolios: int = 0
    analysed_portfolios: int = 0
    total_aum: Decimal = Decimal("0")
    open_insights: int = 0
    total_insights: int = 0
    total_amount_at_risk: Decimal = Decimal("0")
    total_opportunity_amount: Decimal = Decimal("0")
    average_health_score: Optional[Decimal] = None
    insight_distribution: list[SeverityCount] = Field(default_factory=list)
    top_rules: list[TopRule] = Field(default_factory=list)
    investors_by_risk_category: dict[str, int] = Field(default_factory=dict)
    advisor_load: list[AdvisorLoad] = Field(default_factory=list)
    active_rule_configs: int = 0
    config_versions: int = 0
    audit_events: int = 0
    disclaimer: str = ""
