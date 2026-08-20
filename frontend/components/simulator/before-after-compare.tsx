"use client";

import * as React from "react";
import { ArrowRight, CheckCircle2, PlusCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Disclaimer } from "@/components/common/disclaimer";
import { Money } from "@/components/common/money";
import { SeverityPill } from "@/components/insights/severity-pill";
import { HealthScoreGauge } from "@/components/portfolio/health-score-gauge";
import { formatPct, formatPp, formatScore, humanise, toNum } from "@/lib/format";
import { healthMeta } from "@/lib/severity";
import type { Insight } from "@/types/insight";
import type { MetricSlice } from "@/types/portfolio";
import type { SimulationResult } from "@/types/simulation";

/**
 * Before/after for the what-if run: the health score movement, which findings
 * would fall away, which new ones would appear, and how the allocation shifts.
 *
 * The insight diff is done on `insight_fingerprint` — the same key the engine
 * uses to carry advisor state across re-runs — so "resolved" means the same
 * finding genuinely stopped firing, not that a row moved position.
 */

function weightMap(metrics: MetricSlice[] | undefined): Map<string, MetricSlice> {
  const map = new Map<string, MetricSlice>();
  for (const slice of metrics ?? []) {
    if (slice.dimension_type === "asset_class" || !slice.dimension_type) {
      map.set(slice.dimension_value.toLowerCase(), slice);
    }
  }
  return map;
}

function DeltaBadge({ value, suffix }: { value: number; suffix?: string }) {
  if (value === 0) {
    return <span className="text-2xs text-faint-foreground">no change</span>;
  }
  const positive = value > 0;
  return (
    <span
      className={cn(
        "text-xs font-medium tabular-nums",
        positive ? "text-opportunity" : "text-severity-high",
      )}
    >
      {positive ? "+" : ""}
      {formatScore(value, 0)}
      {suffix ?? ""}
    </span>
  );
}

export function BeforeAfterCompare({
  result,
  beforeInsights,
  beforeMetrics,
  className,
}: {
  result: SimulationResult;
  /** Open insights on the live run, used to work out what would resolve. */
  beforeInsights: Insight[];
  /** Asset-class slices from the live summary, for the allocation shift. */
  beforeMetrics?: MetricSlice[];
  className?: string;
}) {
  const before = toNum(result.health_score_before);
  const after = toNum(result.health_score_after);
  const delta = after - before;

  const afterInsights = result.resulting_insights_json ?? [];
  const afterKeys = new Set(afterInsights.map((insight) => insight.insight_fingerprint));
  const beforeKeys = new Set(beforeInsights.map((insight) => insight.insight_fingerprint));

  const resolved = beforeInsights.filter(
    (insight) => !afterKeys.has(insight.insight_fingerprint),
  );
  const added = afterInsights.filter(
    (insight) => !beforeKeys.has(insight.insight_fingerprint),
  );

  const beforeWeights = weightMap(beforeMetrics);
  const afterWeights = weightMap(result.resulting_metrics_json);
  const allocationKeys = Array.from(
    new Set([...beforeWeights.keys(), ...afterWeights.keys()]),
  ).sort();

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {/* ---- Health score movement ---- */}
      <Card>
        <CardHeader>
          <CardTitle>Health score, before and after</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center justify-center gap-6">
          <div className="text-center">
            <p className="text-2xs tracking-wide text-faint-foreground uppercase">Before</p>
            <p className={cn("text-3xl font-semibold tabular-nums", healthMeta(before).textClass)}>
              {formatScore(before, 0)}
            </p>
            <p className="text-2xs text-muted-foreground">{healthMeta(before).label}</p>
          </div>
          <ArrowRight aria-hidden className="size-5 text-faint-foreground" />
          <div className="text-center">
            <p className="text-2xs tracking-wide text-faint-foreground uppercase">After</p>
            <p className={cn("text-3xl font-semibold tabular-nums", healthMeta(after).textClass)}>
              {formatScore(after, 0)}
            </p>
            <p className="text-2xs text-muted-foreground">{healthMeta(after).label}</p>
          </div>
          <div className="flex flex-col items-center gap-1 border-l border-border pl-6">
            <DeltaBadge value={delta} suffix=" pts" />
            <span className="text-2xs text-faint-foreground">
              {`${resolved.length} would resolve · ${added.length} new`}
            </span>
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-3 lg:grid-cols-2">
        {/* ---- Allocation shift ---- */}
        <Card>
          <CardHeader>
            <CardTitle>Allocation shift</CardTitle>
          </CardHeader>
          <CardContent>
            {allocationKeys.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                The simulation returned no allocation slices to compare.
              </p>
            ) : (
              <ul className="divide-y divide-border">
                {allocationKeys.map((key) => {
                  const beforePct = toNum(beforeWeights.get(key)?.weight_pct ?? 0);
                  const afterPct = toNum(afterWeights.get(key)?.weight_pct ?? 0);
                  const shift = afterPct - beforePct;
                  return (
                    <li
                      key={key}
                      className="flex items-center gap-3 py-1.5 text-xs first:pt-0 last:pb-0"
                    >
                      <span className="min-w-0 flex-1 truncate">{humanise(key)}</span>
                      <span className="tabular-nums text-muted-foreground">
                        {formatPct(beforePct)}
                      </span>
                      <ArrowRight aria-hidden className="size-3 text-faint-foreground" />
                      <span className="w-14 text-right font-medium tabular-nums">
                        {formatPct(afterPct)}
                      </span>
                      <span
                        className={cn(
                          "w-16 text-right text-2xs tabular-nums",
                          shift > 0 && "text-opportunity",
                          shift < 0 && "text-severity-high",
                          shift === 0 && "text-faint-foreground",
                        )}
                      >
                        {shift === 0 ? "—" : `${shift > 0 ? "+" : ""}${formatPp(shift)}`}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
          </CardContent>
        </Card>

        {/* ---- What would change ---- */}
        <Card>
          <CardHeader>
            <CardTitle>Findings that would change</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            <section>
              <h4 className="mb-1.5 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                <CheckCircle2 aria-hidden className="size-3 text-opportunity" />
                {`Would resolve (${resolved.length})`}
              </h4>
              {resolved.length === 0 ? (
                <p className="text-xs text-muted-foreground">
                  These changes do not clear any current finding.
                </p>
              ) : (
                <ul className="flex flex-col gap-1.5">
                  {resolved.map((insight) => (
                    <li key={insight.id} className="flex items-center gap-2">
                      <SeverityPill severity={insight.severity} size="sm" />
                      <span className="min-w-0 flex-1 truncate text-xs">{insight.title}</span>
                      <Money
                        value={insight.affected_amount}
                        variant="compact"
                        className="shrink-0 text-2xs text-muted-foreground"
                      />
                    </li>
                  ))}
                </ul>
              )}
            </section>

            {added.length > 0 ? (
              <section>
                <h4 className="mb-1.5 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                  <PlusCircle aria-hidden className="size-3 text-severity-high" />
                  {`Would appear (${added.length})`}
                </h4>
                <ul className="flex flex-col gap-1.5">
                  {added.map((insight, index) => (
                    <li
                      key={insight.insight_fingerprint || index}
                      className="flex items-center gap-2"
                    >
                      <SeverityPill severity={insight.severity} size="sm" />
                      <span className="min-w-0 flex-1 truncate text-xs">{insight.title}</span>
                      <Money
                        value={insight.affected_amount}
                        variant="compact"
                        className="shrink-0 text-2xs text-muted-foreground"
                      />
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            <Badge variant="outline" size="sm" className="self-start">
              {result.is_saved ? "Saved simulation" : "Not saved"}
            </Badge>
          </CardContent>
        </Card>
      </div>

      {/* ---- The resulting score, explained ---- */}
      {result.health_breakdown_after ? (
        <Card>
          <CardHeader>
            <CardTitle>Resulting health score, explained</CardTitle>
          </CardHeader>
          <CardContent>
            <HealthScoreGauge
              score={after}
              breakdown={result.health_breakdown_after}
              size={132}
            />
          </CardContent>
        </Card>
      ) : null}

      <Disclaimer variant="block" />
    </div>
  );
}
