"use client";

import * as React from "react";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { StatTile } from "@/components/common/stat-tile";
import { Money, Pct } from "@/components/common/money";
import { ErrorState } from "@/components/common/states";
import { TableSkeleton, StatRowSkeleton } from "@/components/common/skeletons";
import { HoldingsTable } from "@/components/portfolio/holdings-table";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { usePortfolioHoldings } from "@/hooks/use-investors";
import { formatDate, toNum } from "@/lib/format";

export function ClientHoldingsView({ investorId }: { investorId: string }) {
  const { portfolioId, summary } = useClientPortfolio(investorId);
  const query = usePortfolioHoldings(portfolioId);

  const holdings = query.data?.items ?? [];
  const unmapped = holdings.filter((holding) => holding.instrument.is_unmapped).length;
  const losers = holdings.filter((holding) => toNum(holding.unrealised_gain) < 0).length;

  return (
    <div className="flex flex-col gap-4">
      {query.isLoading ? (
        <StatRowSkeleton />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <StatTile label="Holdings" value={query.data?.total ?? holdings.length} />
          <StatTile
            label="Current value"
            value={<Money value={summary?.total_current_value ?? 0} variant="compact" />}
            hint={
              summary?.snapshot?.as_of_date
                ? `As of ${formatDate(summary.snapshot.as_of_date)}`
                : undefined
            }
          />
          <StatTile
            label="Unrealised gain"
            value={
              <Money value={summary?.total_unrealised_gain ?? 0} variant="compact" signed tone />
            }
            hint={
              <>
                <Pct value={summary?.absolute_return_pct ?? 0} signed tone /> absolute
              </>
            }
          />
          <StatTile
            label="Needs attention"
            value={`${unmapped} unmapped`}
            hint={`${losers} ${losers === 1 ? "holding" : "holdings"} below cost`}
          />
        </div>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Holdings</CardTitle>
          <CardDescription>
            Normalised from the source file: values, weights and taxonomy resolved
            against the instrument master. Unmapped rows are bucketed as Unclassified
            rather than assumed to be equity.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {query.isError ? (
            <ErrorState
              variant="bare"
              error={query.error}
              title="Holdings could not be loaded"
              onRetry={() => void query.refetch()}
            />
          ) : query.isLoading ? (
            <TableSkeleton rows={8} columns={7} />
          ) : (
            <HoldingsTable holdings={holdings} />
          )}
        </CardContent>
      </Card>
    </div>
  );
}
