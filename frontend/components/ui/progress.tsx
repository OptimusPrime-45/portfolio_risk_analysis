import * as React from "react";
import { cn } from "@/lib/utils";

export interface ProgressProps extends React.HTMLAttributes<HTMLDivElement> {
  value: number;
  max?: number;
  /** Tailwind class for the filled portion, e.g. `severityMeta(s).barClass`. */
  indicatorClassName?: string;
  size?: "sm" | "md" | "lg";
  label?: string;
}

const SIZE: Record<NonNullable<ProgressProps["size"]>, string> = {
  sm: "h-1",
  md: "h-1.5",
  lg: "h-2.5",
};

export function Progress({
  value,
  max = 100,
  className,
  indicatorClassName,
  size = "md",
  label,
  ...props
}: ProgressProps) {
  const pct = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
  return (
    <div
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={max}
      aria-valuenow={value}
      aria-label={label}
      className={cn(
        "w-full overflow-hidden rounded-full bg-surface-3",
        SIZE[size],
        className,
      )}
      {...props}
    >
      <div
        className={cn("h-full rounded-full bg-primary transition-all", indicatorClassName)}
        style={{ width: `${pct}%` }}
      />
    </div>
  );
}

/**
 * Actual value against a min/target/max band — the allocation-vs-model bar.
 * Rendered here as a primitive so the drift chart and the model editor agree.
 */
export interface BandMeterProps {
  value: number;
  min: number;
  max: number;
  target?: number;
  scaleMax?: number;
  className?: string;
  barClassName?: string;
  inBandClassName?: string;
}

export function BandMeter({
  value,
  min,
  max,
  target,
  scaleMax = 100,
  className,
  barClassName,
  inBandClassName = "bg-primary/15",
}: BandMeterProps) {
  const pos = (n: number) => `${Math.min(100, Math.max(0, (n / scaleMax) * 100))}%`;
  const inBand = value >= min && value <= max;
  return (
    <div className={cn("relative h-2.5 w-full rounded-full bg-surface-3", className)}>
      <div
        aria-hidden
        className={cn("absolute inset-y-0 rounded-full", inBandClassName)}
        style={{ left: pos(min), width: `calc(${pos(max)} - ${pos(min)})` }}
      />
      {target !== undefined ? (
        <div
          aria-hidden
          className="absolute inset-y-[-2px] w-px bg-border-strong"
          style={{ left: pos(target) }}
        />
      ) : null}
      <div
        aria-hidden
        className={cn(
          "absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-surface",
          inBand ? "bg-opportunity" : "bg-severity-high",
          barClassName,
        )}
        style={{ left: pos(value) }}
      />
    </div>
  );
}
