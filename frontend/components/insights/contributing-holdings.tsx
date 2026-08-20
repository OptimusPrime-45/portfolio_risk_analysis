import * as React from "react";
import { cn } from "@/lib/utils";
import { Money } from "@/components/common/money";
import { formatPct, toNum } from "@/lib/format";
import { severityMeta } from "@/lib/severity";
import type { Severity } from "@/types/enums";
import type { ContributingHolding } from "@/types/insight";

/**
 * The holdings that actually drive a finding — the answer to "which positions
 * is this about?". Weight is drawn as a bar relative to the largest
 * contributor so the dominance is readable at a glance rather than arithmetic.
 *
 * README section 17: a holding may be named by more than one insight, so this
 * is *attribution*, not an additive total.
 */
export function ContributingHoldings({
  holdings,
  severity = "low",
  limit,
  className,
  dense = false,
}: {
  holdings: ContributingHolding[] | undefined | null;
  severity?: Severity | string;
  /** Show only the top N; the rest are summarised on one line. */
  limit?: number;
  className?: string;
  dense?: boolean;
}) {
  const rows = holdings ?? [];
  if (rows.length === 0) {
    return (
      <p className={cn("text-xs text-muted-foreground", className)}>
        No holding-level attribution was recorded for this finding.
      </p>
    );
  }

  const meta = severityMeta(severity);
  const weightOf = (h: ContributingHolding) => toNum(h.weight ?? h.weight_pct ?? 0);
  const maxWeight = Math.max(...rows.map(weightOf), 1);
  const shown = limit ? rows.slice(0, limit) : rows;
  const hidden = rows.length - shown.length;
  const hiddenValue = rows.slice(shown.length).reduce((sum, h) => sum + toNum(h.value), 0);

  return (
    <ul className={cn("flex flex-col", dense ? "gap-1.5" : "gap-2", className)}>
      {shown.map((holding, index) => {
        const weight = weightOf(holding);
        return (
          <li key={`${holding.holding_id ?? holding.name}-${index}`} className="min-w-0">
            <div className="flex items-baseline justify-between gap-3">
              <span className="truncate text-xs font-medium">{holding.name}</span>
              <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                <Money value={holding.value} className="text-foreground" />
                <span className="ml-1.5 text-faint-foreground">{formatPct(weight)}</span>
              </span>
            </div>
            <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-surface-3">
              <div
                className={cn("h-full rounded-full", meta.barClass)}
                style={{ width: `${Math.min(100, (weight / maxWeight) * 100)}%` }}
              />
            </div>
          </li>
        );
      })}
      {hidden > 0 ? (
        <li className="text-2xs text-faint-foreground">
          {`+${hidden} more contributing ${hidden === 1 ? "holding" : "holdings"} · `}
          <Money value={hiddenValue} variant="compact" />
        </li>
      ) : null}
    </ul>
  );
}
