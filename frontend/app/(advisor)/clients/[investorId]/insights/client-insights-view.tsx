"use client";

import * as React from "react";
import { AlertTriangle, Sparkles } from "lucide-react";
import { SectionHeader } from "@/components/common/page-header";
import { StatTile } from "@/components/common/stat-tile";
import { Disclaimer } from "@/components/common/disclaimer";
import { EmptyState, ErrorState } from "@/components/common/states";
import { InsightListSkeleton } from "@/components/common/skeletons";
import { Select } from "@/components/ui/select";
import { InsightCard } from "@/components/insights/insight-card";
import { InsightFilters, matchesSearch } from "@/components/insights/insight-filters";
import {
  SuppressedFindings,
  readSuppressedFindings,
} from "@/components/insights/suppressed-findings";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { useInsights } from "@/hooks/use-insights";
import { useAnalysisHistory } from "@/hooks/use-analysis-run";
import { toInsightQuery, useFiltersStore } from "@/store/filters-store";
import { compareBySeverity } from "@/lib/severity";
import { formatCompactRupees, formatDateTime, shortFingerprint, toNum } from "@/lib/format";

/**
 * Every finding for one client, most severe first.
 *
 * The run selector matters more than it looks: analysis output is immutable
 * per `analysis_run_id`, so pinning a run is how an advisor looks at exactly
 * the numbers they discussed with the client last week.
 */
export function ClientInsightsView({
  investorId,
  focusInsightId,
}: {
  investorId: string;
  focusInsightId?: string;
}) {
  const { portfolioId, runId, run, selectedRunId, setSelectedRun } =
    useClientPortfolio(investorId);
  const filters = useFiltersStore((state) => state.insights);

  const historyQuery = useAnalysisHistory(
    { portfolio_id: portfolioId, limit: 20 },
    { enabled: Boolean(portfolioId) },
  );

  const query = useInsights({
    investor_id: investorId,
    analysis_run_id: runId,
    page_size: 100,
    ...toInsightQuery(filters),
  });

  const insights = React.useMemo(() => {
    const items = query.data?.items ?? [];
    return [...items]
      .filter((insight) => matchesSearch(filters.search, insight))
      .sort(compareBySeverity);
  }, [query.data, filters.search]);

  // The card the advisor arrived at from the action queue floats to the top.
  const ordered = React.useMemo(() => {
    if (!focusInsightId) return insights;
    const focused = insights.filter((insight) => insight.id === focusInsightId);
    const rest = insights.filter((insight) => insight.id !== focusInsightId);
    return [...focused, ...rest];
  }, [insights, focusInsightId]);

  const suppressed = readSuppressedFindings(run);
  const atRisk = toNum(query.data?.total_amount_at_risk ?? 0);
  const opportunity = toNum(query.data?.total_opportunity_amount ?? 0);
  const runs = historyQuery.data ?? [];

  return (
    <div className="flex flex-col gap-4">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="Findings"
          value={query.data?.total ?? insights.length}
          hint="Matching the current filters"
        />
        <StatTile
          label="At risk"
          value={formatCompactRupees(atRisk)}
          icon={<AlertTriangle aria-hidden className="size-4" />}
          valueClassName="text-risk"
          hint="De-duplicated by holding across rules"
        />
        <StatTile
          label="Opportunity"
          value={formatCompactRupees(opportunity)}
          icon={<Sparkles aria-hidden className="size-4" />}
          valueClassName="text-opportunity"
        />
        <StatTile
          label="Run"
          value={run ? shortFingerprint(run.config_fingerprint) : "—"}
          hint={
            run?.completed_at
              ? `Config fingerprint · ${formatDateTime(run.completed_at)}`
              : "Config fingerprint of the run on screen"
          }
          valueClassName="font-mono text-base"
        />
      </div>

      <SectionHeader
        title="Insights"
        description="Ordered by severity, then priority score, then rupees affected."
        actions={
          runs.length > 0 ? (
            <Select
              aria-label="Analysis run"
              selectSize="sm"
              className="w-64"
              value={selectedRunId ?? ""}
              onChange={(event) => setSelectedRun(event.target.value || null)}
              options={[
                { value: "", label: "Latest run" },
                ...runs.map((item) => ({
                  value: item.id,
                  label: `${formatDateTime(item.completed_at ?? item.started_at)} · ${shortFingerprint(item.config_fingerprint)}`,
                })),
              ]}
            />
          ) : null
        }
      />

      <InsightFilters showSearch showRules showStatus />

      {query.isError ? (
        <ErrorState
          error={query.error}
          title="Insights could not be loaded"
          onRetry={() => void query.refetch()}
        />
      ) : query.isLoading ? (
        <InsightListSkeleton count={3} />
      ) : ordered.length === 0 ? (
        <EmptyState
          title="Nothing is breaching for this client"
          description="No finding matches these filters on the selected run. Widen the severity or status filter, or run a fresh analysis."
        />
      ) : (
        <div className="flex flex-col gap-3">
          {ordered.map((insight) => (
            <InsightCard
              key={insight.id}
              insight={insight}
              highlighted={insight.id === focusInsightId}
              defaultExpanded={insight.id === focusInsightId}
            />
          ))}
        </div>
      )}

      <SuppressedFindings findings={suppressed} />

      <Disclaimer variant="block" />
    </div>
  );
}
