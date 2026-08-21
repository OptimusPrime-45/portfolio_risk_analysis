/**
 * Types mirroring the FastAPI response schemas.
 *
 * Hand-written rather than generated: there is no OpenAPI codegen step in this
 * project, and inventing one under the deadline would cost more than it saves.
 * The trade-off is that these can drift from the backend - each block names the
 * Pydantic model it mirrors so drift is at least findable.
 *
 * Money and probabilities arrive as JSON strings, not numbers. FastAPI
 * serialises Decimal as a string, and parsing it to a float on the way in would
 * reintroduce exactly the precision drift the backend works to avoid. Format at
 * the edge with the helpers in ./format.
 */

/** app/schemas/auth.py :: UserResponse */
export interface User {
  id: string;
  email: string;
  full_name: string;
  role: "advisor" | "admin" | "investor";
}

/** app/schemas/auth.py :: LoginResponse */
export interface LoginResponse {
  user: User;
  access_token: string;
  token_type: string;
}

/** app/schemas/triage.py :: TriageActionResponse */
export interface TriageAction {
  rule_code: string;
  dimension: string;
  dimension_value: string;
  amount: string;
  delta_probability: string;
  probability_after: string;
  rationale: string | null;
}

/** app/schemas/triage.py :: TriageQueueItem */
export interface TriageQueueItem {
  investor_id: string;
  client_code: string;
  full_name: string;
  risk_category: string;
  portfolio_value: string;

  triage_score: string | null;
  probability: string | null;
  goal_risk: string | null;
  recoverable: string | null;
  value_at_stake: string | null;

  goal_type: string | null;
  target_amount: string | null;
  horizon_years: number | null;

  assumption_set_id: string | null;
  assumption_set_version: number | null;
  analysis_run_id: string | null;
  analysed_at: string | null;

  best_action: TriageAction | null;
  open_insight_count: number;

  /**
   * False when the client cannot be assessed. Rendered in a separate section -
   * "we cannot assess this client" and "this client is fine" must never look
   * the same on screen.
   */
  is_ranked: boolean;
  unranked_reason: string | null;

  /**
   * A plain-language PS-03 explanation of why this client is at their position:
   * goal probability context + the highest-priority open insight driving the risk.
   * Null when there are no open insights and no projection context.
   */
  ranking_reason: string | null;
}

/** app/schemas/triage.py :: TriageQueueResponse */
export interface TriageQueue {
  ranked: TriageQueueItem[];
  unranked: TriageQueueItem[];
  total: number;
  ranked_count: number;
  unranked_count: number;
}

/** app/schemas/insight.py :: ActionQueueItemResponse (the ORIGINAL severity ordering) */
export interface ActionQueueItem {
  insight_id: string;
  investor_id: string;
  client_code: string;
  client_name: string;
  risk_category: string;
  title: string;
  dimension: string;
  dimension_value: string;
  severity: string;
  priority_score: string;
  affected_amount: string;
  explanation_text: string;
  suggested_action: string;
  status: string;
  created_at: string;
}

/** app/schemas/insight.py :: InsightResponse */
export interface Insight {
  id: string;
  analysis_run_id: string;
  investor_id: string;
  insight_fingerprint: string;
  insight_type: "risk" | "opportunity";
  title: string;
  dimension: string;
  dimension_value: string;
  observed_value: string;
  observed_unit: string;
  observed_amount: string;
  threshold_value: string;
  threshold_operator: string;
  /** Which config scope supplied the threshold - "risk_category:moderate". */
  threshold_source_scope: string;
  breach_magnitude: string;
  affected_amount: string;
  priority_score: string;
  severity: "critical" | "high" | "medium" | "low";
  explanation_text: string;
  suggested_action: string;
  status: string;
  created_at: string;
}

/** app/schemas/analysis.py :: CandidatePricingResponse */
export interface CandidatePricing {
  id: string;
  rule_code: string;
  dimension: string;
  dimension_value: string;
  move_kind: string;
  amount: string;
  probability_before: string;
  probability_after: string;
  delta_probability: string;
  volatility_before: string;
  volatility_after: string;
  concentration_before: string;
  concentration_after: string;
  /** Decided by RISK, never by delta_probability. Show the reason, don't hide the move. */
  is_eligible: boolean;
  ineligible_reason: string | null;
  rationale: string | null;
  rank: number;
  insight_id: string | null;
}

/** app/schemas/analysis.py :: GoalProjectionResponse */
export interface GoalProjection {
  id: string;
  goal_id: string;
  investor_id: string;
  assumption_set_id: string | null;
  assumption_set_version: number | null;
  probability: string;
  median_wealth: string;
  p5_wealth: string;
  p95_wealth: string;
  expected_terminal_wealth: string | null;
  method: string;
  seed: number;
  n_paths: number | null;
  horizon_years: number;
  target_amount: string;
  annual_contribution: string;
  candidates: CandidatePricing[];
}

/** app/schemas/analysis.py :: AnalysisRunResponse */
export interface AnalysisRun {
  id: string;
  portfolio_id: string;
  snapshot_id: string;
  trigger_type: string;
  config_fingerprint: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  insights_count: number;
  total_amount_at_risk: string;
  total_opportunity_amount: string;
  health_score: string | null;
  /** Why the run produced no probability, when it produced none. */
  projection_status: string | null;
  projection_note: string | null;
}

/** app/schemas/analysis.py :: AnalysisRunDetailResponse */
export interface AnalysisRunDetail {
  run: AnalysisRun;
  metrics: PortfolioMetric[];
  projection: GoalProjection | null;
}

export interface PortfolioMetric {
  id: string;
  dimension_type: string;
  dimension_value: string;
  current_value: string;
  weight_pct: string;
  holdings_count: number;
}

/** app/schemas/investor.py :: InvestorResponse */
export interface Investor {
  id: string;
  client_code: string;
  full_name: string;
  email: string | null;
  risk_category: string;
  segment: string;
  age_band: string;
  model_portfolio_id?: string | null;
  investment_objective?: string | null;
  is_active?: boolean;
}

/** app/schemas/goal.py :: GoalResponse */
export interface Goal {
  id: string;
  investor_id: string;
  goal_type: string;
  name: string | null;
  target_amount: string;
  target_date: string;
  annual_contribution: string;
  priority: number;
  is_active: boolean;
}

/** app/schemas/assumption.py :: AssumptionEntryResponse */
export interface AssumptionEntry {
  id: string;
  asset_class: string;
  expected_return_pct: string;
  volatility_pct: string;
}

/** app/schemas/assumption.py :: AssumptionSetResponse */
export interface AssumptionSet {
  id: string;
  name: string;
  description: string | null;
  version: number;
  concentration_k: string;
  correlations_json: Record<string, string>;
  is_active: boolean;
  effective_from: string;
  superseded_by_id: string | null;
  created_by: string;
  created_at: string;
  entries: AssumptionEntry[];
}

/** app/schemas/assumption.py :: AssumptionSetCreate - the PUT payload. */
export interface AssumptionSetCreate {
  name: string;
  description?: string | null;
  concentration_k: string;
  /** Keyed "equity|debt". MUST be round-tripped on save or the new version loses them. */
  correlations: Record<string, string>;
  entries: Array<{
    asset_class: string;
    expected_return_pct: string;
    volatility_pct: string;
  }>;
}

/**
 * app/schemas/admin.py :: AuditLogResponse
 */
export interface AuditLogEntry {
  id: string;
  actor_user_id: string;
  actor_email?: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  before_json: Record<string, unknown> | null;
  after_json: Record<string, unknown> | null;
  ip_address: string | null;
  created_at: string;
}

/** app/schemas/triage.py :: BatchRunResponse */
export interface BatchRun {
  id: string;
  scope: string;
  investor_count: number;
  completed_count: number;
  failed_count: number;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  summary_json: Record<string, unknown>;
}

// ---------------------------------------------------------------------------
// Ingestion / CAS Upload
// ---------------------------------------------------------------------------

export interface IngestionError {
  row: number;
  field: string;
  reason: string;
  raw_value?: unknown;
}

export interface IngestionUploadResponse {
  job_id: string;
  snapshot_id: string | null;
  status: string;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  errors: IngestionError[];
}

export interface IngestionJobResponse {
  id: string;
  portfolio_id: string;
  file_name: string;
  file_format: string;
  status: string;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  error_report_json: {
    errors?: IngestionError[];
    [key: string]: unknown;
  };
  created_at: string;
  completed_at: string | null;
}

// ---------------------------------------------------------------------------
// Admin Rules Management
// ---------------------------------------------------------------------------

export interface AdminRuleDefinition {
  id: string;
  code: string;
  name: string;
  description: string | null;
  insight_type: "risk" | "opportunity";
  dimension: string;
  default_params_json: Record<string, unknown>;
  param_schema_json: Record<string, unknown>;
  explanation_template: string | null;
  action_template: string | null;
  default_priority_weight: number;
  is_system: boolean;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface AdminRuleCreate {
  code: string;
  name: string;
  description?: string | null;
  insight_type: "risk" | "opportunity";
  dimension: string;
  default_params_json: Record<string, unknown>;
  param_schema_json?: Record<string, unknown>;
  explanation_template: string;
  action_template: string;
  default_priority_weight?: number;
}

export interface AdminRuleConfig {
  id: string;
  rule_definition_id: string;
  scope_type: "global" | "risk_category" | "investor" | "advisor";
  scope_ref_key: string | null;
  params_json: Record<string, unknown>;
  priority_weight: number;
  min_opportunity_amount: string;
  is_enabled: boolean;
  version: number;
  effective_from: string;
  superseded_by_id: string | null;
  created_by: string;
  created_at: string;
}

export interface AdminRuleConfigCreate {
  scope_type: "global" | "risk_category" | "investor" | "advisor";
  scope_ref_key?: string | null;
  params_json: Record<string, unknown>;
  priority_weight?: number;
  min_opportunity_amount?: string;
  is_enabled?: boolean;
}

export interface PreviewImpactRequest {
  params_json: Record<string, unknown>;
  scope_type?: string;
  scope_ref_key?: string | null;
}

export interface PreviewImpactResponse {
  rule_code: string;
  total_portfolios_evaluated: number;
  affected_portfolios_count: number;
  new_insights_count: number;
  resolved_insights_count: number;
  changed_insights_count: number;
  avg_health_score_delta: string;
  sample_affected_investors: Array<{
    investor_id: string;
    full_name: string;
    client_code: string;
    current_health_score: string;
    projected_health_score: string;
    insights_delta: number;
  }>;
}

// ---------------------------------------------------------------------------
// Admin Model Portfolios
// ---------------------------------------------------------------------------

export interface ModelAllocation {
  id: string;
  asset_class: string;
  min_pct: string;
  target_pct: string;
  max_pct: string;
}

export interface ModelPortfolio {
  id: string;
  name: string;
  description: string | null;
  risk_category: string;
  version: number;
  is_active: boolean;
  allocations: ModelAllocation[];
  created_at: string;
  updated_at: string;
}

export interface ModelPortfolioUpdate {
  name?: string;
  description?: string | null;
  risk_category: string;
  allocations: Array<{
    asset_class: string;
    min_pct: string | number;
    target_pct: string | number;
    max_pct: string | number;
  }>;
}

// ---------------------------------------------------------------------------
// Admin Scoring & Severity Bands
// ---------------------------------------------------------------------------

export interface SeverityBand {
  id: string;
  name: string;
  min_score: string;
  max_score: string;
  health_deduction: string;
  colour_token: string;
  sort_order: number;
}

export interface ScoringSetting {
  id: string;
  scope_type: string;
  weight_breach: string;
  weight_amount: string;
  weight_rule: string;
  amount_normalisation_cap: string;
  health_formula_version: string;
  is_active: boolean;
}

export interface ScoringConfigResponse {
  settings?: ScoringSetting;
  setting?: ScoringSetting;
  severity_bands: SeverityBand[];
}

export interface ScoringConfigUpdate {
  weight_breach: string | number;
  weight_amount: string | number;
  weight_rule: string | number;
  amount_normalisation_cap?: string | number;
  severity_bands: Array<{
    name: string;
    min_score: string | number;
    max_score: string | number;
    health_deduction: string | number;
    colour_token: string;
    sort_order: number;
  }>;
}

export interface AdminAdvisorProfile {
  employee_code: string;
  branch: string;
  segment_focus: string;
  can_override_thresholds: boolean;
}

export interface AdminUserListItem {
  id: string;
  email: string;
  full_name: string;
  role: string;
  phone: string | null;
  is_active: boolean;
  advisor_profile?: AdminAdvisorProfile | null;
  employee_code?: string | null;
  branch?: string | null;
  segment_focus?: string | null;
  investors?: Array<{
    id: string;
    client_code: string;
    full_name: string;
    risk_category: string;
    segment: string;
    is_active: boolean;
  }>;
  assigned_investors?: Array<{
    id: string;
    client_code: string;
    full_name: string;
  }>;
  created_at?: string;
}

export interface AdminUserCreate {
  email: string;
  password: string;
  full_name: string;
  role?: string;
  phone?: string | null;
  employee_code?: string | null;
  branch?: string | null;
  segment_focus?: string | null;
  can_override_thresholds?: boolean;
  reassign_investor_ids?: string[];
  assigned_investor_ids?: string[];
}

// ---------------------------------------------------------------------------
// Investor Dashboard
// ---------------------------------------------------------------------------

export interface AdvisorContactSummary {
  id: string;
  full_name: string;
  email: string;
  phone: string | null;
  firm_name: string | null;
}

export interface InvestorProfileSummary {
  id: string;
  client_code: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  risk_category: string;
  investment_objective: string | null;
  segment: string;
  age_band: string;
  kyc_status: string | null;
  investment_horizon_years: number | null;
  model_portfolio_name: string | null;
}

export interface PortfolioOverviewSummary {
  portfolio_id: string;
  name: string;
  total_current_value: string;
  total_invested_value: string;
  total_unrealised_gain: string;
  absolute_return_pct: string;
  cash_balance: string;
  holdings_count: number;
  as_of_date: string | null;
  health_score: string | null;
  last_analysed_at: string | null;
}

export interface AssetAllocationItem {
  asset_class: string;
  current_value: string;
  weight_pct: string;
  target_weight_pct: string | null;
  min_weight_pct: string | null;
  max_weight_pct: string | null;
  status: "in_band" | "overweight" | "underweight";
}

export interface SectorExposureItem {
  sector: string;
  current_value: string;
  weight_pct: string;
}

export interface HoldingItemSummary {
  id: string;
  instrument_name: string;
  instrument_code: string | null;
  asset_class: string;
  category: string | null;
  sector: string | null;
  units: string;
  avg_cost_price: string;
  current_price: string;
  price_date: string | null;
  invested_value: string;
  current_value: string;
  unrealised_gain: string;
  return_pct: string;
  weight_pct: string;
}

export interface CandidateActionSummary {
  rule_code: string;
  description: string;
  amount: string;
  delta_probability: string | null;
  probability_after: string | null;
}

export interface InvestorGoalSummary {
  id: string;
  name: string | null;
  goal_type: string;
  target_amount: string;
  target_date: string;
  annual_contribution: string;
  horizon_years: number;
  priority: number;
  probability: string | null;
  median_wealth: string | null;
  p5_wealth: string | null;
  p95_wealth: string | null;
  expected_terminal_wealth: string | null;
  on_track_status: "on_track" | "moderate_risk" | "high_risk" | "unknown";
}

export interface InvestorInsightSummary {
  id: string;
  rule_code: string;
  category: string;
  severity: string;
  title: string;
  description: string;
  recommendation: string | null;
  amount_at_stake: string;
  status: string;
  candidate_actions: CandidateActionSummary[];
}

export interface InvestorDashboardResponse {
  investor: InvestorProfileSummary;
  advisor: AdvisorContactSummary | null;
  portfolio: PortfolioOverviewSummary | null;
  asset_allocation: AssetAllocationItem[];
  sector_exposure: SectorExposureItem[];
  holdings: HoldingItemSummary[];
  goals: InvestorGoalSummary[];
  insights: InvestorInsightSummary[];
  generated_at: string;
}

// ---------------------------------------------------------------------------
// Portfolio Editing & Instruments
// ---------------------------------------------------------------------------

export interface InstrumentItem {
  id: string;
  isin: string | null;
  scheme_code: string | null;
  symbol: string | null;
  name: string;
  instrument_type: string;
  asset_class: string;
  sub_category: string | null;
  sector: string | null;
  industry: string | null;
  amc_or_issuer: string | null;
  benchmark_name: string | null;
  currency: string;
}

export interface InstrumentSearchResponse {
  items: InstrumentItem[];
  total: number;
}

export interface HoldingInputPayload {
  id?: string;
  instrument_id?: string;
  name?: string;
  scheme_code?: string;
  isin?: string;
  symbol?: string;
  asset_class?: string;
  sub_category?: string;
  sector?: string;
  units: number;
  avg_cost_price?: number;
  current_price: number;
  folio_number?: string;
}

export interface HoldingCreatePayload {
  instrument_id?: string;
  name?: string;
  scheme_code?: string;
  isin?: string;
  symbol?: string;
  asset_class?: string;
  sub_category?: string;
  sector?: string;
  units: number;
  avg_cost_price?: number;
  current_price: number;
  folio_number?: string;
}

export interface HoldingUpdatePayload {
  units?: number;
  avg_cost_price?: number;
  current_price?: number;
  asset_class_override?: string;
  sector_override?: string;
  folio_number?: string;
}

export interface PortfolioBatchUpdatePayload {
  holdings: HoldingInputPayload[];
  cash_balance?: number;
}

export interface PortfolioEditResponse {
  message: string;
  portfolio_id: string;
  snapshot_id: string;
  analysis_run_id: string | null;
  total_invested_value: string;
  total_current_value: string;
  total_unrealised_gain: string;
  cash_balance: string;
  holdings_count: number;
  health_score: string | null;
  summary?: any;
}

// ---------------------------------------------------------------------------
// Model portfolio mapping
// app/schemas/model_portfolio_mapping.py
// ---------------------------------------------------------------------------

/** Minimal model portfolio summary embedded in mapping responses. */
export interface ModelPortfolioSummary {
  id: string;
  name: string;
  risk_category: string;
  description: string | null;
  version: number;
  is_active: boolean;
}

/** The investor attributes used to derive the recommendation. */
export interface MappingReasoningInputs {
  risk_category: string;
  investment_objective: string | null;
  investment_horizon_years: number | null;
  segment: string | null;
}

/**
 * app/schemas/model_portfolio_mapping.py :: MappingRecommendationResponse
 *
 * Returned by GET /investors/{id}/model-portfolio/recommendation.
 * Read-only — never writes to the DB.
 */
export interface MappingRecommendation {
  investor_id: string;
  recommended_model: ModelPortfolioSummary | null;
  reasoning_inputs: MappingReasoningInputs;
  reason_text: string;
  cannot_determine: boolean;
  current_model_portfolio_id: string | null;
  differs_from_current: boolean | null;
}

/**
 * app/schemas/model_portfolio_mapping.py :: AllocationFitLineItem
 *
 * One asset-class row from GET /investors/{id}/model-portfolio/fit.
 * status: "within_band" | "above_band" | "below_band"
 */
export interface AllocationFitLineItem {
  asset_class: string;
  /** Decimal string (e.g. "68.00") */
  current_pct: string;
  min_pct: string;
  target_pct: string;
  max_pct: string;
  /** Signed: positive = above target, negative = below. */
  deviation_from_target_pp: string;
  status: "within_band" | "above_band" | "below_band";
  explanation_text: string;
}

export interface FitSummary {
  status: "within_band" | "needs_review";
  mismatch_count: number;
  within_count: number;
  total_allocations: number;
}

/**
 * app/schemas/model_portfolio_mapping.py :: AllocationFitResponse
 *
 * Returned by GET /investors/{id}/model-portfolio/fit.
 */
export interface AllocationFitResponse {
  investor_id: string;
  model_portfolio: ModelPortfolioSummary;
  portfolio_snapshot_id: string | null;
  fit_summary: FitSummary;
  allocations: AllocationFitLineItem[];
  summary_text: string;

// ---------------------------------------------------------------------------
// Bonus Features
// ---------------------------------------------------------------------------

export interface SimulationMutation {
  holding_id: string;
  delta_units?: number;
  delta_value?: number;
}

export interface SimulationCreate {
  portfolio_id: string;
  mutations: SimulationMutation[];
}

export interface SimulationResponse {
  portfolio_id: string;
  health_score_before: number;
  health_score_after: number;
  health_delta: number;
  probability_before?: number;
  probability_after?: number;
}

export interface FundOverlapPair {
  fund_a_id: string;
  fund_a_name: string;
  fund_b_id: string;
  fund_b_name: string;
  overlap_pct: string;
  shared_holdings_count: number;
}

export interface FundOverlapMatrix {
  portfolio_id: string;
  pairs: FundOverlapPair[];
}

/** app/schemas/portfolio.py :: HoldingResponse */
export interface PortfolioHolding {
  id: string;
  snapshot_id: string;
  instrument_id: string;
  isin: string | null;
  scheme_code: string | null;
  symbol: string | null;
  name: string;
  instrument_type: string;
  asset_class: string;
  sub_category: string | null;
  sector: string | null;
  industry: string | null;
  amc_or_issuer: string | null;
  folio_number: string | null;
  units: string;
  avg_cost_price: string | null;
  current_price: string;
  price_date: string;
  invested_value: string;
  current_value: string;
  unrealised_gain: string;
  absolute_return_pct: string;
  weight_pct: string;
  is_unmapped: boolean;
}
