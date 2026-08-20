/**
 * The admin console's view of the FastAPI contract.
 *
 * `@/types/admin` is the hand-written mirror of the backend schemas, but the
 * two have drifted in a few places (`RuleConfigsResponse` splits `current` /
 * `history`, the scoring payload calls its bands `severity_bands`, the overview
 * returns distributions as lists rather than records). Rather than edit the
 * shared mirror — which the advisor screens also import — every admin screen
 * reads the API through the normalisers below, which accept *either* shape and
 * hand back one canonical DTO. If the backend is not running the normalisers
 * degrade to empty collections instead of throwing, so the screens can still
 * render their empty states.
 */
import type { UUID } from "@/types/common";
import type {
  AssetClass,
  Dimension,
  InsightType,
  RiskCategory,
  ScopeType,
  Segment,
  Severity,
} from "@/types/enums";

// ---------------------------------------------------------------------------
// Safe readers
// ---------------------------------------------------------------------------
export type Dict = Record<string, unknown>;

function isDict(value: unknown): value is Dict {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function str(value: unknown, fallback = ""): string {
  return typeof value === "string" ? value : fallback;
}

function num(value: unknown, fallback = 0): number {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return fallback;
}

function bool(value: unknown, fallback = false): boolean {
  return typeof value === "boolean" ? value : fallback;
}

function dict(value: unknown): Dict {
  return isDict(value) ? value : {};
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function optStr(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function optNum(value: unknown): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = num(value, Number.NaN);
  return Number.isFinite(parsed) ? parsed : null;
}

/** `"risk_category:moderate"` from the parts — mirrors `scope_label()`. */
export function scopeLabelOf(
  scopeType: string,
  scopeRefKey?: string | null,
  scopeRefId?: string | null,
): string {
  if (scopeType === "global") return "global";
  const ref = scopeRefKey || scopeRefId;
  return ref ? `${scopeType}:${ref}` : scopeType;
}

// ---------------------------------------------------------------------------
// Rule catalogue
// ---------------------------------------------------------------------------
export interface ActiveScopeDto {
  rule_config_id: UUID;
  scope_type: ScopeType;
  scope_ref_key: string | null;
  scope_ref_id: UUID | null;
  scope_label: string;
  params_json: Dict;
  priority_weight: number | null;
  min_opportunity_amount: number | null;
  is_enabled: boolean;
  version: number;
  effective_from: string | null;
}

export interface RuleSummaryDto {
  id: UUID;
  code: string;
  name: string;
  description: string;
  insight_type: InsightType;
  dimension: Dimension;
  default_params_json: Dict;
  default_priority_weight: number;
  is_system: boolean;
  is_active: boolean;
  active_scopes: ActiveScopeDto[];
  config_count: number;
  fired_count: number;
  open_count: number;
}

export interface RuleDetailDto extends RuleSummaryDto {
  param_schema_json: Dict;
  explanation_template: string;
  action_template: string;
}

export function toActiveScope(raw: unknown): ActiveScopeDto {
  const d = dict(raw);
  const scopeType = str(d.scope_type, "global") as ScopeType;
  const key = optStr(d.scope_ref_key);
  const id = optStr(d.scope_ref_id);
  return {
    rule_config_id: str(d.rule_config_id ?? d.id),
    scope_type: scopeType,
    scope_ref_key: key,
    scope_ref_id: id,
    scope_label: str(d.scope_label) || scopeLabelOf(scopeType, key, id),
    params_json: dict(d.params_json ?? d.params),
    priority_weight: optNum(d.priority_weight),
    min_opportunity_amount: optNum(d.min_opportunity_amount),
    is_enabled: bool(d.is_enabled, true),
    version: num(d.version, 1),
    effective_from: optStr(d.effective_from),
  };
}

export function toRuleSummary(raw: unknown): RuleSummaryDto {
  const d = dict(raw);
  const scopes = list(d.active_scopes).map(toActiveScope);
  return {
    id: str(d.id),
    code: str(d.code),
    name: str(d.name) || str(d.code),
    description: str(d.description),
    insight_type: str(d.insight_type, "risk") as InsightType,
    dimension: str(d.dimension, "portfolio") as Dimension,
    default_params_json: dict(d.default_params_json),
    default_priority_weight: num(d.default_priority_weight, 5),
    is_system: bool(d.is_system, true),
    is_active: bool(d.is_active, true),
    active_scopes: scopes,
    config_count: num(d.config_count ?? d.active_scope_count, scopes.length),
    fired_count: num(d.fired_count),
    open_count: num(d.open_count),
  };
}

export function toRuleDetail(raw: unknown): RuleDetailDto {
  const d = dict(raw);
  return {
    ...toRuleSummary(raw),
    param_schema_json: dict(d.param_schema_json),
    explanation_template: str(d.explanation_template),
    action_template: str(d.action_template),
  };
}

export function toRuleSummaries(raw: unknown): RuleSummaryDto[] {
  const items = Array.isArray(raw) ? raw : list(dict(raw).items);
  return items.map(toRuleSummary);
}

// ---------------------------------------------------------------------------
// Scoped config versions
// ---------------------------------------------------------------------------
export interface RuleConfigVersionDto {
  id: UUID;
  rule_definition_id: UUID;
  rule_code: string;
  scope_type: ScopeType;
  scope_ref_key: string | null;
  scope_ref_id: UUID | null;
  scope_label: string;
  params_json: Dict;
  priority_weight: number | null;
  min_opportunity_amount: number | null;
  is_enabled: boolean;
  version: number;
  effective_from: string | null;
  superseded_by_id: UUID | null;
  is_current: boolean;
  created_by: UUID | null;
  created_by_email: string | null;
  created_at: string | null;
}

export interface RuleConfigsDto {
  rule_code: string;
  rule_definition_id: UUID;
  default_params_json: Dict;
  param_schema_json: Dict;
  current: RuleConfigVersionDto[];
  history: RuleConfigVersionDto[];
}

export function toRuleConfigVersion(raw: unknown, ruleCode = ""): RuleConfigVersionDto {
  const d = dict(raw);
  const scopeType = str(d.scope_type, "global") as ScopeType;
  const key = optStr(d.scope_ref_key);
  const id = optStr(d.scope_ref_id);
  const supersededBy = optStr(d.superseded_by_id);
  return {
    id: str(d.id),
    rule_definition_id: str(d.rule_definition_id),
    rule_code: str(d.rule_code) || ruleCode,
    scope_type: scopeType,
    scope_ref_key: key,
    scope_ref_id: id,
    scope_label: str(d.scope_label) || scopeLabelOf(scopeType, key, id),
    params_json: dict(d.params_json ?? d.params),
    priority_weight: optNum(d.priority_weight),
    min_opportunity_amount: optNum(d.min_opportunity_amount),
    is_enabled: bool(d.is_enabled, true),
    version: num(d.version, 1),
    effective_from: optStr(d.effective_from),
    superseded_by_id: supersededBy,
    is_current: "is_current" in d ? bool(d.is_current, true) : supersededBy === null,
    created_by: optStr(d.created_by),
    created_by_email: optStr(d.created_by_email) ?? optStr(d.created_by_name),
    created_at: optStr(d.created_at),
  };
}

export function toRuleConfigs(raw: unknown, ruleCode = ""): RuleConfigsDto {
  const d = dict(raw);
  const code = str(d.rule_code) || ruleCode;

  // Shape A (live backend): `{ current: [], history: [] }`.
  // Shape B (types/admin mirror): `{ rule, configs: [] }` — split by is_current.
  const hasSplit = Array.isArray(d.current) || Array.isArray(d.history);
  const flat = list(d.configs).map((row) => toRuleConfigVersion(row, code));

  const current = hasSplit
    ? list(d.current).map((row) => toRuleConfigVersion(row, code))
    : flat.filter((row) => row.is_current);
  const history = hasSplit
    ? list(d.history).map((row) => toRuleConfigVersion(row, code))
    : flat.filter((row) => !row.is_current);

  const rule = dict(d.rule);
  return {
    rule_code: code,
    rule_definition_id: str(d.rule_definition_id ?? rule.id),
    default_params_json: dict(d.default_params_json ?? rule.default_params_json),
    param_schema_json: dict(d.param_schema_json ?? rule.param_schema_json),
    current,
    history,
  };
}

// ---------------------------------------------------------------------------
// Impact preview (Demo Scenario 5)
// ---------------------------------------------------------------------------
export interface InsightDeltaDto {
  insight_fingerprint: string;
  rule_code: string;
  dimension: string;
  dimension_value: string;
  severity: Severity;
  observed_value: number;
  threshold_value: number;
  affected_amount: number;
  title: string;
}

export interface SeverityChangeDto {
  insight_fingerprint: string;
  rule_code: string;
  dimension_value: string;
  severity_before: Severity;
  severity_after: Severity;
  threshold_before: number;
  threshold_after: number;
  affected_amount_before: number;
  affected_amount_after: number;
  priority_score_before: number;
  priority_score_after: number;
}

export interface InvestorImpactDto {
  investor_id: UUID;
  client_code: string;
  full_name: string;
  risk_category: RiskCategory;
  segment: Segment;
  advisor_id: UUID;
  insights_before: number;
  insights_after: number;
  insights_resolved: InsightDeltaDto[];
  insights_added: InsightDeltaDto[];
  severity_changes: SeverityChangeDto[];
  health_score_before: number | null;
  health_score_after: number | null;
  health_score_delta: number | null;
  amount_at_risk_before: number;
  amount_at_risk_after: number;
  threshold_before: number | null;
  threshold_after: number | null;
}

export interface PreviewImpactDto {
  rule_code: string;
  scope_label: string;
  persisted: boolean;
  investors_in_scope: number;
  investors_evaluated: number;
  investors_skipped: number;
  insights_resolved: number;
  insights_added: number;
  severity_changes_count: number;
  net_insight_change: number;
  total_amount_at_risk_before: number;
  total_amount_at_risk_after: number;
  total_amount_at_risk_delta: number;
  average_health_score_delta: number;
  config_fingerprint_before: string;
  config_fingerprint_after: string;
  params_before: Dict;
  params_after: Dict;
  summary: string;
  per_investor: InvestorImpactDto[];
  warnings: string[];
}

function toInsightDelta(raw: unknown): InsightDeltaDto {
  const d = dict(raw);
  return {
    insight_fingerprint: str(d.insight_fingerprint),
    rule_code: str(d.rule_code),
    dimension: str(d.dimension),
    dimension_value: str(d.dimension_value),
    severity: str(d.severity, "low") as Severity,
    observed_value: num(d.observed_value),
    threshold_value: num(d.threshold_value),
    affected_amount: num(d.affected_amount),
    title: str(d.title),
  };
}

function toSeverityChange(raw: unknown): SeverityChangeDto {
  const d = dict(raw);
  return {
    insight_fingerprint: str(d.insight_fingerprint),
    rule_code: str(d.rule_code),
    dimension_value: str(d.dimension_value),
    severity_before: str(d.severity_before, "low") as Severity,
    severity_after: str(d.severity_after, "low") as Severity,
    threshold_before: num(d.threshold_before),
    threshold_after: num(d.threshold_after),
    affected_amount_before: num(d.affected_amount_before),
    affected_amount_after: num(d.affected_amount_after),
    priority_score_before: num(d.priority_score_before),
    priority_score_after: num(d.priority_score_after),
  };
}

function toInvestorImpact(raw: unknown): InvestorImpactDto {
  const d = dict(raw);
  return {
    investor_id: str(d.investor_id),
    client_code: str(d.client_code),
    full_name: str(d.full_name),
    risk_category: str(d.risk_category, "moderate") as RiskCategory,
    segment: str(d.segment, "mass") as Segment,
    advisor_id: str(d.advisor_id),
    insights_before: num(d.insights_before),
    insights_after: num(d.insights_after),
    insights_resolved: list(d.insights_resolved).map(toInsightDelta),
    insights_added: list(d.insights_added).map(toInsightDelta),
    severity_changes: list(d.severity_changes).map(toSeverityChange),
    health_score_before: optNum(d.health_score_before),
    health_score_after: optNum(d.health_score_after),
    health_score_delta: optNum(d.health_score_delta),
    amount_at_risk_before: num(d.amount_at_risk_before),
    amount_at_risk_after: num(d.amount_at_risk_after),
    threshold_before: optNum(d.threshold_before),
    threshold_after: optNum(d.threshold_after),
  };
}

export function toPreviewImpact(raw: unknown): PreviewImpactDto {
  const d = dict(raw);
  const perInvestor = list(d.per_investor).map(toInvestorImpact);
  const resolved = num(d.insights_resolved);
  const added = num(d.insights_added);
  return {
    rule_code: str(d.rule_code),
    scope_label: str(d.scope_label, "global"),
    persisted: bool(d.persisted, false),
    investors_in_scope: num(
      d.investors_in_scope ?? d.investors_affected,
      perInvestor.length,
    ),
    investors_evaluated: num(d.investors_evaluated, perInvestor.length),
    investors_skipped: num(d.investors_skipped),
    insights_resolved: resolved,
    insights_added: added,
    severity_changes_count: num(
      d.severity_changes_count,
      perInvestor.reduce((total, row) => total + row.severity_changes.length, 0),
    ),
    net_insight_change: num(d.net_insight_change, added - resolved),
    total_amount_at_risk_before: num(
      d.total_amount_at_risk_before ?? d.amount_at_risk_before,
    ),
    total_amount_at_risk_after: num(d.total_amount_at_risk_after ?? d.amount_at_risk_after),
    total_amount_at_risk_delta: num(d.total_amount_at_risk_delta),
    average_health_score_delta: num(d.average_health_score_delta),
    config_fingerprint_before: str(d.config_fingerprint_before),
    config_fingerprint_after: str(d.config_fingerprint_after),
    params_before: dict(d.params_before),
    params_after: dict(d.params_after),
    summary: str(d.summary),
    per_investor: perInvestor,
    warnings: list(d.warnings)
      .map((item) => str(item))
      .filter(Boolean),
  };
}

// ---------------------------------------------------------------------------
// Model portfolios
// ---------------------------------------------------------------------------
export interface AllocationBandDto {
  asset_class: AssetClass;
  min_pct: number;
  target_pct: number;
  max_pct: number;
}

export interface ModelPortfolioDto {
  id: UUID;
  name: string;
  risk_category: RiskCategory;
  description: string;
  version: number;
  is_active: boolean;
  allocations: AllocationBandDto[];
  total_target_pct: number;
  investor_count: number;
}

export function toAllocationBand(raw: unknown): AllocationBandDto {
  const d = dict(raw);
  return {
    asset_class: str(d.asset_class, "equity") as AssetClass,
    min_pct: num(d.min_pct),
    target_pct: num(d.target_pct),
    max_pct: num(d.max_pct),
  };
}

export function toModelPortfolio(raw: unknown): ModelPortfolioDto {
  const d = dict(raw);
  const allocations = list(d.allocations).map(toAllocationBand);
  return {
    id: str(d.id),
    name: str(d.name),
    risk_category: str(d.risk_category, "moderate") as RiskCategory,
    description: str(d.description),
    version: num(d.version, 1),
    is_active: bool(d.is_active, true),
    allocations,
    total_target_pct: num(
      d.total_target_pct,
      allocations.reduce((total, band) => total + band.target_pct, 0),
    ),
    investor_count: num(d.investor_count),
  };
}

export function toModelPortfolios(raw: unknown): ModelPortfolioDto[] {
  const items = Array.isArray(raw) ? raw : list(dict(raw).items);
  return items.map(toModelPortfolio);
}

// ---------------------------------------------------------------------------
// Scoring settings & severity bands
// ---------------------------------------------------------------------------
export interface SeverityBandDto {
  name: Severity;
  min_score: number;
  max_score: number;
  health_deduction: number;
  colour_token: string;
  sort_order: number;
}

export interface ScoringSettingsDto {
  weight_breach: number;
  weight_amount: number;
  weight_rule: number;
  amount_normalisation_cap: number;
  health_formula_version: string;
  is_active: boolean;
  severity_bands: SeverityBandDto[];
  weights_total: number;
}

export function toSeverityBand(raw: unknown): SeverityBandDto {
  const d = dict(raw);
  return {
    name: str(d.name, "low") as Severity,
    min_score: num(d.min_score),
    max_score: num(d.max_score),
    health_deduction: num(d.health_deduction),
    colour_token: str(d.colour_token, "slate"),
    sort_order: num(d.sort_order),
  };
}

export function toScoringSettings(raw: unknown): ScoringSettingsDto {
  const d = dict(raw);
  const bands = list(d.severity_bands ?? d.bands).map(toSeverityBand);
  const breach = num(d.weight_breach, 0.4);
  const amount = num(d.weight_amount, 0.4);
  const rule = num(d.weight_rule, 0.2);
  return {
    weight_breach: breach,
    weight_amount: amount,
    weight_rule: rule,
    amount_normalisation_cap: num(d.amount_normalisation_cap, 1_000_000),
    health_formula_version: str(d.health_formula_version, "v1"),
    is_active: bool(d.is_active, true),
    severity_bands: [...bands].sort((a, b) => b.sort_order - a.sort_order),
    weights_total: num(d.weights_total, breach + amount + rule),
  };
}

// ---------------------------------------------------------------------------
// Users & assignment
// ---------------------------------------------------------------------------
export interface AdminUserDto {
  id: UUID;
  email: string;
  full_name: string;
  role: "advisor" | "admin";
  phone: string | null;
  is_active: boolean;
  last_login_at: string | null;
  employee_code: string | null;
  branch: string | null;
  segment_focus: Segment | null;
  can_override_thresholds: boolean;
  investor_count: number;
}

export function toAdminUser(raw: unknown): AdminUserDto {
  const d = dict(raw);
  return {
    id: str(d.id),
    email: str(d.email),
    full_name: str(d.full_name),
    role: str(d.role, "advisor") === "admin" ? "admin" : "advisor",
    phone: optStr(d.phone),
    is_active: bool(d.is_active, true),
    last_login_at: optStr(d.last_login_at),
    employee_code: optStr(d.employee_code),
    branch: optStr(d.branch),
    segment_focus: optStr(d.segment_focus) as Segment | null,
    can_override_thresholds: bool(d.can_override_thresholds, false),
    investor_count: num(d.investor_count),
  };
}

export function toAdminUsers(raw: unknown): AdminUserDto[] {
  const items = Array.isArray(raw) ? raw : list(dict(raw).items);
  return items.map(toAdminUser);
}

// ---------------------------------------------------------------------------
// Audit trail
// ---------------------------------------------------------------------------
export interface AuditLogDto {
  id: UUID;
  actor_user_id: UUID;
  actor_email: string | null;
  actor_name: string | null;
  action: string;
  entity_type: string;
  entity_id: UUID;
  before_json: Dict | null;
  after_json: Dict | null;
  ip_address: string | null;
  created_at: string;
}

export interface AuditLogPageDto {
  items: AuditLogDto[];
  total: number;
  limit: number;
  offset: number;
  actions: string[];
  entity_types: string[];
}

export function toAuditLog(raw: unknown): AuditLogDto {
  const d = dict(raw);
  return {
    id: str(d.id),
    actor_user_id: str(d.actor_user_id),
    actor_email: optStr(d.actor_email),
    actor_name: optStr(d.actor_name),
    action: str(d.action),
    entity_type: str(d.entity_type),
    entity_id: str(d.entity_id),
    before_json: isDict(d.before_json) ? d.before_json : null,
    after_json: isDict(d.after_json) ? d.after_json : null,
    ip_address: optStr(d.ip_address),
    created_at: str(d.created_at),
  };
}

export function toAuditLogPage(raw: unknown): AuditLogPageDto {
  if (Array.isArray(raw)) {
    const items = raw.map(toAuditLog);
    return {
      items,
      total: items.length,
      limit: items.length,
      offset: 0,
      actions: [],
      entity_types: [],
    };
  }
  const d = dict(raw);
  const items = list(d.items).map(toAuditLog);
  return {
    items,
    total: num(d.total, items.length),
    limit: num(d.limit ?? d.page_size, 50),
    offset: num(d.offset, 0),
    actions: list(d.actions)
      .map((item) => str(item))
      .filter(Boolean),
    entity_types: list(d.entity_types)
      .map((item) => str(item))
      .filter(Boolean),
  };
}

// ---------------------------------------------------------------------------
// Firm overview
// ---------------------------------------------------------------------------
export interface SeverityCountDto {
  severity: Severity;
  count: number;
  amount: number;
}

export interface TopRuleDto {
  rule_code: string;
  rule_name: string;
  insight_type: InsightType;
  count: number;
  open_count: number;
  amount: number;
}

export interface AdvisorLoadDto {
  advisor_id: UUID;
  full_name: string;
  email: string;
  investor_count: number;
  open_insight_count: number;
  can_override_thresholds: boolean;
}

export interface AdminOverviewDto {
  advisors: number;
  admins: number;
  investors: number;
  portfolios: number;
  analysed_portfolios: number;
  total_aum: number;
  open_insights: number;
  total_insights: number;
  total_amount_at_risk: number;
  total_opportunity_amount: number;
  average_health_score: number | null;
  insight_distribution: SeverityCountDto[];
  top_rules: TopRuleDto[];
  investors_by_risk_category: Record<string, number>;
  advisor_load: AdvisorLoadDto[];
  active_rule_configs: number;
  config_versions: number;
  audit_events: number;
}

export function toAdminOverview(raw: unknown): AdminOverviewDto {
  const d = dict(raw);

  // Shape A: `insight_distribution: [{severity, count, amount}]`.
  // Shape B: `counts_by_severity: {critical: 3, ...}`.
  const distribution: SeverityCountDto[] = Array.isArray(d.insight_distribution)
    ? d.insight_distribution.map((row) => {
        const entry = dict(row);
        return {
          severity: str(entry.severity, "low") as Severity,
          count: num(entry.count),
          amount: num(entry.amount),
        };
      })
    : Object.entries(dict(d.counts_by_severity)).map(([severity, count]) => ({
        severity: severity as Severity,
        count: num(count),
        amount: 0,
      }));

  const byRisk: Record<string, number> = {};
  for (const [key, value] of Object.entries(dict(d.investors_by_risk_category))) {
    byRisk[key] = num(value);
  }

  return {
    advisors: num(d.advisors ?? d.advisor_count),
    admins: num(d.admins),
    investors: num(d.investors ?? d.investor_count),
    portfolios: num(d.portfolios),
    analysed_portfolios: num(d.analysed_portfolios),
    total_aum: num(d.total_aum),
    open_insights: num(d.open_insights ?? d.open_insight_count),
    total_insights: num(d.total_insights),
    total_amount_at_risk: num(d.total_amount_at_risk),
    total_opportunity_amount: num(d.total_opportunity_amount),
    average_health_score: optNum(d.average_health_score),
    insight_distribution: distribution,
    top_rules: list(d.top_rules).map((row) => {
      const entry = dict(row);
      return {
        rule_code: str(entry.rule_code),
        rule_name: str(entry.rule_name) || str(entry.rule_code),
        insight_type: str(entry.insight_type, "risk") as InsightType,
        count: num(entry.count ?? entry.fired_count),
        open_count: num(entry.open_count),
        amount: num(entry.amount ?? entry.total_amount),
      };
    }),
    investors_by_risk_category: byRisk,
    advisor_load: list(d.advisor_load).map((row) => {
      const entry = dict(row);
      return {
        advisor_id: str(entry.advisor_id),
        full_name: str(entry.full_name),
        email: str(entry.email),
        investor_count: num(entry.investor_count),
        open_insight_count: num(entry.open_insight_count),
        can_override_thresholds: bool(entry.can_override_thresholds),
      };
    }),
    active_rule_configs: num(d.active_rule_configs),
    config_versions: num(d.config_versions),
    audit_events: num(d.audit_events),
  };
}
