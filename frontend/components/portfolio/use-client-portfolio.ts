"use client";

import { useInvestor, usePortfolioSummary } from "@/hooks/use-investors";
import { useAnalysisRun } from "@/hooks/use-analysis-run";
import { useFiltersStore } from "@/store/filters-store";

/**
 * Every client screen needs the same three things: the investor, the portfolio
 * behind them and the run whose numbers are on screen. Resolving that chain in
 * one place keeps the tabs consistent — switch to Holdings and you are still
 * looking at the same run you were on the Insights tab.
 *
 * `selectedRunByPortfolio` is keyed by portfolio, so switching clients can
 * never leak another client's run id into the query.
 */
export function useClientPortfolio(investorId: string) {
  const investorQuery = useInvestor(investorId);
  const investor = investorQuery.data;
  const portfolioId = investor?.primary_portfolio_id ?? undefined;

  const selectedRunId = useFiltersStore((state) =>
    portfolioId ? (state.selectedRunByPortfolio[portfolioId] ?? null) : null,
  );
  const setSelectedRun = useFiltersStore((state) => state.setSelectedRun);

  const summaryQuery = usePortfolioSummary(portfolioId);
  const summary = summaryQuery.data;

  const runId =
    selectedRunId ??
    summary?.latest_analysis_run_id ??
    investor?.latest_analysis_run_id ??
    undefined;

  const runQuery = useAnalysisRun(runId);

  return {
    investorId,
    investor,
    portfolioId,
    summary,
    runId,
    run: runQuery.data,
    selectedRunId,
    setSelectedRun: (nextRunId: string | null) => {
      if (portfolioId) setSelectedRun(portfolioId, nextRunId);
    },
    investorQuery,
    summaryQuery,
    runQuery,
    isLoading: investorQuery.isLoading || (Boolean(portfolioId) && summaryQuery.isLoading),
    error: investorQuery.error ?? summaryQuery.error ?? null,
    /** The investor exists but has never had a portfolio uploaded. */
    hasNoPortfolio: Boolean(investor) && !portfolioId,
  };
}
