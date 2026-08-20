"use client";

import * as React from "react";
import { FlaskConical } from "lucide-react";
import { EmptyState, ErrorState } from "@/components/common/states";
import { ChartSkeleton, PageSkeleton } from "@/components/common/skeletons";
import { SectionHeader } from "@/components/common/page-header";
import { WhatIfPanel } from "@/components/simulator/what-if-panel";
import { BeforeAfterCompare } from "@/components/simulator/before-after-compare";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { usePortfolioHoldings } from "@/hooks/use-investors";
import { useInsights } from "@/hooks/use-insights";
import { useSimulation } from "@/hooks/use-batch";
import { INSIGHT_STATUS } from "@/types/enums";
import type { SimulationChange } from "@/types/simulation";

/**
 * Sell/buy controls on the left, the recalculated portfolio on the right.
 *
 * The backend re-runs the *same* pure engine over a mutated copy of the
 * snapshot (architecture.md 2), so a simulated health score is directly
 * comparable to the live one — there is no second scoring implementation that
 * could drift.
 */
export function SimulatorView({ investorId }: { investorId: string }) {
  const { portfolioId, summary, runId, summaryQuery, hasNoPortfolio } =
    useClientPortfolio(investorId);
  const holdingsQuery = usePortfolioHoldings(portfolioId);
  const insightsQuery = useInsights(
    {
      investor_id: investorId,
      analysis_run_id: runId,
      status: [INSIGHT_STATUS.OPEN],
      page_size: 100,
    },
    { enabled: Boolean(runId) },
  );
  const simulation = useSimulation();

  function run(changes: SimulationChange[]) {
    if (!portfolioId) return;
    simulation.mutate({
      portfolio_id: portfolioId,
      base_snapshot_id: summary?.snapshot?.id ?? null,
      changes,
      save: false,
    });
  }

  if (hasNoPortfolio) {
    return (
      <EmptyState
        title="Nothing to simulate"
        description="This client has no portfolio snapshot yet, so there is no baseline to model against."
        icon={<FlaskConical aria-hidden className="size-6" />}
      />
    );
  }

  if (summaryQuery.isError) {
    return (
      <ErrorState
        error={summaryQuery.error}
        title="The baseline portfolio could not be loaded"
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }

  if (summaryQuery.isLoading || holdingsQuery.isLoading) return <PageSkeleton />;

  return (
    <div className="flex flex-col gap-4">
      <SectionHeader
        title="What-if simulator"
        description="Model a rebalancing conversation and see which findings would clear. Nothing is saved to the client's portfolio."
      />

      <WhatIfPanel
        holdings={holdingsQuery.data?.items ?? []}
        onRun={run}
        isRunning={simulation.isPending}
      />

      {simulation.isPending ? (
        <ChartSkeleton height={200} />
      ) : simulation.isError ? (
        <ErrorState
          error={simulation.error}
          title="The simulation did not complete"
          onRetry={() => simulation.reset()}
          retryLabel="Dismiss"
        />
      ) : simulation.data ? (
        <BeforeAfterCompare
          result={simulation.data}
          beforeInsights={insightsQuery.data?.items ?? []}
          beforeMetrics={summary?.by_dimension?.asset_class}
        />
      ) : (
        <EmptyState
          title="No what-if run yet"
          description="Add one or more changes above and run it. The engine recalculates the allocation, the health score and every rule against the mutated snapshot."
          icon={<FlaskConical aria-hidden className="size-6" />}
        />
      )}
    </div>
  );
}
