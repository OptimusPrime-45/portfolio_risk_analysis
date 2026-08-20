import * as React from "react";
import { cn } from "@/lib/utils";
import {
  formatCompactRupees,
  formatPct,
  formatPp,
  formatRupees,
  formatSignedCompactRupees,
  formatSignedPct,
  formatSignedRupees,
  toNum,
  type Numeric,
} from "@/lib/format";
import { Tooltip } from "@/components/ui/tooltip";

/**
 * Every rupee on screen goes through these two components, so the Indian
 * grouping and the lakh/crore shorthand stay identical to the backend's
 * rendered `explanation_text`.
 */

export interface MoneyProps extends React.HTMLAttributes<HTMLSpanElement> {
  value: Numeric;
  /** `"exact"` → ₹4,20,000 · `"compact"` → ₹4.2 L. */
  variant?: "exact" | "compact";
  /** Prefix positive values with `+` (gain/loss chips). */
  signed?: boolean;
  /** Colour by sign: green for gain, red for loss. */
  tone?: boolean;
  /** Compact display with the exact amount in a tooltip. */
  withTooltip?: boolean;
}

export function Money({
  value,
  variant = "exact",
  signed = false,
  tone = false,
  withTooltip = false,
  className,
  ...props
}: MoneyProps) {
  const n = toNum(value);
  const text =
    variant === "compact"
      ? signed
        ? formatSignedCompactRupees(value)
        : formatCompactRupees(value)
      : signed
        ? formatSignedRupees(value)
        : formatRupees(value);

  const node = (
    <span
      className={cn(
        "tabular-nums",
        tone && n > 0 && "text-opportunity",
        tone && n < 0 && "text-danger",
        className,
      )}
      {...props}
    >
      {text}
    </span>
  );

  if (!withTooltip || variant !== "compact") return node;
  return <Tooltip content={formatRupees(value)}>{node}</Tooltip>;
}

export interface PctProps extends React.HTMLAttributes<HTMLSpanElement> {
  value: Numeric;
  places?: number;
  signed?: boolean;
  tone?: boolean;
  /** Render as a percentage-point delta ("12.0 pp") instead of "12.0%". */
  asPoints?: boolean;
}

export function Pct({
  value,
  places = 1,
  signed = false,
  tone = false,
  asPoints = false,
  className,
  ...props
}: PctProps) {
  const n = toNum(value);
  const text = asPoints
    ? formatPp(value, places)
    : signed
      ? formatSignedPct(value, places)
      : formatPct(value, places);
  return (
    <span
      className={cn(
        "tabular-nums",
        tone && n > 0 && "text-opportunity",
        tone && n < 0 && "text-danger",
        className,
      )}
      {...props}
    >
      {text}
    </span>
  );
}

/** Big headline number for stat tiles: compact ₹ with the exact value beneath. */
export function MoneyHeadline({
  value,
  label,
  className,
}: {
  value: Numeric;
  label?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col gap-0.5", className)}>
      <span className="text-xl font-semibold tabular-nums">
        {formatCompactRupees(value)}
      </span>
      <span className="text-2xs text-faint-foreground tabular-nums">
        {label ?? formatRupees(value)}
      </span>
    </div>
  );
}
