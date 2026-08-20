import * as React from "react";
import { cn } from "@/lib/utils";
import { Card, CardContent } from "@/components/ui/card";

/** The KPI tile used across the dashboard, batch rollup and firm overview. */
export interface StatTileProps {
  label: React.ReactNode;
  value: React.ReactNode;
  /** Secondary line under the value (exact ₹, "vs last run", count). */
  hint?: React.ReactNode;
  icon?: React.ReactNode;
  /** Colour accent for the value, e.g. `severityMeta(s).textClass`. */
  valueClassName?: string;
  className?: string;
  /** Right-hand slot: a sparkline, a badge, a menu. */
  aside?: React.ReactNode;
}

export function StatTile({
  label,
  value,
  hint,
  icon,
  valueClassName,
  className,
  aside,
}: StatTileProps) {
  return (
    <Card className={className}>
      <CardContent className="flex items-start gap-3 pt-4">
        {icon ? (
          <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-md bg-surface-2 text-muted-foreground">
            {icon}
          </span>
        ) : null}
        <div className="min-w-0 flex-1">
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            {label}
          </p>
          <p
            className={cn(
              "mt-1 truncate text-xl leading-tight font-semibold tabular-nums",
              valueClassName,
            )}
          >
            {value}
          </p>
          {hint ? (
            <p className="mt-0.5 truncate text-2xs text-faint-foreground">{hint}</p>
          ) : null}
        </div>
        {aside ? <div className="shrink-0">{aside}</div> : null}
      </CardContent>
    </Card>
  );
}

/** Label/value pair for detail panels — observed vs threshold, config source. */
export function DataPoint({
  label,
  value,
  hint,
  className,
  valueClassName,
}: {
  label: React.ReactNode;
  value: React.ReactNode;
  hint?: React.ReactNode;
  className?: string;
  valueClassName?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-0.5", className)}>
      <span className="text-2xs tracking-wide text-faint-foreground uppercase">
        {label}
      </span>
      <span className={cn("text-sm font-medium tabular-nums", valueClassName)}>
        {value}
      </span>
      {hint ? <span className="text-2xs text-faint-foreground">{hint}</span> : null}
    </div>
  );
}
