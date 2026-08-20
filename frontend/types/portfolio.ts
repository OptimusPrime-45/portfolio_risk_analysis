import type {
  ISODate,
  ISODateTime,
  Money,
  Numeric,
  Pct,
  Timestamped,
  UUID,
} from "./common";
import type {
  AssetClass,
  FileType,
  IngestionStatus,
  InstrumentType,
  MetricDimension,
  PortfolioSource,
  TxnType,
} from "./enums";

export interface Portfolio extends Timestamped {
  id: UUID;
  investor_id: UUID;
  name: string;
  base_currency: string;
  source: PortfolioSource;
  is_primary: boolean;
}

/** Immutable point-in-time state. Insights always point at one snapshot. */
export interface PortfolioSnapshot {
  id: UUID;
  portfolio_id: UUID;
  ingestion_job_id?: UUID | null;
  as_of_date: ISODate;
  total_invested_value: Money;
  total_current_value: Money;
  total_unrealised_gain: Money;
  cash_balance: Money;
  holdings_count: number;
  is_latest: boolean;
  created_at?: ISODateTime;
}

/** Instrument master slice (mirrors engine `InstrumentRef`). */
export interface InstrumentRef {
  id: UUID;
  name: string;
  instrument_type: InstrumentType;
  asset_class: AssetClass;
  isin?: string | null;
  scheme_code?: string | null;
  symbol?: string | null;
  sub_category?: string | null;
  sector?: string | null;
  industry?: string | null;
  amc_or_issuer?: string | null;
  benchmark_name?: string | null;
  currency?: string | null;
  is_unmapped?: boolean;
  is_active?: boolean;
}

/** One normalised holding row (mirrors engine `HoldingRow`). */
export interface Holding {
  id: UUID;
  snapshot_id?: UUID;
  instrument: InstrumentRef;
  folio_number?: string | null;
  units: Numeric;
  avg_cost_price?: Numeric | null;
  current_price: Numeric;
  price_date?: ISODate | null;
  invested_value: Money;
  current_value: Money;
  unrealised_gain: Money;
  absolute_return_pct: Pct;
  weight_pct: Pct;
  asset_class_override?: string | null;
  sector_override?: string | null;
  holding_since?: ISODate | null;
  /** Resolved taxonomy after overrides — what the UI should group on. */
  asset_class?: string;
  sector?: string;
  amc?: string;
  sub_category?: string;
}

export interface Transaction {
  id: UUID;
  portfolio_id: UUID;
  instrument_id: UUID;
  txn_type: TxnType;
  txn_date: ISODate;
  units: Numeric;
  price: Numeric;
  amount: Money;
}

export interface FundConstituent {
  fund_instrument_id: UUID;
  underlying_instrument_id?: UUID | null;
  underlying_name: string;
  underlying_isin?: string | null;
  sector?: string | null;
  weight_pct: Pct;
  as_of_date?: ISODate;
}

/** One aggregated dimension row (mirrors engine `MetricSlice`). */
export interface MetricSlice {
  dimension_type: MetricDimension | string;
  dimension_value: string;
  invested_value: Money;
  current_value: Money;
  weight_pct: Pct;
  holdings_count: number;
}

/** README section 17 guardrails, surfaced as banners/chips on the summary. */
export interface DataQualityFlags {
  unmapped_instrument_count: number;
  missing_cost_basis_count: number;
  stale_price_count: number;
  duplicate_rows_aggregated: number;
  zero_value_portfolio: boolean;
}

/** `GET /api/v1/portfolios/{id}/summary`. */
export interface PortfolioSummary {
  portfolio: Portfolio;
  snapshot: PortfolioSnapshot;
  investor_id: UUID;
  total_invested_value: Money;
  total_current_value: Money;
  total_unrealised_gain: Money;
  absolute_return_pct: Pct;
  cash_balance: Money;
  holdings_count: number;
  /** dimension_type -> slices, e.g. `by_dimension.asset_class`. */
  by_dimension: Partial<Record<MetricDimension, MetricSlice[]>>;
  top_holdings?: Holding[];
  data_quality?: DataQualityFlags | null;
  latest_analysis_run_id?: UUID | null;
  health_score?: Numeric | null;
}

export interface HoldingsResponse {
  items: Holding[];
  total: number;
  snapshot_id: UUID;
}

/** Row-level validation error from the ingestion parser. */
export interface IngestionRowError {
  row_number: number;
  column?: string | null;
  value?: unknown;
  message: string;
  code?: string | null;
}

/** `GET /api/v1/ingestion/{job_id}`. */
export interface IngestionJob extends Timestamped {
  id: UUID;
  uploaded_by: UUID;
  investor_id?: UUID | null;
  file_name: string;
  file_type: FileType;
  storage_path?: string | null;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  status: IngestionStatus;
  error_report_json?: { errors?: IngestionRowError[]; [key: string]: unknown } | null;
  snapshot_id?: UUID | null;
  portfolio_id?: UUID | null;
}

/** Fund overlap matrix cell (`GET /api/v1/portfolios/{id}/overlap`). */
export interface OverlapResult {
  id?: UUID;
  analysis_run_id?: UUID;
  fund_a_instrument_id: UUID;
  fund_b_instrument_id: UUID;
  fund_a_name?: string;
  fund_b_name?: string;
  overlap_pct: Pct;
  common_holdings_count: number;
  overlapping_amount: Money;
  details_json?: {
    common?: { name: string; weight_a: Numeric; weight_b: Numeric }[];
    [key: string]: unknown;
  } | null;
}

export interface OverlapMatrixResponse {
  funds: { instrument_id: UUID; name: string; current_value: Money }[];
  pairs: OverlapResult[];
}
