import type {
  ISODateTime,
  Money,
  Numeric,
  Pct,
  Timestamped,
  UUID,
} from "./common";
import type {
  AssetClass,
  AuditAction,
  Dimension,
  InsightType,
  RiskCategory,
  RuleCode,
  ScopeType,
  Severity,
} from "./enums";

/** A field descriptor out of `param_schema_json`; drives the admin form. */
export interface RuleParamSchemaField {
  key: string;
  label: string;
  type: "number" | "percent" | "currency" | "integer" | "boolean" | "string" | "band";
  min?: number;
  max?: number;
  step?: number;
  unit?: string | null;
  required?: boolean;
  description?: string | null;
  default?: unknown;
}

export interface RuleParamSchema {
  fields: RuleParamSchemaField[];
  [key: string]: unknown;
}

/** `GET /api/v1/admin/rules` — the rule catalogue row. */
export interface RuleDefinition extends Timestamped {
  id: UUID;
  code: RuleCode | string;
  name: string;
  description: string;
  insight_type: InsightType;
  dimension: Dimension;
  default_params_json: Record<string, unknown>;
  param_schema_json: RuleParamSchema;
  explanation_template: string;
  action_template: string;
  default_priority_weight: number;
  is_system: boolean;
  is_active: boolean;
  /** Catalogue rollups shown next to each rule. */
  active_scope_count?: number;
  fired_count?: number;
}

/** A scoped, versioned threshold row (`rule_configs`). */
export interface RuleConfig extends Timestamped {
  id: UUID;
  rule_definition_id: UUID;
  rule_code?: RuleCode | string;
  scope_type: ScopeType;
  scope_ref_id?: UUID | null;
  scope_ref_key?: string | null;
  params_json: Record<string, unknown>;
  priority_weight?: number | null;
  min_opportunity_amount?: Money | null;
  is_enabled: boolean;
  version: number;
  effective_from: ISODateTime;
  superseded_by_id?: UUID | null;
  created_by?: UUID | null;
  created_by_name?: string | null;
}

/** `PUT /api/v1/admin/rules/{code}/configs` — upsert creates a new version. */
export interface RuleConfigUpsertRequest {
  scope_type: ScopeType;
  scope_ref_key?: string | null;
  scope_ref_id?: UUID | null;
  params_json: Record<string, unknown>;
  priority_weight?: number | null;
  min_opportunity_amount?: number | null;
  is_enabled?: boolean;
}

export interface RuleConfigListResponse {
  rule: RuleDefinition;
  configs: RuleConfig[];
}

/** `POST /api/v1/admin/rules/{code}/preview-impact` — Demo Scenario 15. */
export interface PreviewImpactRequest extends RuleConfigUpsertRequest {
  sample_limit?: number;
}

export interface PreviewImpactResponse {
  investors_affected: number;
  insights_before: number;
  insights_after: number;
  insights_resolved: number;
  insights_added: number;
  severity_before: Partial<Record<Severity, number>>;
  severity_after: Partial<Record<Severity, number>>;
  amount_at_risk_before?: Money;
  amount_at_risk_after?: Money;
  samples?: {
    investor_id: UUID;
    investor_name: string;
    change: "added" | "removed" | "severity_changed" | "unchanged";
    before_severity?: Severity | null;
    after_severity?: Severity | null;
  }[];
}

export interface ModelAllocation {
  id?: UUID;
  model_portfolio_id?: UUID;
  asset_class: AssetClass;
  min_pct: Pct;
  target_pct: Pct;
  max_pct: Pct;
}

/** `GET/PUT /api/v1/admin/model-portfolios`. */
export interface ModelPortfolio extends Timestamped {
  id: UUID;
  name: string;
  risk_category: RiskCategory;
  description?: string | null;
  version: number;
  is_active: boolean;
  created_by?: UUID | null;
  allocations: ModelAllocation[];
}

export interface ModelPortfolioUpsertRequest {
  id?: UUID;
  name: string;
  risk_category: RiskCategory;
  description?: string | null;
  is_active?: boolean;
  allocations: ModelAllocation[];
}

export interface SeverityBand {
  id?: UUID;
  name: Severity;
  min_score: Numeric;
  max_score: Numeric;
  health_deduction: Numeric;
  colour_token: string;
  sort_order: number;
}

/** `GET/PUT /api/v1/admin/scoring`. */
export interface ScoringSettings {
  id?: UUID;
  scope_type: "global" | "advisor";
  scope_ref_id?: UUID | null;
  weight_breach: Numeric;
  weight_amount: Numeric;
  weight_rule: Numeric;
  amount_normalisation_cap: Money;
  health_formula_version: string;
  is_active: boolean;
  bands: SeverityBand[];
}

export interface ScoringSettingsUpdateRequest {
  weight_breach: number;
  weight_amount: number;
  weight_rule: number;
  amount_normalisation_cap: number;
  bands: SeverityBand[];
}

/** `GET/POST /api/v1/admin/users`. */
export interface AdminUser extends Timestamped {
  id: UUID;
  email: string;
  full_name: string;
  role: "advisor" | "admin";
  phone?: string | null;
  is_active: boolean;
  last_login_at?: ISODateTime | null;
  employee_code?: string | null;
  branch?: string | null;
  segment_focus?: string | null;
  can_override_thresholds?: boolean;
  investor_count?: number;
}

export interface AdminUserCreateRequest {
  email: string;
  full_name: string;
  role: "advisor" | "admin";
  password?: string;
  phone?: string | null;
  employee_code?: string | null;
  branch?: string | null;
  segment_focus?: string | null;
  can_override_thresholds?: boolean;
}

export interface InvestorAssignmentRequest {
  investor_ids: UUID[];
  advisor_id: UUID;
}

/** `GET /api/v1/admin/audit-logs`. */
export interface AuditLog {
  id: UUID;
  actor_user_id: UUID;
  actor_name?: string | null;
  action: AuditAction | string;
  entity_type: string;
  entity_id: UUID;
  before_json?: Record<string, unknown> | null;
  after_json?: Record<string, unknown> | null;
  ip_address?: string | null;
  created_at: ISODateTime;
}

export interface AuditLogParams {
  action?: AuditAction | string;
  actor_user_id?: UUID;
  entity_type?: string;
  entity_id?: UUID;
  from_date?: string;
  to_date?: string;
  page?: number;
  page_size?: number;
}

/** Firm-wide analytics for the admin overview screen. */
export interface FirmOverview {
  investor_count: number;
  advisor_count: number;
  total_aum: Money;
  open_insight_count: number;
  total_amount_at_risk: Money;
  total_opportunity_amount: Money;
  counts_by_severity: Partial<Record<Severity, number>>;
  top_rules: { rule_code: RuleCode | string; fired_count: number; total_amount: Money }[];
  average_health_score?: Numeric | null;
}
