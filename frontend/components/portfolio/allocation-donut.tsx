"use client";

import * as React from "react";
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import { cn } from "@/lib/utils";
import { EmptyState } from "@/components/common/states";
import { formatCompactRupees, formatPct, formatRupees, humanise, toNum } from "@/lib/format";
import { assetClassColor, assetClassRank } from "./chart-palette";
import type { MetricSlice } from "@/types/portfolio";

/**
 * Asset-class allocation as a part-to-whole donut with a direct-labelled
 * legend beside it, so identity is never carried by colour alone.
 *
 * Slices are separated by a 2px gap and coloured by *entity* (see
 * `chart-palette.ts`) — hiding a slice never repaints the others.
 */

interface Slice {
  key: string;
  label: string;
  value: number;
  weight: number;
  color: string;
  holdings: number;
}

function toSlices(metrics: MetricSlice[] | undefined): Slice[] {
  return (metrics ?? [])
    .map((slice) => ({
      key: slice.dimension_value,
      label: humanise(slice.dimension_value),
      value: toNum(slice.current_value),
      weight: toNum(slice.weight_pct),
      color: assetClassColor(slice.dimension_value),
      holdings: slice.holdings_count,
    }))
    .filter((slice) => slice.value > 0)
    .sort((a, b) => assetClassRank(a.key) - assetClassRank(b.key));
}

function SliceTooltip({ active, payload }: { active?: boolean; payload?: { payload: Slice }[] }) {
  if (!active || !payload?.length) return null;
  const slice = payload[0].payload;
  return (
    <div className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-2xs shadow-overlay">
      <p className="flex items-center gap-1.5 font-medium text-foreground">
        <span
          aria-hidden
          className="size-2 rounded-full"
          style={{ backgroundColor: slice.color }}
        />
        {slice.label}
      </p>
      <p className="mt-0.5 tabular-nums text-muted-foreground">
        {`${formatPct(slice.weight)} · ${formatRupees(slice.value)}`}
      </p>
      <p className="tabular-nums text-faint-foreground">
        {`${slice.holdings} ${slice.holdings === 1 ? "holding" : "holdings"}`}
      </p>
    </div>
  );
}

export function AllocationDonut({
  metrics,
  totalValue,
  className,
  height = 220,
}: {
  metrics: MetricSlice[] | undefined;
  totalValue?: number | string;
  className?: string;
  height?: number;
}) {
  const slices = React.useMemo(() => toSlices(metrics), [metrics]);
  const total = toNum(totalValue) || slices.reduce((sum, slice) => sum + slice.value, 0);

  if (slices.length === 0) {
    return (
      <EmptyState
        variant="bare"
        title="No allocation to show"
        description="This snapshot has no valued holdings, so there is nothing to break down by asset class."
        className={className}
      />
    );
  }

  return (
    <div className={cn("flex flex-col items-center gap-4 sm:flex-row", className)}>
      <div className="relative w-full max-w-[220px] shrink-0" style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={slices}
              dataKey="value"
              nameKey="label"
              innerRadius="62%"
              outerRadius="94%"
              paddingAngle={2}
              stroke="var(--color-surface)"
              strokeWidth={2}
              isAnimationActive={false}
            >
              {slices.map((slice) => (
                <Cell key={slice.key} fill={slice.color} />
              ))}
            </Pie>
            <Tooltip content={<SliceTooltip />} cursor={false} />
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-base font-semibold tabular-nums">
            {formatCompactRupees(total)}
          </span>
          <span className="text-2xs text-faint-foreground">Current value</span>
        </div>
      </div>

      <ul className="min-w-0 flex-1 divide-y divide-border">
        {slices.map((slice) => (
          <li
            key={slice.key}
            className="flex items-center gap-2 py-1.5 text-xs first:pt-0 last:pb-0"
          >
            <span
              aria-hidden
              className="size-2 shrink-0 rounded-full"
              style={{ backgroundColor: slice.color }}
            />
            <span className="min-w-0 flex-1 truncate">{slice.label}</span>
            <span className="shrink-0 font-medium tabular-nums">
              {formatPct(slice.weight)}
            </span>
            <span className="w-16 shrink-0 text-right tabular-nums text-muted-foreground">
              {formatCompactRupees(slice.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
