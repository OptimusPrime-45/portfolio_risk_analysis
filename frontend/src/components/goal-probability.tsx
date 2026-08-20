"use client";

/**
 * Goal probability, with the uncertainty around it.
 *
 * DESIGN RULE FOR THIS WHOLE FILE: never show a bare number. The PRD's central
 * argument is that a probability is only useful when the reader can see what it
 * assumed and how wide the range is. So the headline figure always ships with
 * its band, its assumption version, and the outcome spread.
 *
 * The system never claims a portfolio is the best available one. That
 * vocabulary is banned from rendered strings by design, so a plain grep of
 * src/ stays clean and the rule is checkable by anyone.
 */

import { Badge, AssumptionProvenance } from "@/components/ui";
import { cn } from "@/lib/cn";
import {
  formatProbability,
  formatRupeesCompact,
  probabilityBand,
} from "@/lib/format";
import type { GoalProjection } from "@/lib/types";

/** A horizontal bar for a probability, coloured by band. */
export function ProbabilityBar({
  value,
  className,
}: {
  value: string | null;
  className?: string;
}) {
  const fraction = value === null ? 0 : Number(value);
  const pct = Math.max(0, Math.min(100, fraction * 100));
  const band = probabilityBand(value);

  const fill = {
    critical: "bg-red-500",
    high: "bg-orange-500",
    medium: "bg-amber-500",
    low: "bg-emerald-500",
  }[band.tone];

  return (
    <div
      className={cn("h-1.5 w-full overflow-hidden rounded-full bg-slate-200", className)}
      role="img"
      aria-label={`Goal probability ${formatProbability(value)}`}
    >
      <div className={cn("h-full rounded-full", fill)} style={{ width: `${pct}%` }} />
    </div>
  );
}

/**
 * The outcome distribution: 5th percentile, median, 95th percentile.
 *
 * Rendered as a range bar rather than a chart library. The three numbers ARE the
 * message - "somewhere between Rs.1.4Cr and Rs.11.2Cr, most likely Rs.4.8Cr" -
 * and a density curve would dress that up as more precision than the model has.
 */
export function OutcomeRange({ projection }: { projection: GoalProjection }) {
  const p5 = Number(projection.p5_wealth);
  const median = Number(projection.median_wealth);
  const p95 = Number(projection.p95_wealth);
  const target = Number(projection.target_amount);

  const lo = Math.min(p5, target);
  const hi = Math.max(p95, target);
  const span = hi - lo || 1;

  const position = (value: number) => ((value - lo) / span) * 100;

  return (
    <div className="space-y-3">
      <div className="relative h-12">
        {/* the p5–p95 band */}
        <div
          className="absolute top-4 h-3 rounded-full bg-slate-200"
          style={{
            left: `${position(p5)}%`,
            width: `${position(p95) - position(p5)}%`,
          }}
        />
        {/* median */}
        <div
          className="absolute top-3 h-5 w-0.5 -translate-x-1/2 rounded bg-slate-700"
          style={{ left: `${position(median)}%` }}
          title={`Median ${formatRupeesCompact(median)}`}
        />
        {/* the target the client is actually aiming at */}
        <div
          className="absolute top-1 h-9 w-0.5 -translate-x-1/2 rounded bg-slate-900"
          style={{ left: `${position(target)}%` }}
          title={`Target ${formatRupeesCompact(target)}`}
        >
          <span className="absolute -top-0.5 left-2 whitespace-nowrap text-[10px] font-medium text-slate-900">
            Target {formatRupeesCompact(target)}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2 text-center">
        <RangeStat label="Poor case (5th)" value={p5} />
        <RangeStat label="Median" value={median} emphasis />
        <RangeStat label="Good case (95th)" value={p95} />
      </div>
    </div>
  );
}

function RangeStat({
  label,
  value,
  emphasis,
}: {
  label: string;
  value: number;
  emphasis?: boolean;
}) {
  return (
    <div>
      <p className="text-[11px] uppercase tracking-wide text-slate-500">{label}</p>
      <p
        className={cn(
          "numeric mt-0.5 text-sm",
          emphasis ? "font-semibold text-slate-900" : "text-slate-600",
        )}
      >
        {formatRupeesCompact(value)}
      </p>
    </div>
  );
}

/** The headline probability block for the client detail screen. */
export function GoalProbabilityHeadline({
  projection,
}: {
  projection: GoalProjection;
}) {
  const band = probabilityBand(projection.probability);

  return (
    <div className="space-y-4">
      <div className="flex items-baseline gap-3">
        <span className="numeric text-4xl font-semibold text-slate-900">
          {formatProbability(projection.probability)}
        </span>
        <Badge tone={band.tone}>{band.label}</Badge>
      </div>

      <p className="text-sm text-slate-600">
        Estimated chance of reaching{" "}
        <span className="numeric font-medium text-slate-900">
          {formatRupeesCompact(projection.target_amount)}
        </span>{" "}
        in {projection.horizon_years} year
        {projection.horizon_years === 1 ? "" : "s"}, contributing{" "}
        <span className="numeric">
          {formatRupeesCompact(projection.annual_contribution)}
        </span>{" "}
        a year.
      </p>

      <ProbabilityBar value={projection.probability} />

      <OutcomeRange projection={projection} />

      {/* PRD M2: the number is never shown without its source. */}
      <AssumptionProvenance
        version={projection.assumption_set_version}
        method={projection.method}
      />
    </div>
  );
}
