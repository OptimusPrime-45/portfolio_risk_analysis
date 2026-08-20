"use client";

import * as React from "react";
import { AlertTriangle, RefreshCw, Sparkles, Users } from "lucide-react";
import { PageHeader } from "@/components/common/page-header";
import { StatTile } from "@/components/common/stat-tile";
import { Disclaimer } from "@/components/common/disclaimer";
import { ErrorState } from "@/components/common/states";
import { InsightListSkeleton, StatRowSkeleton } from "@/components/common/skeletons";
import { Button } from "@/components/ui/button";
import { ActionQueue } from "@/components/insights/action-queue";
import { InsightFilters, matchesSearch } from "@/components/insights/insight-filters";
import { useActionQueue } from "@/hooks/use-insights";
import { useFiltersStore } from "@/store/filters-store";
import { formatCompactRupees, formatRupees, formatRelative, toNum } from "@/lib/format";
import type { ActionQueueGroup } from "@/types/insight";

/**
 * "Who do I call first, and why."
 *
 * The API already returns the queue grouped and ordered (severity →
 * priority_score → affected ₹). Rule-code filtering is applied here rather
 * than on the wire because `/action-queue` does not take a `rule_code`
 * parameter; everything else is pushed to the server.
 */
export function ActionQueueView() {
  const filters = useFiltersStore((state) => state.insights);

  const query = useActionQueue({
    severity: filters.severity.length ? filters.severity : undefined,
    insight_type: filters.insightType ?? undefined,
    status: filters.status.length ? filters.status : undefined,
  });

  const groups = React.useMemo<ActionQueueGroup[]>(() => {
    const raw = query.data?.groups ?? [];
    if (filters.ruleCodes.length === 0 && !filters.search) return raw;
    return raw
      .map((group) => ({
        ...group,
        insights: group.insights.filter(
          (insight) =>
            (filters.ruleCodes.length === 0 ||
              (filters.ruleCodes as string[]).includes(String(insight.rule_code))) &&
            matchesSearch(filters.search, insight),
        ),
      }))
      .filter((group) => group.insights.length > 0);
  }, [query.data, filters.ruleCodes, filters.search]);

  const clientsNeedingAttention = groups.length;
  const openCount = groups.reduce((sum, group) => sum + group.insights.length, 0);
  const atRisk = toNum(query.data?.total_amount_at_risk ?? 0);
  const opportunity = toNum(query.data?.total_opportunity_amount ?? 0);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Advisor"
        title="Action queue"
        description="Every open finding across your book, ordered by severity, then priority score, then rupees affected."
        actions={
          <Button
            size="sm"
            variant="secondary"
            loading={query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw aria-hidden />
            Refresh
          </Button>
        }
      >
        <InsightFilters
          counts={query.data?.counts_by_severity}
          showSearch
          showRules
          showStatus
        />
      </PageHeader>

      {query.isLoading ? (
        <StatRowSkeleton />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile
            label="At risk"
            value={formatCompactRupees(atRisk)}
            hint={formatRupees(atRisk)}
            icon={<AlertTriangle aria-hidden className="size-4" />}
            valueClassName="text-risk"
          />
          <StatTile
            label="Opportunity"
            value={formatCompactRupees(opportunity)}
            hint={formatRupees(opportunity)}
            icon={<Sparkles aria-hidden className="size-4" />}
            valueClassName="text-opportunity"
          />
          <StatTile
            label="Clients needing attention"
            value={clientsNeedingAttention}
            hint={
              clientsNeedingAttention === 0
                ? "Nobody is breaching a configured threshold"
                : "Grouped by investor below"
            }
            icon={<Users aria-hidden className="size-4" />}
          />
          <StatTile
            label="Open insights"
            value={openCount}
            hint={
              query.data?.generated_at
                ? `Queue built ${formatRelative(query.data.generated_at)}`
                : "Across the filtered view"
            }
          />
        </div>
      )}

      {query.isError ? (
        <ErrorState
          error={query.error}
          title="The action queue could not be loaded"
          onRetry={() => void query.refetch()}
        />
      ) : query.isLoading ? (
        <InsightListSkeleton count={3} />
      ) : (
        <ActionQueue groups={groups} />
      )}

      <Disclaimer variant="block" />
    </div>
  );
}
