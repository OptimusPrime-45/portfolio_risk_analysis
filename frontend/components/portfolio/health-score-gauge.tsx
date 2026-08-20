import * as React from "react";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tooltip";
import { formatScore, humanise, toNum } from "@/lib/format";
import { healthMeta, severityMeta } from "@/lib/severity";
import type { HealthScoreBreakdown } from "@/types/analysis";

/**
 * Portfolio health = `clamp(100 − Σ deductions, 0, 100)` (README section 8).
 *
 * The score is meaningless without the subtractions that produced it, so the
 * gauge always ships with its breakdown: "−25 sector concentration,
 * −15 allocation drift". Deductions are capped once per rule (architecture.md
 * 4.5) so ten low findings cannot sink a sound portfolio.
 */

const ARC_DEGREES = 240;
const START_DEGREE = 150;

function arcPath(cx: number, cy: number, r: number, fromDeg: number, toDeg: number) {
  const rad = (deg: number) => (deg * Math.PI) / 180;
  const x1 = cx + r * Math.cos(rad(fromDeg));
  const y1 = cy + r * Math.sin(rad(fromDeg));
  const x2 = cx + r * Math.cos(rad(toDeg));
  const y2 = cy + r * Math.sin(rad(toDeg));
  const largeArc = Math.abs(toDeg - fromDeg) > 180 ? 1 : 0;
  return `M ${x1} ${y1} A ${r} ${r} 0 ${largeArc} 1 ${x2} ${y2}`;
}

export function HealthScoreGauge({
  score,
  breakdown,
  size = 148,
  className,
  showBreakdown = true,
}: {
  score: number | string | null | undefined;
  breakdown?: HealthScoreBreakdown | null;
  size?: number;
  className?: string;
  showBreakdown?: boolean;
}) {
  const value = Math.max(0, Math.min(100, toNum(score)));
  const tone = healthMeta(value);
  const cx = size / 2;
  const cy = size / 2;
  const radius = size / 2 - 12;
  const endDegree = START_DEGREE + (ARC_DEGREES * value) / 100;

  const components = breakdown?.components ?? [];
  const totalDeduction = breakdown
    ? toNum(breakdown.total_deduction)
    : components.reduce((sum, item) => sum + toNum(item.deduction), 0);

  return (
    <div className={cn("flex flex-col items-center gap-4 sm:flex-row sm:items-start", className)}>
      <div className="relative shrink-0" style={{ width: size, height: size * 0.82 }}>
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          role="img"
          aria-label={`Health score ${formatScore(value, 0)} out of 100 — ${tone.label}`}
          className="overflow-visible"
        >
          <path
            d={arcPath(cx, cy, radius, START_DEGREE, START_DEGREE + ARC_DEGREES)}
            fill="none"
            stroke="var(--color-surface-3)"
            strokeWidth={10}
            strokeLinecap="round"
          />
          {value > 0 ? (
            <path
              d={arcPath(cx, cy, radius, START_DEGREE, endDegree)}
              fill="none"
              stroke={tone.cssVar}
              strokeWidth={10}
              strokeLinecap="round"
            />
          ) : null}
        </svg>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className={cn("text-3xl font-semibold tabular-nums", tone.textClass)}>
            {formatScore(value, 0)}
          </span>
          <span className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            {tone.label}
          </span>
        </div>
      </div>

      {showBreakdown ? (
        <div className="min-w-0 flex-1">
          <div className="flex items-baseline justify-between gap-3">
            <h4 className="text-2xs font-medium tracking-wide text-faint-foreground uppercase">
              How the score was reached
            </h4>
            {breakdown?.formula_version ? (
              <Tooltip content="The scoring formula version this run used.">
                <span className="font-mono text-2xs text-faint-foreground">
                  {breakdown.formula_version}
                </span>
              </Tooltip>
            ) : null}
          </div>

          <ul className="mt-2 flex flex-col gap-1 text-xs">
            <li className="flex items-baseline justify-between gap-3 text-muted-foreground">
              <span>Starting score</span>
              <span className="tabular-nums">100</span>
            </li>
            {components.length === 0 ? (
              <li className="text-muted-foreground">
                No deductions — nothing breached on this run.
              </li>
            ) : (
              components.map((component, index) => {
                const meta = severityMeta(component.severity);
                return (
                  <li
                    key={`${component.rule_code}-${index}`}
                    className="flex items-baseline justify-between gap-3"
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span
                        aria-hidden
                        className={cn("size-1.5 shrink-0 rounded-full", meta.dotClass)}
                      />
                      <span className="truncate">
                        {component.label || humanise(String(component.rule_code))}
                      </span>
                    </span>
                    <span className={cn("shrink-0 tabular-nums", meta.textClass)}>
                      {`−${formatScore(component.deduction, 0)}`}
                    </span>
                  </li>
                );
              })
            )}
            <li className="mt-1 flex items-baseline justify-between gap-3 border-t border-border pt-1.5 font-medium">
              <span>Health score</span>
              <span className={cn("tabular-nums", tone.textClass)}>
                {`100 − ${formatScore(totalDeduction, 0)} = ${formatScore(value, 0)}`}
              </span>
            </li>
          </ul>
        </div>
      ) : null}
    </div>
  );
}

/** Compact chip for the client list — score plus its band label. */
export function HealthChip({
  score,
  className,
}: {
  score: number | string | null | undefined;
  className?: string;
}) {
  if (score === null || score === undefined) {
    return <span className={cn("text-xs text-faint-foreground", className)}>Not analysed</span>;
  }
  const value = toNum(score);
  const tone = healthMeta(value);
  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      <span className="h-1.5 w-12 overflow-hidden rounded-full bg-surface-3">
        <span
          aria-hidden
          className={cn("block h-full rounded-full", tone.barClass)}
          style={{ width: `${Math.max(0, Math.min(100, value))}%` }}
        />
      </span>
      <span className={cn("text-xs font-medium tabular-nums", tone.textClass)}>
        {formatScore(value, 0)}
      </span>
      <span className="text-2xs text-faint-foreground">{tone.label}</span>
    </span>
  );
}
