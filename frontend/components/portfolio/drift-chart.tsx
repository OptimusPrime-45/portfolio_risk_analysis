"use client";

import * as React from "react";
import { cn } from "@/lib/utils";
import { BandMeter } from "@/components/ui/progress";
import { Money } from "@/components/common/money";
import { EmptyState } from "@/components/common/states";
import { Tooltip } from "@/components/ui/tooltip";
import { SeverityPill } from "@/components/insights/severity-pill";
import { formatPct, formatPp, humanise, toNum } from "@/lib/format";
import { assetClassRank } from "./chart-palette";
import { DIMENSION, RULE_CODE, type Severity } from "@/types/enums";
import type { Insight } from "@/types/insight";
import type { MetricSlice } from "@/types/portfolio";

/**
 * Allocation vs model (README section 12.5): the actual weight plotted against
 * the model's min/target/max band, with the drift shown in **both** percentage
 * points and rupees — an advisor rebalances in rupees, not in pp.
 *
 * The bands are read off the `ASSET_ALLOCATION_MISMATCH` evidence payload
 * rather than the admin model-portfolio endpoint, because that endpoint is
 * admin-only and because the band that *fired* is the band that matters. Key
 * names are read defensively: the engine merges rule-specific extras into
 * evidence and the exact spelling was not pinned down in the spec.
 */

export interface DriftRow {
  assetClass: string;
  label: string;
  actualPct: number;
  actualValue: number;
  min?: number;
  target?: number;
  max?: number;
  driftPp?: number;
  driftAmount?: number;
  severity?: Severity | null;
}

function firstNumber(
  source: Record<string, unknown> | undefined,
  keys: string[],
): number | undefined {
  if (!source) return undefined;
  for (const key of keys) {
    const value = source[key];
    if (typeof value === "number") return value;
    if (typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value))) {
      return Number(value);
    }
  }
  return undefined;
}

/** Flattens evidence + its nested `band`/`model`/`threshold` objects one level. */
function flattenEvidence(insight: Insight): Record<string, unknown> {
  const evidence = (insight.evidence_json ?? {}) as Record<string, unknown>;
  const flat: Record<string, unknown> = { ...evidence };
  for (const key of ["band", "model", "model_allocation", "threshold", "breach"]) {
    const nested = evidence[key];
    if (nested && typeof nested === "object" && !Array.isArray(nested)) {
      for (const [nestedKey, nestedValue] of Object.entries(
        nested as Record<string, unknown>,
      )) {
        if (!(nestedKey in flat)) flat[nestedKey] = nestedValue;
      }
    }
  }
  return flat;
}

const MIN_KEYS = ["band_min", "min", "min_pct", "model_min", "model_min_pct", "lower", "band_lower"];
const MAX_KEYS = ["band_max", "max", "max_pct", "model_max", "model_max_pct", "upper", "band_upper"];
const TARGET_KEYS = ["target", "target_pct", "band_target", "model_target", "model_target_pct"];

/** Builds the drift rows from the asset-class metrics plus any mismatch insights. */
export function buildDriftRows(
  metrics: MetricSlice[] | undefined,
  insights: Insight[] | undefined,
): DriftRow[] {
  const byAssetClass = new Map<string, Insight>();
  for (const insight of insights ?? []) {
    const isAllocation =
      insight.rule_code === RULE_CODE.ASSET_ALLOCATION_MISMATCH ||
      (insight.dimension === DIMENSION.ASSET_CLASS &&
        insight.rule_code === RULE_CODE.RISK_PROFILE_MISMATCH);
    if (isAllocation && insight.dimension_value) {
      byAssetClass.set(insight.dimension_value.toLowerCase(), insight);
    }
  }

  return (metrics ?? [])
    .map((slice) => {
      const key = slice.dimension_value.toLowerCase();
      const insight = byAssetClass.get(key);
      const flat = insight ? flattenEvidence(insight) : undefined;
      const min = firstNumber(flat, MIN_KEYS);
      const max = firstNumber(flat, MAX_KEYS);
      const target = firstNumber(flat, TARGET_KEYS);
      return {
        assetClass: key,
        label: humanise(slice.dimension_value),
        actualPct: toNum(slice.weight_pct),
        actualValue: toNum(slice.current_value),
        min,
        max,
        target,
        driftPp: insight ? toNum(insight.breach_magnitude) : undefined,
        driftAmount: insight ? toNum(insight.affected_amount) : undefined,
        severity: insight?.severity ?? null,
      } satisfies DriftRow;
    })
    .sort((a, b) => assetClassRank(a.assetClass) - assetClassRank(b.assetClass));
}

function BandLabel({ row }: { row: DriftRow }) {
  if (row.min === undefined || row.max === undefined) {
    return <span className="text-2xs text-faint-foreground">No model band on this run</span>;
  }
  return (
    <span className="text-2xs tabular-nums text-faint-foreground">
      {`Band ${formatPct(row.min)}–${formatPct(row.max)}`}
      {row.target !== undefined ? ` · target ${formatPct(row.target)}` : ""}
    </span>
  );
}

export function DriftChart({
  rows,
  modelName,
  className,
}: {
  rows: DriftRow[];
  /** e.g. "Conservative v1" — cited on the card so the band is attributable. */
  modelName?: string | null;
  className?: string;
}) {
  const hasBands = rows.some((row) => row.min !== undefined && row.max !== undefined);

  if (rows.length === 0) {
    return (
      <EmptyState
        variant="bare"
        title="No allocation to compare"
        description="This snapshot has no valued holdings to measure against a model portfolio."
        className={className}
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {!hasBands ? (
        <p className="rounded-card border border-dashed border-border bg-surface-2 px-3 py-2 text-2xs text-muted-foreground">
          No model band came back with this run — nothing breached
          {" ASSET_ALLOCATION_MISMATCH"}, so the engine had no band to report. The actual
          weights below are still exact.
        </p>
      ) : null}

      <ul className="flex flex-col divide-y divide-border">
        {rows.map((row) => {
          const inBand =
            row.min !== undefined &&
            row.max !== undefined &&
            row.actualPct >= row.min &&
            row.actualPct <= row.max;
          return (
            <li key={row.assetClass} className="py-3 first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="flex items-center gap-2 text-xs font-medium">
                  {row.label}
                  {row.severity ? (
                    <SeverityPill severity={row.severity} size="sm" />
                  ) : null}
                </span>
                <span className="flex items-baseline gap-2">
                  <span className="text-sm font-semibold tabular-nums">
                    {formatPct(row.actualPct)}
                  </span>
                  <BandLabel row={row} />
                </span>
              </div>

              <Tooltip
                side="top"
                className="mt-2 block w-full"
                content={
                  row.min !== undefined && row.max !== undefined
                    ? `Actual ${formatPct(row.actualPct)} against a ${formatPct(row.min)}–${formatPct(row.max)} model band`
                    : `Actual ${formatPct(row.actualPct)}`
                }
              >
                <span className="block w-full">
                  <BandMeter
                    value={row.actualPct}
                    min={row.min ?? 0}
                    max={row.max ?? 100}
                    target={row.target}
                    scaleMax={100}
                  />
                </span>
              </Tooltip>

              <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-0.5 text-2xs">
                <span className="text-muted-foreground">
                  {"Current "}
                  <Money value={row.actualValue} className="text-foreground" />
                </span>
                {row.driftPp !== undefined && row.driftPp !== 0 ? (
                  <span className="text-muted-foreground">
                    {"Drift "}
                    <span className="font-medium text-foreground">
                      {formatPp(row.driftPp)}
                    </span>
                    {row.driftAmount !== undefined ? (
                      <>
                        {" ≈ "}
                        <Money value={row.driftAmount} className="font-medium text-foreground" />
                      </>
                    ) : null}
                  </span>
                ) : hasBands && inBand ? (
                  <span className="text-opportunity">Within the model band</span>
                ) : null}
              </div>
            </li>
          );
        })}
      </ul>

      {modelName ? (
        <p className="text-2xs text-faint-foreground">{`Bands from model portfolio: ${modelName}`}</p>
      ) : null}
    </div>
  );
}
