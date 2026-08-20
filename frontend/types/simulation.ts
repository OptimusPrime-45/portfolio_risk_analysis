import type { ISODateTime, Numeric, UUID } from "./common";
import type { ReportStatus, ReportType } from "./enums";
import type { HealthScoreBreakdown } from "./analysis";
import type { Insight } from "./insight";
import type { MetricSlice } from "./portfolio";

/** One what-if change fed to the pure engine (no persistence unless saved). */
export interface SimulationChange {
  action: "sell" | "buy" | "switch";
  instrument_id?: UUID | null;
  instrument_name?: string | null;
  amount: number;
  target_instrument_id?: UUID | null;
}

/** `POST /api/v1/simulations`. */
export interface SimulationRequest {
  portfolio_id: UUID;
  base_snapshot_id?: UUID | null;
  name?: string | null;
  changes: SimulationChange[];
  save?: boolean;
}

export interface SimulationResult {
  id?: UUID | null;
  portfolio_id: UUID;
  base_snapshot_id: UUID;
  name?: string | null;
  input_changes_json: SimulationChange[];
  resulting_metrics_json: MetricSlice[];
  resulting_insights_json: Insight[];
  health_score_before: Numeric;
  health_score_after: Numeric;
  health_breakdown_before?: HealthScoreBreakdown | null;
  health_breakdown_after?: HealthScoreBreakdown | null;
  insights_resolved?: number;
  insights_added?: number;
  is_saved: boolean;
  created_at?: ISODateTime;
}

/** `POST /api/v1/reports`. */
export interface ReportRequest {
  investor_id?: UUID | null;
  analysis_run_id?: UUID | null;
  batch_run_id?: UUID | null;
  report_type: ReportType;
}

export interface Report {
  id: UUID;
  investor_id?: UUID | null;
  analysis_run_id?: UUID | null;
  report_type: ReportType;
  file_path?: string | null;
  download_url?: string | null;
  status: ReportStatus;
  generated_by?: UUID | null;
  generated_at?: ISODateTime | null;
  file_size_bytes?: number | null;
  error_message?: string | null;
}

export interface ReportListParams {
  investor_id?: UUID;
  report_type?: ReportType;
  page?: number;
  page_size?: number;
}
