/**
 * Typed API client.
 *
 * ARCHITECTURE NOTE - this calls FastAPI DIRECTLY. There is no BFF proxy and no
 * httpOnly cookie, which is a deliberate, recorded deviation from Readme S5
 * taken for time (see the architecture doc). The consequence is real and worth
 * being honest about: the access token lives in browser-accessible storage, so
 * any XSS on this origin can read it. Acceptable for a demo against seeded
 * data; NOT acceptable against real client portfolios. Restoring the BFF is the
 * first security task after the deadline.
 *
 * Everything here is client-side. No server components touch this module.
 */

import type {
  AdminRuleConfig,
  AdminRuleConfigCreate,
  AdminRuleCreate,
  AdminRuleDefinition,
  AdminUserCreate,
  AdminUserListItem,
  AnalysisRunDetail,
  ActionQueueItem,
  AllocationFitResponse,
  AssumptionSet,
  AssumptionSetCreate,
  AuditLogEntry,
  BatchRun,
  Goal,
  HoldingCreatePayload,
  HoldingUpdatePayload,
  IngestionJobResponse,
  IngestionUploadResponse,
  Insight,
  InstrumentItem,
  InstrumentSearchResponse,
  Investor,
  InvestorDashboardResponse,
  LoginResponse,
  MappingRecommendation,
  ModelPortfolio,
  ModelPortfolioUpdate,
  PortfolioBatchUpdatePayload,
  PortfolioEditResponse,
  PreviewImpactRequest,
  PreviewImpactResponse,
  ScoringConfigResponse,
  ScoringConfigUpdate,
  TriageQueue,
  User,
  SimulationCreate,
  SimulationResponse,
  FundOverlapMatrix,
  PortfolioHolding,
} from "./types";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000/api/v1";

const TOKEN_KEY = "wt.access_token";
const USER_KEY = "wt.user";

/** Raised for any non-2xx response, carrying the status so callers can branch. */
export class ApiError extends Error {
  readonly status: number;
  readonly detail: unknown;

  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
  }

  get isUnauthorised(): boolean {
    return this.status === 401;
  }

  get isForbidden(): boolean {
    return this.status === 403;
  }
}

// ---------------------------------------------------------------------------
// Token storage
// ---------------------------------------------------------------------------

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(TOKEN_KEY);
}

export function setSession(token: string, user: User): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(TOKEN_KEY, token);
  window.localStorage.setItem(USER_KEY, JSON.stringify(user));
}

export function getStoredUser(): User | null {
  if (typeof window === "undefined") return null;
  const raw = window.localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function clearSession(): void {
  if (typeof window === "undefined") return;
  window.localStorage.removeItem(TOKEN_KEY);
  window.localStorage.removeItem(USER_KEY);
}

// ---------------------------------------------------------------------------
// Core request
// ---------------------------------------------------------------------------

interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  anonymous?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, anonymous = false } = options;

  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (!anonymous) {
    const token = getToken();
    if (token) headers.Authorization = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch (cause) {
    throw new ApiError(
      0,
      `Cannot reach the API at ${API_BASE_URL}. Is the backend running?`,
      cause,
    );
  }

  if (response.status === 204) return undefined as T;

  const text = await response.text();
  const payload = text ? safeJsonParse(text) : null;

  if (!response.ok) {
    if (response.status === 401 && typeof window !== "undefined" && !path.startsWith("/auth/")) {
      clearSession();
      if (window.location.pathname !== "/login") {
        window.location.href = "/login";
      }
    }
    throw new ApiError(
      response.status,
      extractDetail(payload) ?? `Request failed (${response.status})`,
      payload,
    );
  }

  return payload as T;
}

/** Multipart form data upload */
async function uploadFile<T>(path: string, formData: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers,
      body: formData,
    });
  } catch (cause) {
    throw new ApiError(
      0,
      `Cannot reach the API at ${API_BASE_URL}. Is the backend running?`,
      cause,
    );
  }

  const text = await response.text();
  const payload = text ? safeJsonParse(text) : null;

  if (!response.ok) {
    throw new ApiError(
      response.status,
      extractDetail(payload) ?? `Upload failed (${response.status})`,
      payload,
    );
  }

  return payload as T;
}

function safeJsonParse(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

/** FastAPI returns {detail: string} or {detail: [{msg, loc}]} for validation errors. */
function extractDetail(payload: unknown): string | null {
  if (!payload || typeof payload !== "object") return null;
  const detail = (payload as { detail?: unknown }).detail;

  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) =>
        item && typeof item === "object" && "msg" in item
          ? String((item as { msg: unknown }).msg)
          : null,
      )
      .filter(Boolean);
    if (messages.length) return messages.join("; ");
  }
  return null;
}

// ---------------------------------------------------------------------------
// Endpoints
// ---------------------------------------------------------------------------

export const api = {
  // ---------------- Bonus Features ----------------
  runSimulation(payload: SimulationCreate): Promise<SimulationResponse> {
    return request<SimulationResponse>("/simulations", {
      method: "POST",
      body: payload,
    });
  },

  fundOverlap(portfolioId: string): Promise<FundOverlapMatrix> {
    return request<FundOverlapMatrix>(`/portfolios/${portfolioId}/overlap`);
  },

  getPortfolioHoldings(portfolioId: string): Promise<PortfolioHolding[]> {
    return request<PortfolioHolding[]>(`/portfolios/${portfolioId}/holdings`);
  },

  // ---------------- Authentication ----------------
  async login(email: string, password: string): Promise<LoginResponse> {
    const result = await request<LoginResponse>("/auth/login", {
      method: "POST",
      body: { email, password },
      anonymous: true,
    });
    setSession(result.access_token, result.user);
    return result;
  },

  logout(): void {
    clearSession();
  },

  me(): Promise<User> {
    return request<User>("/auth/me");
  },

  // ---------------- Advisor & Queue Endpoints ----------------
  triageQueue(limit = 100): Promise<TriageQueue> {
    return request<TriageQueue>(`/triage-queue?limit=${limit}`);
  },

  actionQueue(limit = 50): Promise<ActionQueueItem[]> {
    return request<ActionQueueItem[]>(`/action-queue?limit=${limit}`);
  },

  insights(investorId: string, limit = 50): Promise<Insight[]> {
    return request<Insight[]>(
      `/insights?investor_id=${investorId}&status=open&limit=${limit}`,
    );
  },

  investors(): Promise<Investor[]> {
    return request<Investor[]>("/investors");
  },

  createInvestor(payload: {
    client_code: string;
    full_name: string;
    email?: string;
    phone?: string;
    age_band: string;
    risk_category: string;
    investment_objective?: string;
    segment: string;
    investment_horizon_years?: number;
    kyc_status?: string;
    advisor_id?: string;
    password?: string;
  }): Promise<Investor> {
    return request<Investor>("/investors", {
      method: "POST",
      body: payload,
    });
  },

  investorDetail(investorId: string): Promise<Investor> {
    return request<Investor>(`/investors/${investorId}`);
  },

  investorDashboard(investorId?: string): Promise<InvestorDashboardResponse> {
    const qs = investorId ? `?investor_id=${encodeURIComponent(investorId)}` : "";
    return request<InvestorDashboardResponse>(`/investor/dashboard${qs}`);
  },

  goals(investorId: string): Promise<{ items: Goal[]; total: number }> {
    return request<{ items: Goal[]; total: number }>(`/investors/${investorId}/goals`);
  },

  analysisRun(runId: string): Promise<AnalysisRunDetail> {
    return request<AnalysisRunDetail>(`/analysis/runs/${runId}`);
  },

  analysePortfolio(portfolioId: string): Promise<{ status: string; run_id: string }> {
    return request<{ status: string; run_id: string }>(`/portfolios/${portfolioId}/analyse`, {
      method: "POST",
    });
  },

  // ---------------- CAS Ingestion ----------------
  uploadCas(investorId: string, file: File): Promise<IngestionUploadResponse> {
    const formData = new FormData();
    formData.append("file", file);
    return uploadFile<IngestionUploadResponse>(
      `/investors/${investorId}/portfolios/upload`,
      formData,
    );
  },

  ingestionReport(jobId: string): Promise<IngestionJobResponse> {
    return request<IngestionJobResponse>(`/ingestion/${jobId}`);
  },

  // ---------------- Batch Analysis ----------------
  runBatchAnalysis(scope: "my_book" | "firm" = "my_book"): Promise<BatchRun> {
    return request<BatchRun>("/batch/analyse", { method: "POST", body: { scope } });
  },

  // ---------------- Admin: Rules Management ----------------
  async adminRules(): Promise<AdminRuleDefinition[]> {
    const res = await request<{ items: AdminRuleDefinition[]; total: number } | AdminRuleDefinition[]>("/admin/rules");
    return Array.isArray(res) ? res : (res?.items ?? []);
  },

  createAdminRule(payload: AdminRuleCreate): Promise<AdminRuleDefinition> {
    return request<AdminRuleDefinition>("/admin/rules", {
      method: "POST",
      body: payload,
    });
  },

  async adminRuleConfigs(code: string): Promise<AdminRuleConfig[]> {
    const res = await request<{ items: AdminRuleConfig[]; total: number } | AdminRuleConfig[]>(`/admin/rules/${code}/configs`);
    return Array.isArray(res) ? res : (res?.items ?? []);
  },

  saveAdminRuleConfig(code: string, payload: AdminRuleConfigCreate): Promise<AdminRuleConfig> {
    return request<AdminRuleConfig>(`/admin/rules/${code}/configs`, {
      method: "PUT",
      body: payload,
    });
  },

  previewRuleImpact(code: string, payload: PreviewImpactRequest): Promise<PreviewImpactResponse> {
    return request<PreviewImpactResponse>(`/admin/rules/${code}/preview-impact`, {
      method: "POST",
      body: payload,
    });
  },

  // ---------------- Admin: Model Portfolios ----------------
  adminModelPortfolios(): Promise<ModelPortfolio[]> {
    return request<ModelPortfolio[]>("/admin/model-portfolios");
  },

  saveModelPortfolio(payload: ModelPortfolioUpdate): Promise<ModelPortfolio> {
    return request<ModelPortfolio>("/admin/model-portfolios", {
      method: "PUT",
      body: payload,
    });
  },

  // ---------------- Admin: Scoring & Severity Bands ----------------
  adminScoring(): Promise<ScoringConfigResponse> {
    return request<ScoringConfigResponse>("/admin/scoring");
  },

  saveAdminScoring(payload: ScoringConfigUpdate): Promise<ScoringConfigResponse> {
    return request<ScoringConfigResponse>("/admin/scoring", {
      method: "PUT",
      body: payload,
    });
  },

  // ---------------- Admin: Assumptions ----------------
  assumptionSets(): Promise<{ items: AssumptionSet[]; total: number }> {
    return request<{ items: AssumptionSet[]; total: number }>("/admin/assumptions");
  },

  activeAssumptionSet(): Promise<AssumptionSet> {
    return request<AssumptionSet>("/admin/assumptions/active");
  },

  saveAssumptionSet(payload: AssumptionSetCreate): Promise<AssumptionSet> {
    return request<AssumptionSet>("/admin/assumptions", { method: "PUT", body: payload });
  },

  // ---------------- Admin: Users ----------------
  adminUsers(): Promise<AdminUserListItem[]> {
    return request<AdminUserListItem[]>("/admin/users");
  },

  createAdminUser(payload: AdminUserCreate): Promise<AdminUserListItem> {
    const body = {
      ...payload,
      reassign_investor_ids: payload.reassign_investor_ids ?? payload.assigned_investor_ids ?? [],
    };
    return request<AdminUserListItem>("/admin/users", {
      method: "POST",
      body,
    });
  },

  // ---------------- Admin: Audit Logs ----------------
  assumptionAuditLog(limit = 20): Promise<{ items: AuditLogEntry[]; total: number }> {
    return request<{ items: AuditLogEntry[]; total: number }>(
      `/admin/audit-logs?entity_type=assumption_set&limit=${limit}`,
    );
  },

  adminAuditLogs(params?: {
    entity_type?: string;
    actor_user_id?: string;
    limit?: number;
    offset?: number;
  }): Promise<{ items: AuditLogEntry[]; total: number }> {
    const q = new URLSearchParams();
    if (params?.entity_type) q.append("entity_type", params.entity_type);
    if (params?.actor_user_id) q.append("actor_user_id", params.actor_user_id);
    if (params?.limit) q.append("limit", String(params.limit));
    if (params?.offset) q.append("offset", String(params.offset));
    const qs = q.toString() ? `?${q.toString()}` : "";
    return request<{ items: AuditLogEntry[]; total: number }>(`/admin/audit-logs${qs}`);
  },

  // ---------------- Instruments ----------------
  instruments(params?: {
    search?: string;
    asset_class?: string;
    sector?: string;
    limit?: number;
    skip?: number;
  }): Promise<InstrumentSearchResponse> {
    const q = new URLSearchParams();
    if (params?.search) q.append("search", params.search);
    if (params?.asset_class) q.append("asset_class", params.asset_class);
    if (params?.sector) q.append("sector", params.sector);
    if (params?.limit) q.append("limit", String(params.limit));
    if (params?.skip) q.append("skip", String(params.skip));
    const qs = q.toString() ? `?${q.toString()}` : "";
    return request<InstrumentSearchResponse>(`/instruments${qs}`);
  },

  createCustomInstrument(payload: {
    name: string;
    isin?: string;
    scheme_code?: string;
    symbol?: string;
    instrument_type?: string;
    asset_class?: string;
    sub_category?: string;
    sector?: string;
    amc_or_issuer?: string;
  }): Promise<InstrumentItem> {
    return request<InstrumentItem>("/instruments", {
      method: "POST",
      body: payload,
    });
  },

  // ---------------- Portfolio Holdings & Cash Editing ----------------
  updatePortfolioHoldings(
    portfolioId: string,
    payload: PortfolioBatchUpdatePayload,
  ): Promise<PortfolioEditResponse> {
    return request<PortfolioEditResponse>(`/portfolios/${portfolioId}/holdings`, {
      method: "PUT",
      body: payload,
    });
  },

  addHolding(
    portfolioId: string,
    payload: HoldingCreatePayload,
  ): Promise<PortfolioEditResponse> {
    return request<PortfolioEditResponse>(`/portfolios/${portfolioId}/holdings`, {
      method: "POST",
      body: payload,
    });
  },

  updateSingleHolding(
    portfolioId: string,
    holdingId: string,
    payload: HoldingUpdatePayload,
  ): Promise<PortfolioEditResponse> {
    return request<PortfolioEditResponse>(`/portfolios/${portfolioId}/holdings/${holdingId}`, {
      method: "PATCH",
      body: payload,
    });
  },

  deleteHolding(
    portfolioId: string,
    holdingId: string,
  ): Promise<PortfolioEditResponse> {
    return request<PortfolioEditResponse>(`/portfolios/${portfolioId}/holdings/${holdingId}`, {
      method: "DELETE",
    });
  },

  updateCashBalance(
    portfolioId: string,
    cashBalance: number,
  ): Promise<PortfolioEditResponse> {
    return request<PortfolioEditResponse>(`/portfolios/${portfolioId}/cash`, {
      method: "PATCH",
      body: { cash_balance: cashBalance },
    });
  },

  // ---------------- Model Portfolio Mapping ----------------

  /**
   * GET /investors/{id}/model-portfolio/recommendation
   * Deterministic recommendation — read-only, no DB write.
   */
  modelPortfolioRecommendation(investorId: string): Promise<MappingRecommendation> {
    return request<MappingRecommendation>(
      `/investors/${investorId}/model-portfolio/recommendation`,
    );
  },

  /**
   * PUT /investors/{id}/model-portfolio
   * Explicitly assign a model portfolio; triggers re-analysis.
   */
  assignModelPortfolio(investorId: string, modelPortfolioId: string): Promise<Investor> {
    return request<Investor>(`/investors/${investorId}/model-portfolio`, {
      method: "PUT",
      body: { model_portfolio_id: modelPortfolioId },
    });
  },

  /**
   * GET /investors/{id}/model-portfolio/fit
   * Current portfolio vs model allocation bands.
   */
  modelPortfolioFit(investorId: string): Promise<AllocationFitResponse> {
    return request<AllocationFitResponse>(
      `/investors/${investorId}/model-portfolio/fit`,
    );
  },
};
