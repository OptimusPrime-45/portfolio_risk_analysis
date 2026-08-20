"use client";

import * as React from "react";
import {
  Bar,
  BarChart,
  Cell,
  LabelList,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { cn } from "@/lib/utils";
import { EmptyState } from "@/components/common/states";
import { formatPct, formatRupees, humanise, toNum } from "@/lib/format";
import { severityMeta } from "@/lib/severity";
import type { Severity } from "@/types/enums";
import type { MetricSlice } from "@/types/portfolio";

/**
 * Sector exposure — a magnitude comparison, so one hue for every bar and the
 * configured limit drawn as a reference line rather than colouring by rank.
 *
 * Sectors that breached a rule are painted in their severity colour and
 * labelled, so the status is never conveyed by colour alone.
 */

interface Row {
  key: string;
  label: string;
  weight: number;
  value: number;
  severity: Severity | null;
  holdings: number;
}

function SectorTooltip({
  active,
  payload,
  thresholdPct,
}: {
  active?: boolean;
  payload?: { payload: Row }[];
  thresholdPct?: number;
}) {
  if (!active || !payload?.length) return null;
  const row = payload[0].payload;
  return (
    <div className="rounded-md border border-border bg-surface px-2.5 py-1.5 text-2xs shadow-overlay">
      <p className="font-medium text-foreground">{row.label}</p>
      <p className="mt-0.5 tabular-nums text-muted-foreground">
        {`${formatPct(row.weight)} · ${formatRupees(row.value)}`}
      </p>
      {thresholdPct !== undefined ? (
        <p className="tabular-nums text-faint-foreground">
          {`Limit ${formatPct(thresholdPct)}`}
        </p>
      ) : null}
      {row.severity ? (
        <p className={cn("mt-0.5 font-medium", severityMeta(row.severity).textClass)}>
          {`${severityMeta(row.severity).label} — over the configured limit`}
        </p>
      ) : null}
    </div>
  );
}

export function SectorBar({
  metrics,
  breaches,
  thresholdPct,
  limit = 8,
  className,
}: {
  metrics: MetricSlice[] | undefined;
  /** `dimension_value` → severity, for sectors that fired a rule. */
  breaches?: Record<string, Severity>;
  /** The configured sector limit, drawn as a reference line. */
  thresholdPct?: number;
  limit?: number;
  className?: string;
}) {
  const rows = React.useMemo<Row[]>(
    () =>
      (metrics ?? [])
        .map((slice) => ({
          key: slice.dimension_value,
          label: humanise(slice.dimension_value),
          weight: toNum(slice.weight_pct),
          value: toNum(slice.current_value),
          severity: breaches?.[slice.dimension_value] ?? null,
          holdings: slice.holdings_count,
        }))
        .filter((row) => row.weight > 0)
        .sort((a, b) => b.weight - a.weight)
        .slice(0, limit),
    [metrics, breaches, limit],
  );

  if (rows.length === 0) {
    return (
      <EmptyState
        variant="bare"
        title="No sector breakdown"
        description="Sector data comes from the instrument master and fund look-through; none of the holdings in this snapshot resolved to a sector."
        className={className}
      />
    );
  }

  const maxWeight = Math.max(...rows.map((row) => row.weight), thresholdPct ?? 0);

  return (
    <div className={cn("w-full", className)} style={{ height: rows.length * 30 + 32 }}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart
          data={rows}
          layout="vertical"
          margin={{ top: 4, right: 48, bottom: 4, left: 0 }}
          barCategoryGap={6}
        >
          <XAxis
            type="number"
            domain={[0, Math.ceil(maxWeight / 10) * 10]}
            hide
          />
          <YAxis
            type="category"
            dataKey="label"
            width={132}
            tickLine={false}
            axisLine={false}
            tick={{ fill: "var(--color-muted-foreground)", fontSize: 11 }}
          />
          <Tooltip
            content={<SectorTooltip thresholdPct={thresholdPct} />}
            cursor={{ fill: "var(--color-surface-2)" }}
          />
          {thresholdPct !== undefined ? (
            <ReferenceLine
              x={thresholdPct}
              stroke="var(--color-border-strong)"
              strokeDasharray="3 3"
              label={{
                value: `Limit ${formatPct(thresholdPct)}`,
                position: "top",
                fill: "var(--color-faint-foreground)",
                fontSize: 10,
              }}
            />
          ) : null}
          <Bar dataKey="weight" radius={[0, 4, 4, 0]} isAnimationActive={false} barSize={14}>
            <LabelList
              dataKey="weight"
              position="right"
              offset={6}
              fill="var(--color-muted-foreground)"
              fontSize={10}
              formatter={(value: unknown) => formatPct(value as number)}
            />
            {rows.map((row) => (
              <Cell
                key={row.key}
                fill={
                  row.severity
                    ? severityMeta(row.severity).cssVar
                    : "var(--color-chart-1)"
                }
              />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
