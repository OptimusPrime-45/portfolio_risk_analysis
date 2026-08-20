"use client";

import * as React from "react";
import { ChevronDown, EyeOff } from "lucide-react";
import { cn } from "@/lib/utils";
import { Card } from "@/components/ui/card";
import { Money } from "@/components/common/money";
import { RuleCodeChip } from "./severity-pill";
import { formatRupees, humanise, toNum } from "@/lib/format";

/**
 * "Why didn't this fire?" — README section 17 and architecture.md 4.3.
 *
 * A finding below `min_opportunity_amount` is suppressed, **not** deleted: it
 * stays on the run log so an advisor can see the near-miss. The backend field
 * name was not pinned down when this was built, so the reader below accepts
 * either `suppressed` or `suppressed_findings` and tolerates missing keys.
 */

export interface SuppressedFinding {
  rule_code: string;
  dimension_value?: string;
  affected_amount?: number | string;
  reason?: string;
}

const DEFAULT_MATERIALITY_FLOOR = 25_000;

function readFinding(raw: unknown): SuppressedFinding | null {
  if (!raw || typeof raw !== "object") return null;
  const item = raw as Record<string, unknown>;
  const code = item.rule_code ?? item.code;
  if (typeof code !== "string") return null;
  const amount = item.affected_amount ?? item.amount;
  const reason = item.suppression_reason ?? item.reason;
  return {
    rule_code: code,
    dimension_value:
      typeof item.dimension_value === "string" ? item.dimension_value : undefined,
    affected_amount:
      typeof amount === "number" || typeof amount === "string" ? amount : undefined,
    reason: typeof reason === "string" ? reason : undefined,
  };
}

/** Pulls the suppressed list off an analysis run without assuming its shape. */
export function readSuppressedFindings(run: unknown): SuppressedFinding[] {
  if (!run || typeof run !== "object") return [];
  const source = run as Record<string, unknown>;
  const list = source.suppressed ?? source.suppressed_findings ?? source.suppressed_json;
  if (!Array.isArray(list)) return [];
  return list.map(readFinding).filter((item): item is SuppressedFinding => item !== null);
}

export function SuppressedFindings({
  findings,
  floorAmount = DEFAULT_MATERIALITY_FLOOR,
  className,
}: {
  findings: SuppressedFinding[];
  floorAmount?: number;
  className?: string;
}) {
  const [open, setOpen] = React.useState(false);
  const panelId = React.useId();

  if (findings.length === 0) return null;

  return (
    <Card className={cn("overflow-hidden", className)}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-center gap-2 px-4 py-2.5 text-left text-xs text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
      >
        <EyeOff aria-hidden className="size-3.5 shrink-0" />
        <span>
          {`${findings.length} ${findings.length === 1 ? "finding" : "findings"} below the ${formatRupees(floorAmount)} materiality floor`}
        </span>
        <ChevronDown
          aria-hidden
          className={cn("ml-auto size-3.5 transition-transform", open && "rotate-180")}
        />
      </button>
      {open ? (
        <div id={panelId} className="border-t border-border">
          <p className="px-4 pt-3 text-2xs text-faint-foreground">
            These rules matched but the rupee impact fell under the configured floor, so
            they were suppressed rather than dropped. They are kept here so the absence
            of a card is explainable.
          </p>
          <ul className="divide-y divide-border">
            {findings.map((finding, index) => (
              <li
                key={`${finding.rule_code}-${finding.dimension_value ?? index}`}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5"
              >
                <RuleCodeChip code={finding.rule_code} />
                <span className="min-w-0 flex-1 truncate text-xs">
                  {finding.dimension_value || humanise(finding.rule_code)}
                  {finding.reason ? (
                    <span className="text-muted-foreground">{` — ${finding.reason}`}</span>
                  ) : null}
                </span>
                {finding.affected_amount !== undefined ? (
                  <span className="shrink-0 text-xs text-muted-foreground">
                    <Money value={finding.affected_amount} />
                    <span className="ml-1.5 text-faint-foreground tabular-nums">
                      {`vs ${formatRupees(floorAmount)} floor`}
                    </span>
                  </span>
                ) : null}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </Card>
  );
}

/** Sum of the rupee value sitting just under the floor, for a summary line. */
export function suppressedTotal(findings: SuppressedFinding[]): number {
  return findings.reduce((sum, finding) => sum + toNum(finding.affected_amount ?? 0), 0);
}
