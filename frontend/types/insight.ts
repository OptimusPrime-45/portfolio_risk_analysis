import type {
  ISODateTime,
  Money,
  Numeric,
  Pct,
  Timestamped,
  UUID,
} from "./common";
import type {
  ActionType,
  Dimension,
  InsightStatus,
  InsightType,
  ObservedUnit,
  Operator,
  RuleCode,
  Severity,
} from "./enums";

/** One holding that drives an insight (engine `ContributingHolding`). */
export interface ContributingHolding {
  holding_id?: UUID;
  name: string;
  value: Money;
  weight: Pct;
  /** Some payloads spell it `weight_pct`; readers should fall back. */
  weight_pct?: Pct;
}

/**
 * The exact `evidence_json` payload an insight carries (README section 7.4).
 * This is what the "Why this fired" panel renders — every field is traceable.
 */
export interface InsightEvidence {
  rule_code: RuleCode | string;
  dimension: Dimension | string;
  dimension_value: string;
  observed: {
    value: Numeric;
    unit: ObservedUnit | string;
    amount?: Money;
  };
  threshold: {
    value: Numeric;
    unit: ObservedUnit | string;
    operator: Operator | string;
    source_scope: string;
    config_version: number;
  };
  breach: {
    magnitude_pp?: Numeric;
    excess_amount?: Money;
    [key: string]: unknown;
  };
  contributing_holdings: ContributingHolding[];
  why: string;
  computed_at: ISODateTime;
  config_fingerprint: string;
  /** Rule-specific extras merged in by the rule (band edges, HHI, ...). */
  [key: string]: unknown;
}

/** `GET /api/v1/insights` row / `GET /api/v1/insights/{id}`. */
export interface Insight extends Timestamped {
  id: UUID;
  analysis_run_id: UUID;
  investor_id: UUID;
  rule_definition_id?: UUID | null;
  rule_config_id?: UUID | null;
  rule_code: RuleCode | string;
  insight_fingerprint: string;
  insight_type: InsightType;
  title: string;
  dimension: Dimension;
  dimension_value: string;
  observed_value: Numeric;
  observed_unit: ObservedUnit;
  observed_amount?: Money | null;
  threshold_value: Numeric;
  threshold_operator: Operator;
  threshold_source_scope: string;
  breach_magnitude: Numeric;
  affected_amount: Money;
  priority_score: Numeric;
  severity: Severity;
  explanation_text: string;
  suggested_action: string;
  evidence_json: InsightEvidence;
  status: InsightStatus;
  snoozed_until?: ISODateTime | null;
  /** Denormalised for the cross-client action queue. */
  investor_name?: string | null;
  investor_client_code?: string | null;
  portfolio_id?: UUID | null;
}

export interface InsightHolding {
  id: UUID;
  insight_id: UUID;
  holding_id: UUID;
  name?: string;
  contribution_amount: Money;
  contribution_weight_pct: Pct;
}

export interface InsightAction {
  id: UUID;
  insight_id: UUID;
  advisor_id: UUID;
  advisor_name?: string | null;
  action_type: ActionType;
  note?: string | null;
  snooze_until?: ISODateTime | null;
  created_at: ISODateTime;
}

/** `POST /api/v1/insights/{id}/actions`. */
export interface InsightActionRequest {
  action_type: ActionType;
  note?: string | null;
  snooze_until?: ISODateTime | null;
}

/** `GET /api/v1/insights` query string. */
export interface InsightListParams {
  investor_id?: UUID;
  analysis_run_id?: UUID;
  portfolio_id?: UUID;
  severity?: Severity | Severity[];
  insight_type?: InsightType;
  status?: InsightStatus | InsightStatus[];
  rule_code?: RuleCode | RuleCode[];
  min_amount?: number;
  page?: number;
  page_size?: number;
}

export interface InsightListResponse {
  items: Insight[];
  total: number;
  page?: number;
  page_size?: number;
  counts_by_severity?: Partial<Record<Severity, number>>;
  total_amount_at_risk?: Money;
  total_opportunity_amount?: Money;
}

/** One investor's block in the cross-client action queue. */
export interface ActionQueueGroup {
  investor_id: UUID;
  investor_name: string;
  client_code?: string | null;
  portfolio_id?: UUID | null;
  health_score?: Numeric | null;
  open_insight_count: number;
  top_severity: Severity;
  total_affected_amount: Money;
  insights: Insight[];
}

/** `GET /api/v1/action-queue`. */
export interface ActionQueueResponse {
  groups: ActionQueueGroup[];
  total_insights: number;
  total_amount_at_risk: Money;
  total_opportunity_amount: Money;
  counts_by_severity?: Partial<Record<Severity, number>>;
  generated_at?: ISODateTime;
}

export interface ActionQueueParams {
  severity?: Severity | Severity[];
  insight_type?: InsightType;
  status?: InsightStatus | InsightStatus[];
  limit?: number;
}
