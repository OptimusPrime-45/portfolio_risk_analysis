"use client";

import { create } from "zustand";
import type {
  InsightStatus,
  InsightType,
  RuleCode,
  Severity,
} from "@/types/enums";
import { INSIGHT_STATUS } from "@/types/enums";

/**
 * UI-only filter state shared between the action queue, the client insights
 * page and the batch rollup. Server data stays in TanStack Query; this store
 * holds just the knobs the user turned.
 */
export interface InsightFilters {
  severity: Severity[];
  insightType: InsightType | null;
  status: InsightStatus[];
  ruleCodes: RuleCode[];
  search: string;
  minAmount: number | null;
}

export const DEFAULT_INSIGHT_FILTERS: InsightFilters = {
  severity: [],
  insightType: null,
  status: [INSIGHT_STATUS.OPEN],
  ruleCodes: [],
  search: "",
  minAmount: null,
};

interface FiltersState {
  insights: InsightFilters;
  setInsightFilters: (patch: Partial<InsightFilters>) => void;
  toggleSeverity: (severity: Severity) => void;
  toggleStatus: (status: InsightStatus) => void;
  toggleRuleCode: (code: RuleCode) => void;
  resetInsightFilters: () => void;

  /**
   * Which run the client screens are looking at. `null` means "latest".
   * Keyed by portfolio so switching clients does not leak a run id.
   */
  selectedRunByPortfolio: Record<string, string | null>;
  setSelectedRun: (portfolioId: string, runId: string | null) => void;
  /** The other side of the before/after comparison (Demo Scenario 15). */
  compareRunId: string | null;
  setCompareRunId: (runId: string | null) => void;
}

function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

export const useFiltersStore = create<FiltersState>()((set) => ({
  insights: DEFAULT_INSIGHT_FILTERS,
  setInsightFilters: (patch) =>
    set((state) => ({ insights: { ...state.insights, ...patch } })),
  toggleSeverity: (severity) =>
    set((state) => ({
      insights: { ...state.insights, severity: toggle(state.insights.severity, severity) },
    })),
  toggleStatus: (status) =>
    set((state) => ({
      insights: { ...state.insights, status: toggle(state.insights.status, status) },
    })),
  toggleRuleCode: (code) =>
    set((state) => ({
      insights: { ...state.insights, ruleCodes: toggle(state.insights.ruleCodes, code) },
    })),
  resetInsightFilters: () => set({ insights: DEFAULT_INSIGHT_FILTERS }),

  selectedRunByPortfolio: {},
  setSelectedRun: (portfolioId, runId) =>
    set((state) => ({
      selectedRunByPortfolio: { ...state.selectedRunByPortfolio, [portfolioId]: runId },
    })),
  compareRunId: null,
  setCompareRunId: (compareRunId) => set({ compareRunId }),
}));

/** Turn the store shape into the query string the API expects. */
export function toInsightQuery(filters: InsightFilters) {
  return {
    severity: filters.severity.length ? filters.severity : undefined,
    insight_type: filters.insightType ?? undefined,
    status: filters.status.length ? filters.status : undefined,
    rule_code: filters.ruleCodes.length ? filters.ruleCodes : undefined,
    min_amount: filters.minAmount ?? undefined,
  };
}
