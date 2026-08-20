import type { ISODate, ISODateTime, Money, Numeric, Timestamped, UUID } from "./common";
import type {
  AgeBand,
  InvestmentObjective,
  KycStatus,
  RiskCategory,
  Segment,
} from "./enums";

/** `GET /api/v1/investors/{id}` — the investor profile row. */
export interface Investor extends Timestamped {
  id: UUID;
  advisor_id: UUID;
  client_code: string;
  full_name: string;
  email?: string | null;
  phone?: string | null;
  age_band?: AgeBand | null;
  risk_category: RiskCategory;
  investment_objective?: InvestmentObjective | null;
  segment: Segment;
  model_portfolio_id?: UUID | null;
  investment_horizon_years?: number | null;
  kyc_status?: KycStatus | null;
  is_active: boolean;
}

/**
 * The client-list row: investor plus the latest-run rollup the list screen
 * shows as chips (health, open insights, AUM, last analysed).
 */
export interface InvestorSummary extends Investor {
  advisor_name?: string | null;
  total_current_value?: Money | null;
  total_invested_value?: Money | null;
  total_unrealised_gain?: Money | null;
  health_score?: Numeric | null;
  open_insight_count?: number | null;
  critical_insight_count?: number | null;
  high_insight_count?: number | null;
  total_amount_at_risk?: Money | null;
  total_opportunity_amount?: Money | null;
  last_analysed_at?: ISODateTime | null;
  latest_snapshot_date?: ISODate | null;
  latest_analysis_run_id?: UUID | null;
  primary_portfolio_id?: UUID | null;
}

export interface InvestorCreateRequest {
  client_code: string;
  full_name: string;
  risk_category: RiskCategory;
  segment: Segment;
  email?: string | null;
  phone?: string | null;
  age_band?: AgeBand | null;
  investment_objective?: InvestmentObjective | null;
  investment_horizon_years?: number | null;
  advisor_id?: UUID | null;
  model_portfolio_id?: UUID | null;
}

export type InvestorUpdateRequest = Partial<InvestorCreateRequest> & {
  is_active?: boolean;
  kyc_status?: KycStatus | null;
};

export interface InvestorListParams {
  q?: string;
  segment?: Segment;
  risk_category?: RiskCategory;
  advisor_id?: UUID;
  is_active?: boolean;
  page?: number;
  page_size?: number;
}
