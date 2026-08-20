import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { insightTypeMeta, severityMeta } from "@/lib/severity";
import type { InsightType, Severity } from "@/types/enums";

/**
 * The severity pill. Colour comes from `severityMeta` only — never a literal —
 * so the admin-editable `severity_bands.colour_token` stays the single source
 * of truth (README section 8).
 */
export function SeverityPill({
  severity,
  size = "md",
  className,
}: {
  severity: Severity | string;
  size?: "sm" | "md";
  className?: string;
}) {
  const meta = severityMeta(severity);
  return (
    <Badge
      variant="severity"
      size={size}
      dot
      dotClassName={meta.dotClass}
      className={cn(meta.badgeClass, className)}
    >
      {meta.label}
    </Badge>
  );
}

/** Risk vs opportunity accent — README section 7.2 splits the catalogue on it. */
export function InsightTypePill({
  insightType,
  size = "md",
  className,
}: {
  insightType: InsightType | string;
  size?: "sm" | "md";
  className?: string;
}) {
  const meta = insightTypeMeta(insightType);
  return (
    <Badge variant="severity" size={size} className={cn(meta.badgeClass, className)}>
      {meta.label}
    </Badge>
  );
}

/** Monospace rule code chip, so an advisor can quote it to the admin. */
export function RuleCodeChip({
  code,
  className,
}: {
  code: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "rounded border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-2xs text-muted-foreground",
        className,
      )}
    >
      {code}
    </span>
  );
}
