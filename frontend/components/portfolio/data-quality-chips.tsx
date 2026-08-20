import * as React from "react";
import { AlertTriangle, CircleSlash, Clock, Copy, HelpCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Tooltip } from "@/components/ui/tooltip";
import { STALE_PRICE_DAYS } from "@/types/enums";
import type { DataQualityFlags } from "@/types/portfolio";

/**
 * README section 17 asks for these to be *visible*, not swallowed. An advisor
 * reading a 42% sector number deserves to know that 8 instruments in the same
 * portfolio never resolved to an instrument master row.
 */

interface Chip {
  key: string;
  icon: React.ReactNode;
  label: string;
  explanation: string;
  tone: "warning" | "danger" | "neutral";
}

function buildChips(flags: DataQualityFlags): Chip[] {
  const chips: Chip[] = [];

  if (flags.zero_value_portfolio) {
    chips.push({
      key: "zero",
      icon: <CircleSlash aria-hidden className="size-3" />,
      label: "Zero-value portfolio",
      explanation:
        "Percentage rules were skipped rather than dividing by zero. Upload priced holdings to get a full analysis.",
      tone: "danger",
    });
  }
  if (flags.unmapped_instrument_count > 0) {
    chips.push({
      key: "unmapped",
      icon: <HelpCircle aria-hidden className="size-3" />,
      label: `${flags.unmapped_instrument_count} unmapped`,
      explanation:
        "These instruments did not match the master by ISIN or scheme code. They are bucketed as Unclassified and are never assumed to be equity, so sector and AMC rules skip them.",
      tone: "warning",
    });
  }
  if (flags.stale_price_count > 0) {
    chips.push({
      key: "stale",
      icon: <Clock aria-hidden className="size-3" />,
      label: `${flags.stale_price_count} stale prices`,
      explanation: `Priced more than ${STALE_PRICE_DAYS} days ago. Current values and every rupee derived from them are as of that price date.`,
      tone: "warning",
    });
  }
  if (flags.missing_cost_basis_count > 0) {
    chips.push({
      key: "cost",
      icon: <AlertTriangle aria-hidden className="size-3" />,
      label: `${flags.missing_cost_basis_count} without cost basis`,
      explanation:
        "Return-based rules are suppressed for these holdings rather than treating a missing cost as zero and reporting a fictional gain.",
      tone: "warning",
    });
  }
  if (flags.duplicate_rows_aggregated > 0) {
    chips.push({
      key: "dupes",
      icon: <Copy aria-hidden className="size-3" />,
      label: `${flags.duplicate_rows_aggregated} duplicates merged`,
      explanation:
        "Repeated ISINs in the source file were aggregated by units instead of being counted twice.",
      tone: "neutral",
    });
  }

  return chips;
}

export function DataQualityChips({
  flags,
  className,
}: {
  flags: DataQualityFlags | null | undefined;
  className?: string;
}) {
  if (!flags) return null;
  const chips = buildChips(flags);
  if (chips.length === 0) return null;

  return (
    <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
      <span className="text-2xs font-medium tracking-wide text-faint-foreground uppercase">
        Data quality
      </span>
      {chips.map((chip) => (
        <Tooltip key={chip.key} content={chip.explanation}>
          <Badge
            size="sm"
            variant={chip.tone === "neutral" ? "neutral" : chip.tone}
            className="cursor-help"
          >
            {chip.icon}
            {chip.label}
          </Badge>
        </Tooltip>
      ))}
    </div>
  );
}
