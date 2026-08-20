"use client";

import * as React from "react";
import { Layers } from "lucide-react";
import { cn } from "@/lib/utils";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Money } from "@/components/common/money";
import { EmptyState, ErrorState } from "@/components/common/states";
import { ChartSkeleton } from "@/components/common/skeletons";
import { DataPoint } from "@/components/common/stat-tile";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { usePortfolioOverlap } from "@/hooks/use-batch";
import { formatPct, toNum } from "@/lib/format";
import type { OverlapResult } from "@/types/portfolio";

/**
 * Fund overlap heat map.
 *
 * Overlap is a magnitude, so the cells use a single-hue sequential ramp
 * (light → dark on one chart token) rather than a rainbow, and every cell
 * carries its number as text so the value never depends on reading the colour.
 */

function intensity(pct: number): string {
  const clamped = Math.max(0, Math.min(100, pct));
  // 0% → barely tinted, 60%+ → strongly tinted. Kept under full strength so the
  // value text stays legible in both themes.
  const mix = Math.round(8 + (clamped / 60) * 62);
  return `color-mix(in oklab, var(--color-chart-1) ${Math.min(mix, 70)}%, var(--color-surface))`;
}

export function FundOverlapView({ investorId }: { investorId: string }) {
  const { portfolioId, runId } = useClientPortfolio(investorId);
  const query = usePortfolioOverlap(portfolioId, runId);
  const [selected, setSelected] = React.useState<OverlapResult | null>(null);

  const funds = query.data?.funds ?? [];
  const pairs = React.useMemo(() => query.data?.pairs ?? [], [query.data]);

  const byPair = React.useMemo(() => {
    const map = new Map<string, OverlapResult>();
    for (const pair of pairs) {
      map.set(`${pair.fund_a_instrument_id}|${pair.fund_b_instrument_id}`, pair);
      map.set(`${pair.fund_b_instrument_id}|${pair.fund_a_instrument_id}`, pair);
    }
    return map;
  }, [pairs]);

  const strongest = React.useMemo(
    () =>
      [...pairs].sort((a, b) => toNum(b.overlap_pct) - toNum(a.overlap_pct)).slice(0, 5),
    [pairs],
  );

  if (query.isError) {
    return (
      <ErrorState
        error={query.error}
        title="The overlap matrix could not be loaded"
        onRetry={() => void query.refetch()}
      />
    );
  }

  if (query.isLoading) return <ChartSkeleton height={300} />;

  if (funds.length < 2) {
    return (
      <EmptyState
        title="Not enough funds to compare"
        description="Overlap needs at least two funds with look-through constituent data on this run."
        icon={<Layers aria-hidden className="size-6" />}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>Fund overlap</CardTitle>
          <CardDescription>
            Share of underlying holdings two funds have in common, by weight. Select a
            cell to see the common names.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[560px] border-separate border-spacing-0.5 text-2xs">
              <thead>
                <tr>
                  <th className="sticky left-0 z-10 bg-surface p-1 text-left" />
                  {funds.map((fund) => (
                    <th
                      key={fund.instrument_id}
                      className="max-w-[80px] p-1 align-bottom text-left font-medium text-muted-foreground"
                    >
                      <span className="line-clamp-2">{fund.name}</span>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {funds.map((rowFund) => (
                  <tr key={rowFund.instrument_id}>
                    <th className="sticky left-0 z-10 max-w-[180px] bg-surface p-1 text-left font-medium">
                      <span className="line-clamp-1">{rowFund.name}</span>
                    </th>
                    {funds.map((colFund) => {
                      if (rowFund.instrument_id === colFund.instrument_id) {
                        return (
                          <td
                            key={colFund.instrument_id}
                            className="rounded bg-surface-2 p-1 text-center text-faint-foreground"
                          >
                            —
                          </td>
                        );
                      }
                      const pair = byPair.get(
                        `${rowFund.instrument_id}|${colFund.instrument_id}`,
                      );
                      const pct = pair ? toNum(pair.overlap_pct) : 0;
                      const active =
                        selected &&
                        pair &&
                        selected.fund_a_instrument_id === pair.fund_a_instrument_id &&
                        selected.fund_b_instrument_id === pair.fund_b_instrument_id;
                      return (
                        <td key={colFund.instrument_id} className="p-0">
                          <button
                            type="button"
                            disabled={!pair}
                            onClick={() => setSelected(pair ?? null)}
                            style={{ backgroundColor: intensity(pct) }}
                            className={cn(
                              "h-8 w-full rounded text-center tabular-nums transition-shadow",
                              pair ? "cursor-pointer hover:ring-1 hover:ring-primary/50" : "cursor-default",
                              active && "ring-2 ring-primary",
                            )}
                          >
                            {pair ? formatPct(pct, 0) : "·"}
                          </button>
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-3 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Highest overlap pairs</CardTitle>
          </CardHeader>
          <CardContent>
            {strongest.length === 0 ? (
              <p className="text-xs text-muted-foreground">No overlapping pairs on this run.</p>
            ) : (
              <ul className="divide-y divide-border">
                {strongest.map((pair, index) => (
                  <li
                    key={`${pair.fund_a_instrument_id}-${pair.fund_b_instrument_id}-${index}`}
                    className="flex items-center gap-3 py-2 text-xs first:pt-0 last:pb-0"
                  >
                    <button
                      type="button"
                      onClick={() => setSelected(pair)}
                      className="min-w-0 flex-1 truncate text-left hover:underline"
                    >
                      {`${pair.fund_a_name ?? "Fund A"} ↔ ${pair.fund_b_name ?? "Fund B"}`}
                    </button>
                    <span className="shrink-0 font-medium tabular-nums">
                      {formatPct(pair.overlap_pct)}
                    </span>
                    <Money
                      value={pair.overlapping_amount}
                      variant="compact"
                      className="w-16 shrink-0 text-right text-muted-foreground"
                    />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Common holdings</CardTitle>
            <CardDescription>
              {selected
                ? `${selected.fund_a_name ?? "Fund A"} and ${selected.fund_b_name ?? "Fund B"}`
                : "Select a cell or a pair to drill in."}
            </CardDescription>
          </CardHeader>
          <CardContent>
            {!selected ? (
              <EmptyState
                variant="bare"
                title="Nothing selected"
                description="Pick a pair to see which underlying names the two funds share."
              />
            ) : (
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  <DataPoint label="Overlap" value={formatPct(selected.overlap_pct)} />
                  <DataPoint
                    label="Common names"
                    value={selected.common_holdings_count}
                  />
                  <DataPoint
                    label="Overlapping corpus"
                    value={<Money value={selected.overlapping_amount} />}
                  />
                </div>
                {(selected.details_json?.common ?? []).length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    The constituent breakdown was not stored for this pair.
                  </p>
                ) : (
                  <ul className="divide-y divide-border">
                    {(selected.details_json?.common ?? []).map((common, index) => (
                      <li
                        key={`${common.name}-${index}`}
                        className="flex items-center gap-3 py-1.5 text-xs first:pt-0 last:pb-0"
                      >
                        <span className="min-w-0 flex-1 truncate">{common.name}</span>
                        <span className="shrink-0 tabular-nums text-muted-foreground">
                          {formatPct(common.weight_a)}
                        </span>
                        <span className="shrink-0 tabular-nums text-muted-foreground">
                          {formatPct(common.weight_b)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
