/**
 * TypeScript mirror of `backend/app/core/constants.py`.
 *
 * These are the *values* the API sends over the wire, not the Python member
 * names. Keep this file in lockstep with constants.py — it is the single
 * source of truth for every dropdown, filter and badge in the UI.
 */

export const ROLE = {
  ADVISOR: "advisor",
  ADMIN: "admin",
} as const;
export type Role = (typeof ROLE)[keyof typeof ROLE];
export const ROLES = Object.values(ROLE) as readonly Role[];

export const SEGMENT = {
  MASS: "mass",
  AFFLUENT: "affluent",
  HNI: "HNI",
} as const;
export type Segment = (typeof SEGMENT)[keyof typeof SEGMENT];
export const SEGMENTS = Object.values(SEGMENT) as readonly Segment[];

export const RISK_CATEGORY = {
  CONSERVATIVE: "conservative",
  MODERATE: "moderate",
  AGGRESSIVE: "aggressive",
} as const;
export type RiskCategory = (typeof RISK_CATEGORY)[keyof typeof RISK_CATEGORY];
export const RISK_CATEGORIES = Object.values(RISK_CATEGORY) as readonly RiskCategory[];

export const AGE_BAND = {
  UNDER_30: "<30",
  B30_45: "30-45",
  B45_60: "45-60",
  OVER_60: "60+",
} as const;
export type AgeBand = (typeof AGE_BAND)[keyof typeof AGE_BAND];
export const AGE_BANDS = Object.values(AGE_BAND) as readonly AgeBand[];

export const INVESTMENT_OBJECTIVE = {
  GROWTH: "growth",
  INCOME: "income",
  PRESERVATION: "preservation",
  TAX_SAVING: "tax_saving",
} as const;
export type InvestmentObjective =
  (typeof INVESTMENT_OBJECTIVE)[keyof typeof INVESTMENT_OBJECTIVE];
export const INVESTMENT_OBJECTIVES = Object.values(
  INVESTMENT_OBJECTIVE,
) as readonly InvestmentObjective[];

export const KYC_STATUS = {
  PENDING: "pending",
  VERIFIED: "verified",
  REJECTED: "rejected",
} as const;
export type KycStatus = (typeof KYC_STATUS)[keyof typeof KYC_STATUS];
export const KYC_STATUSES = Object.values(KYC_STATUS) as readonly KycStatus[];

export const ASSET_CLASS = {
  EQUITY: "equity",
  DEBT: "debt",
  HYBRID: "hybrid",
  CASH: "cash",
  COMMODITY: "commodity",
  ALTERNATE: "alternate",
  UNCLASSIFIED: "unclassified",
} as const;
export type AssetClass = (typeof ASSET_CLASS)[keyof typeof ASSET_CLASS];
export const ASSET_CLASSES = Object.values(ASSET_CLASS) as readonly AssetClass[];

export const INSTRUMENT_TYPE = {
  EQUITY: "equity",
  MUTUAL_FUND: "mutual_fund",
  ETF: "etf",
  BOND: "bond",
  FD: "fd",
  CASH: "cash",
} as const;
export type InstrumentType = (typeof INSTRUMENT_TYPE)[keyof typeof INSTRUMENT_TYPE];
export const INSTRUMENT_TYPES = Object.values(INSTRUMENT_TYPE) as readonly InstrumentType[];

export const PORTFOLIO_SOURCE = {
  CAS_UPLOAD: "cas_upload",
  MANUAL: "manual",
  API: "api",
  SEED: "seed",
} as const;
export type PortfolioSource = (typeof PORTFOLIO_SOURCE)[keyof typeof PORTFOLIO_SOURCE];

export const TXN_TYPE = {
  BUY: "buy",
  SELL: "sell",
  SIP: "sip",
  DIVIDEND: "dividend",
  SWITCH_IN: "switch_in",
  SWITCH_OUT: "switch_out",
  REDEMPTION: "redemption",
} as const;
export type TxnType = (typeof TXN_TYPE)[keyof typeof TXN_TYPE];

export const FILE_TYPE = {
  CSV: "csv",
  JSON: "json",
  XLSX: "xlsx",
} as const;
export type FileType = (typeof FILE_TYPE)[keyof typeof FILE_TYPE];

export const INGESTION_STATUS = {
  PENDING: "pending",
  VALIDATING: "validating",
  SUCCESS: "success",
  PARTIAL: "partial",
  FAILED: "failed",
} as const;
export type IngestionStatus = (typeof INGESTION_STATUS)[keyof typeof INGESTION_STATUS];

export const RULE_CODE = {
  SINGLE_STOCK_CONCENTRATION: "SINGLE_STOCK_CONCENTRATION",
  SECTOR_CONCENTRATION: "SECTOR_CONCENTRATION",
  ASSET_ALLOCATION_MISMATCH: "ASSET_ALLOCATION_MISMATCH",
  IDLE_CASH: "IDLE_CASH",
  RISK_PROFILE_MISMATCH: "RISK_PROFILE_MISMATCH",
  LOW_DIVERSIFICATION: "LOW_DIVERSIFICATION",
  AMC_CONCENTRATION: "AMC_CONCENTRATION",
  FUND_OVERLAP: "FUND_OVERLAP",
  UNDERPERFORMING_HOLDING: "UNDERPERFORMING_HOLDING",
  SMALL_HOLDING_CLUTTER: "SMALL_HOLDING_CLUTTER",
} as const;
export type RuleCode = (typeof RULE_CODE)[keyof typeof RULE_CODE];
export const RULE_CODES = Object.values(RULE_CODE) as readonly RuleCode[];

/** The five rules on the MVP critical path (README section 7.2). */
export const MVP_RULE_CODES = [
  RULE_CODE.SINGLE_STOCK_CONCENTRATION,
  RULE_CODE.SECTOR_CONCENTRATION,
  RULE_CODE.ASSET_ALLOCATION_MISMATCH,
  RULE_CODE.IDLE_CASH,
  RULE_CODE.RISK_PROFILE_MISMATCH,
] as const satisfies readonly RuleCode[];

export const INSIGHT_TYPE = {
  RISK: "risk",
  OPPORTUNITY: "opportunity",
} as const;
export type InsightType = (typeof INSIGHT_TYPE)[keyof typeof INSIGHT_TYPE];
export const INSIGHT_TYPES = Object.values(INSIGHT_TYPE) as readonly InsightType[];

export const DIMENSION = {
  INSTRUMENT: "instrument",
  SECTOR: "sector",
  ASSET_CLASS: "asset_class",
  CASH: "cash",
  PORTFOLIO: "portfolio",
  FUND_PAIR: "fund_pair",
} as const;
export type Dimension = (typeof DIMENSION)[keyof typeof DIMENSION];
export const DIMENSIONS = Object.values(DIMENSION) as readonly Dimension[];

export const SCOPE_TYPE = {
  GLOBAL: "global",
  RISK_CATEGORY: "risk_category",
  SEGMENT: "segment",
  ADVISOR: "advisor",
  INVESTOR: "investor",
} as const;
export type ScopeType = (typeof SCOPE_TYPE)[keyof typeof SCOPE_TYPE];

/** Config resolver precedence, least → most specific. Later entries win. */
export const SCOPE_PRECEDENCE = [
  SCOPE_TYPE.GLOBAL,
  SCOPE_TYPE.RISK_CATEGORY,
  SCOPE_TYPE.SEGMENT,
  SCOPE_TYPE.ADVISOR,
  SCOPE_TYPE.INVESTOR,
] as const satisfies readonly ScopeType[];

export const OPERATOR = {
  GT: ">",
  LT: "<",
  OUTSIDE_BAND: "outside_band",
} as const;
export type Operator = (typeof OPERATOR)[keyof typeof OPERATOR];

export const OBSERVED_UNIT = {
  PCT: "pct",
  AMOUNT: "amount",
  COUNT: "count",
  RATIO: "ratio",
} as const;
export type ObservedUnit = (typeof OBSERVED_UNIT)[keyof typeof OBSERVED_UNIT];

export const METRIC_DIMENSION = {
  ASSET_CLASS: "asset_class",
  SECTOR: "sector",
  INSTRUMENT: "instrument",
  SUB_CATEGORY: "sub_category",
  AMC: "amc",
} as const;
export type MetricDimension = (typeof METRIC_DIMENSION)[keyof typeof METRIC_DIMENSION];
export const METRIC_DIMENSIONS = Object.values(
  METRIC_DIMENSION,
) as readonly MetricDimension[];

export const SEVERITY = {
  LOW: "low",
  MEDIUM: "medium",
  HIGH: "high",
  CRITICAL: "critical",
} as const;
export type Severity = (typeof SEVERITY)[keyof typeof SEVERITY];
export const SEVERITIES = Object.values(SEVERITY) as readonly Severity[];

/** Higher rank sorts first in the action queue. */
export const SEVERITY_RANK: Record<Severity, number> = {
  low: 1,
  medium: 2,
  high: 3,
  critical: 4,
};

export const RUN_STATUS = {
  QUEUED: "queued",
  RUNNING: "running",
  SUCCESS: "success",
  FAILED: "failed",
} as const;
export type RunStatus = (typeof RUN_STATUS)[keyof typeof RUN_STATUS];

export const BATCH_STATUS = {
  QUEUED: "queued",
  RUNNING: "running",
  SUCCESS: "success",
  PARTIAL: "partial",
  FAILED: "failed",
} as const;
export type BatchStatus = (typeof BATCH_STATUS)[keyof typeof BATCH_STATUS];

export const TRIGGER_TYPE = {
  MANUAL: "manual",
  INGESTION: "ingestion",
  CONFIG_CHANGE: "config_change",
  BATCH: "batch",
  SIMULATION: "simulation",
} as const;
export type TriggerType = (typeof TRIGGER_TYPE)[keyof typeof TRIGGER_TYPE];

export const INSIGHT_STATUS = {
  OPEN: "open",
  ACKNOWLEDGED: "acknowledged",
  SNOOZED: "snoozed",
  DISMISSED: "dismissed",
  RESOLVED: "resolved",
  SUPERSEDED: "superseded",
} as const;
export type InsightStatus = (typeof INSIGHT_STATUS)[keyof typeof INSIGHT_STATUS];
export const INSIGHT_STATUSES = Object.values(INSIGHT_STATUS) as readonly InsightStatus[];

/** Statuses whose advisor decision survives a re-run. */
export const CARRY_FORWARD_STATUSES = [
  INSIGHT_STATUS.ACKNOWLEDGED,
  INSIGHT_STATUS.SNOOZED,
  INSIGHT_STATUS.DISMISSED,
] as const satisfies readonly InsightStatus[];

export const ACTION_TYPE = {
  ACKNOWLEDGE: "acknowledge",
  SNOOZE: "snooze",
  DISMISS: "dismiss",
  MARK_DISCUSSED: "mark_discussed",
  REOPEN: "reopen",
} as const;
export type ActionType = (typeof ACTION_TYPE)[keyof typeof ACTION_TYPE];
export const ACTION_TYPES = Object.values(ACTION_TYPE) as readonly ActionType[];

export const BATCH_SCOPE = {
  MY_BOOK: "my_book",
  FIRM: "firm",
  SEGMENT: "segment",
} as const;
export type BatchScope = (typeof BATCH_SCOPE)[keyof typeof BATCH_SCOPE];

export const REPORT_TYPE = {
  CLIENT_SUMMARY: "client_summary",
  ADVISOR_ACTION_PACK: "advisor_action_pack",
  BATCH_ROLLUP: "batch_rollup",
} as const;
export type ReportType = (typeof REPORT_TYPE)[keyof typeof REPORT_TYPE];

export const REPORT_STATUS = {
  GENERATING: "generating",
  READY: "ready",
  FAILED: "failed",
} as const;
export type ReportStatus = (typeof REPORT_STATUS)[keyof typeof REPORT_STATUS];

export const AUDIT_ACTION = {
  RULE_CONFIG_UPDATED: "RULE_CONFIG_UPDATED",
  RULE_DEFINITION_CREATED: "RULE_DEFINITION_CREATED",
  RULE_DEFINITION_UPDATED: "RULE_DEFINITION_UPDATED",
  MODEL_PORTFOLIO_UPDATED: "MODEL_PORTFOLIO_UPDATED",
  SCORING_SETTINGS_UPDATED: "SCORING_SETTINGS_UPDATED",
  SEVERITY_BANDS_UPDATED: "SEVERITY_BANDS_UPDATED",
  USER_CREATED: "USER_CREATED",
  USER_UPDATED: "USER_UPDATED",
  INVESTOR_ASSIGNED: "INVESTOR_ASSIGNED",
  INSIGHT_ACKNOWLEDGED: "INSIGHT_ACKNOWLEDGED",
  INSIGHT_DISMISSED: "INSIGHT_DISMISSED",
  INSIGHT_SNOOZED: "INSIGHT_SNOOZED",
  INSIGHT_REOPENED: "INSIGHT_REOPENED",
  INSIGHT_MARKED_DISCUSSED: "INSIGHT_MARKED_DISCUSSED",
  ANALYSIS_TRIGGERED: "ANALYSIS_TRIGGERED",
  INGESTION_COMPLETED: "INGESTION_COMPLETED",
} as const;
export type AuditAction = (typeof AUDIT_ACTION)[keyof typeof AUDIT_ACTION];

/**
 * Product-framing guardrail (README section 17). Rendered on every insight
 * surface via `<Disclaimer />`. Kept verbatim in sync with
 * `backend/app/core/constants.py::DISCLAIMER`.
 */
export const DISCLAIMER =
  "Rule-based analysis for advisor discussion. Not investment advice; " +
  "no forecast of returns is implied.";

/** Prices older than this many days raise a staleness warning. */
export const STALE_PRICE_DAYS = 7;
