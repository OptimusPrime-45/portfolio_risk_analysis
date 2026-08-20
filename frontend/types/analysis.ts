import type { ISODateTime, Money, Numeric, UUID } from "./common";
import type {
  BatchScope,
  BatchStatus,
  RuleCode,
  RunStatus,
  Severity,
  TriggerType,
} from "./enums";
import type { DataQualityFlags, MetricSlice } from "./portfolio";
import type { Insight } from "./insight";

/** One line of the explainable health score (engine `HealthScoreBreakdown`). */
export interface HealthComponent {
  rule_code: RuleCode | string;
  severity: Severity;
  deduction: Numeric;
  label: string;
  insight_id?: UUID | null;
}

export interface HealthScoreBreakdown {
  score: Numeric;
  total_deduction: Numeric;
  components: HealthComponent[];
  formula_version: string;
}

/** `GET /api/v1/analysis-runs/{run_id}`. */
export interface AnalysisRun {
  id: UUID;
  portfolio_id: UUID;
  snapshot_id: UUID;
  investor_id?: UUID | null;
  batch_run_id?: UUID | null;
  triggered_by?: UUID | null;
  trigger_type: TriggerType;
  config_fingerprint: string;
  status: RunStatus;
  started_at?: ISODateTime | null;
  completed_at?: ISODateTime | null;
  duration_ms?: number | null;
  insights_count: number;
  total_amount_at_risk: Money;
  total_opportunity_amount: Money;
  health_score?: Numeric | null;
  health_breakdown?: HealthScoreBreakdown | null;
  data_quality?: DataQualityFlags | null;
  metrics?: MetricSlice[];
  error_message?: string | null;
}

/** `POST /api/v1/portfolios/{id}/analyse` → 202 Accepted. */
export interface AnalyseRequest {
  trigger_type?: TriggerType;
  snapshot_id?: UUID | null;
}

export interface AnalyseResponse {
  analysis_run_id: UUID;
  status: RunStatus;
}

/** One side of `GET /api/v1/analysis-runs/compare` (Demo Scenario 15). */
export interface RunComparisonSide {
  run: AnalysisRun;
  insights_count: number;
  health_score?: Numeric | null;
  counts_by_severity: Partial<Record<Severity, number>>;
  total_amount_at_risk: Money;
}

export interface RunComparisonDelta {
  insight_fingerprint: string;
  rule_code: RuleCode | string;
  title: string;
  change: "added" | "removed" | "severity_changed" | "amount_changed" | "unchanged";
  before?: Pick<Insight, "severity" | "priority_score" | "affected_amount"> | null;
  after?: Pick<Insight, "severity" | "priority_score" | "affected_amount"> | null;
}

/** `GET /api/v1/analysis-runs/compare?before_run_id=&after_run_id=`. */
export interface RunComparison {
  before: RunComparisonSide;
  after: RunComparisonSide;
  deltas: RunComparisonDelta[];
  health_score_delta?: Numeric | null;
  insights_resolved: number;
  insights_added: number;
}

/** `POST /api/v1/batch/analyse`. */
export interface BatchAnalyseRequest {
  scope: BatchScope;
  scope_ref_key?: string | null;
}

export interface BatchTopRule {
  rule_code: RuleCode | string;
  label?: string;
  fired_count: number;
  affected_investors: number;
  total_amount: Money;
}

export interface BatchSummary {
  top_rules: BatchTopRule[];
  total_amount_at_risk: Money;
  total_opportunity_amount: Money;
  total_idle_cash?: Money;
  clients_with_idle_cash?: number;
  clients_breaching_allocation?: number;
  counts_by_severity?: Partial<Record<Severity, number>>;
  [key: string]: unknown;
}

/** `GET /api/v1/batch/{id}`. */
export interface BatchRun {
  id: UUID;
  initiated_by: UUID;
  scope: BatchScope;
  scope_ref_key?: string | null;
  investor_count: number;
  completed_count: number;
  failed_count: number;
  status: BatchStatus;
  summary_json?: BatchSummary | null;
  started_at?: ISODateTime | null;
  completed_at?: ISODateTime | null;
}
