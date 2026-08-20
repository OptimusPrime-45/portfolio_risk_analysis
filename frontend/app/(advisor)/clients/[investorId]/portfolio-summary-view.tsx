"use client";

import * as React from "react";
import Link from "next/link";
import { Upload } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { StatTile } from "@/components/common/stat-tile";
import { Money, Pct } from "@/components/common/money";
import { EmptyState, ErrorState } from "@/components/common/states";
import {
  ChartSkeleton,
  StatRowSkeleton,
  TableSkeleton,
} from "@/components/common/skeletons";
import { AllocationDonut } from "@/components/portfolio/allocation-donut";
import { SectorBar } from "@/components/portfolio/sector-bar";
import { DriftChart, buildDriftRows } from "@/components/portfolio/drift-chart";
import { HoldingsTable } from "@/components/portfolio/holdings-table";
import { HealthScoreGauge } from "@/components/portfolio/health-score-gauge";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { useInsights } from "@/hooks/use-insights";
import { usePortfolioHoldings } from "@/hooks/use-investors";
import { formatDate, formatRupees, toNum } from "@/lib/format";
import { DIMENSION, INSIGHT_STATUS, RULE_CODE, type Severity } from "@/types/enums";
import type { Insight } from "@/types/insight";

/** Sectors that fired a rule on this run, so the bar chart can flag them. */
function sectorBreaches(insights: Insight[]): Record<string, Severity> {
  const map: Record<string, Severity> = {};
  for (const insight of insights) {
    if (insight.dimension === DIMENSION.SECTOR && insight.dimension_value) {
      map[insight.dimension_value] = insight.severity;
    }
  }
  return map;
}

/** The configured sector limit, taken from whichever insight cited it. */
function sectorThreshold(insights: Insight[]): number | undefined {
  const insight = insights.find(
    (item) => item.rule_code === RULE_CODE.SECTOR_CONCENTRATION,
  );
  return insight ? toNum(insight.threshold_value) : undefined;
}

export function PortfolioSummaryView({ investorId }: { investorId: string }) {
  const { portfolioId, summary, run, runId, summaryQuery, hasNoPortfolio } =
    useClientPortfolio(investorId);

  const insightsQuery = useInsights(
    {
      investor_id: investorId,
      analysis_run_id: runId,
      status: [INSIGHT_STATUS.OPEN],
      page_size: 100,
    },
    { enabled: Boolean(runId) },
  );
  const holdingsQuery = usePortfolioHoldings(portfolioId);

  const insights = insightsQuery.data?.items ?? [];
  const assetClassSlices = summary?.by_dimension?.asset_class;
  const sectorSlices = summary?.by_dimension?.sector;
  const driftRows = React.useMemo(
    () => buildDriftRows(assetClassSlices, insights),
    [assetClassSlices, insights],
  );

  if (hasNoPortfolio) {
    return (
      <EmptyState
        title="No portfolio yet"
        description="This client has no snapshot to analyse. Upload a CAS or holdings file to create one."
        icon={<Upload aria-hidden className="size-6" />}
        action={
          <Link href="/upload" className={buttonVariants({ size: "sm" })}>
            Upload holdings
          </Link>
        }
      />
    );
  }

  if (summaryQuery.isError) {
    return (
      <ErrorState
        error={summaryQuery.error}
        title="The portfolio summary could not be loaded"
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }

  if (summaryQuery.isLoading || !summary) {
    return (
      <div className="flex flex-col gap-4">
        <StatRowSkeleton />
        <div className="grid gap-3 lg:grid-cols-2">
          <ChartSkeleton height={240} />
          <ChartSkeleton height={240} />
        </div>
        <TableSkeleton rows={6} columns={6} />
      </div>
    );
  }

  const gain = toNum(summary.total_unrealised_gain);

  return (
    <div className="flex flex-col gap-4">
      {/* ---- Totals ---- */}
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="Current value"
          value={<Money value={summary.total_current_value} variant="compact" />}
          hint={formatRupees(summary.total_current_value)}
        />
        <StatTile
          label="Invested"
          value={<Money value={summary.total_invested_value} variant="compact" />}
          hint={formatRupees(summary.total_invested_value)}
        />
        <StatTile
          label="Unrealised gain"
          value={<Money value={gain} variant="compact" signed tone />}
          hint={
            <>
              <Pct value={summary.absolute_return_pct} signed tone /> absolute return
            </>
          }
        />
        <StatTile
          label="Cash balance"
          value={<Money value={summary.cash_balance} variant="compact" />}
          hint={`${summary.holdings_count} holdings · as of ${formatDate(summary.snapshot?.as_of_date)}`}
        />
      </div>

      {/* ---- Allocation + health ---- */}
      <div className="grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Allocation by asset class</CardTitle>
            <CardDescription>
              Weights are of total current value, including any unclassified bucket.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <AllocationDonut
              metrics={assetClassSlices}
              totalValue={summary.total_current_value}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Portfolio health</CardTitle>
            <CardDescription>
              100 minus the severity deduction for each distinct rule that fired.
            </CardDescription>
          </CardHeader>
          <CardContent>
            {run?.health_breakdown || summary.health_score != null ? (
              <HealthScoreGauge
                score={run?.health_score ?? summary.health_score}
                breakdown={run?.health_breakdown}
              />
            ) : (
              <EmptyState
                variant="bare"
                title="Not analysed yet"
                description="Run an analysis to produce a health score and its breakdown."
              />
            )}
          </CardContent>
        </Card>
      </div>

      {/* ---- Sector exposure + allocation vs model ---- */}
      <div className="grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Sector exposure</CardTitle>
            <CardDescription>
              Top sectors by weight. Bars over the configured limit are flagged.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <SectorBar
              metrics={sectorSlices}
              breaches={sectorBreaches(insights)}
              thresholdPct={sectorThreshold(insights)}
            />
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Allocation vs model</CardTitle>
            <CardDescription>
              Actual weight against the model band, with the drift in both
              percentage points and rupees.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <DriftChart rows={driftRows} />
          </CardContent>
        </Card>
      </div>

      {/* ---- Top holdings ---- */}
      <Card>
        <CardHeader>
          <CardTitle>Top 10 holdings</CardTitle>
          <CardDescription>
            By current value.{" "}
            <Link
              href={`/clients/${investorId}/holdings`}
              className="text-primary hover:underline"
            >
              See all holdings
            </Link>
            .
          </CardDescription>
        </CardHeader>
        <CardContent>
          {holdingsQuery.isError ? (
            <ErrorState
              variant="bare"
              error={holdingsQuery.error}
              title="Holdings could not be loaded"
              onRetry={() => void holdingsQuery.refetch()}
            />
          ) : holdingsQuery.isLoading ? (
            <TableSkeleton rows={5} columns={6} />
          ) : (
            <HoldingsTable
              holdings={summary.top_holdings ?? holdingsQuery.data?.items}
              searchable={false}
              maxRows={10}
              caption="A holding may be named by more than one insight; contributions are attributed, not added up."
            />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
