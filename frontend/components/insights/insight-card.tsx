"use client";

import * as React from "react";
import { ChevronDown, Lightbulb } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Money } from "@/components/common/money";
import { Disclaimer } from "@/components/common/disclaimer";
import { DataPoint } from "@/components/common/stat-tile";
import { Tooltip } from "@/components/ui/tooltip";
import { InsightTypePill, RuleCodeChip, SeverityPill } from "./severity-pill";
import { ContributingHoldings } from "./contributing-holdings";
import { ExplainabilityPanel } from "./explainability-panel";
import { InsightActions } from "./insight-actions";
import {
  formatByUnit,
  formatDate,
  formatPp,
  formatRelative,
  formatScopeLabel,
  formatScore,
  humanise,
  toNum,
} from "@/lib/format";
import { severityMeta } from "@/lib/severity";
import { INSIGHT_STATUS } from "@/types/enums";
import type { Insight } from "@/types/insight";

/**
 * The prioritised insight card (README section 12.4).
 *
 * Everything the spec asks for is on the face of the card: title, severity,
 * **observed vs threshold side by side**, affected ₹, contributing holdings, a
 * "Why this fired" expander over the section 7.4 payload, the suggested action
 * (phrased as a conversation prompt, never a directive) and the action buttons.
 * The disclaimer rides along on every card — section 17 makes that mandatory.
 */

const STATUS_LABEL: Record<string, string> = {
  [INSIGHT_STATUS.OPEN]: "Open",
  [INSIGHT_STATUS.ACKNOWLEDGED]: "Acknowledged",
  [INSIGHT_STATUS.SNOOZED]: "Snoozed",
  [INSIGHT_STATUS.DISMISSED]: "Dismissed",
  [INSIGHT_STATUS.RESOLVED]: "Resolved",
  [INSIGHT_STATUS.SUPERSEDED]: "Superseded",
};

export interface InsightCardProps {
  insight: Insight;
  /** Expand the evidence panel on mount — used when deep-linked from the queue. */
  defaultExpanded?: boolean;
  /** Highlight ring, for the row the advisor arrived from. */
  highlighted?: boolean;
  showActions?: boolean;
  className?: string;
}

export function InsightCard({
  insight,
  defaultExpanded = false,
  highlighted = false,
  showActions = true,
  className,
}: InsightCardProps) {
  const [expanded, setExpanded] = React.useState(defaultExpanded);
  const meta = severityMeta(insight.severity);
  const evidence = insight.evidence_json;
  const panelId = React.useId();

  const observedAmount = insight.observed_amount ?? evidence?.observed?.amount ?? null;
  const scopeLabel = formatScopeLabel(
    insight.threshold_source_scope ?? evidence?.threshold?.source_scope,
  );
  const contributing = evidence?.contributing_holdings ?? [];
  const isOpen = insight.status === INSIGHT_STATUS.OPEN;

  return (
    <Card
      id={`insight-${insight.id}`}
      className={cn(
        "overflow-hidden scroll-mt-24 transition-shadow",
        highlighted && "ring-2 ring-primary/40",
        className,
      )}
    >
      <div className="flex">
        <div aria-hidden className={cn("w-1 shrink-0", meta.railClass)} />
        <div className="min-w-0 flex-1">
          {/* ---- Header ---- */}
          <div className="flex flex-col gap-2 px-4 pt-3.5 pb-3">
            <div className="flex flex-wrap items-center gap-1.5">
              <SeverityPill severity={insight.severity} size="sm" />
              <InsightTypePill insightType={insight.insight_type} size="sm" />
              <RuleCodeChip code={String(insight.rule_code)} />
              {!isOpen ? (
                <Badge size="sm" variant="outline">
                  {STATUS_LABEL[insight.status] ?? humanise(insight.status)}
                  {insight.status === INSIGHT_STATUS.SNOOZED && insight.snoozed_until
                    ? ` · ${formatRelative(insight.snoozed_until)}`
                    : ""}
                </Badge>
              ) : null}
              <Tooltip
                content="Priority score: 100 × (0.40·breach + 0.40·₹ materiality + 0.20·rule weight)"
                className="ml-auto"
              >
                <span className="text-2xs tabular-nums text-faint-foreground">
                  Priority {formatScore(insight.priority_score, 0)}
                </span>
              </Tooltip>
            </div>

            <div className="min-w-0">
              <h3 className="text-sm font-semibold tracking-tight">{insight.title}</h3>
              {insight.explanation_text ? (
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  {insight.explanation_text}
                </p>
              ) : null}
            </div>
          </div>

          {/* ---- Observed vs threshold vs affected ₹ ---- */}
          <div className="grid gap-px border-y border-border bg-border sm:grid-cols-3">
            <div className="bg-surface px-4 py-2.5">
              <DataPoint
                label="Observed"
                value={
                  <span className={meta.textClass}>
                    {formatByUnit(insight.observed_value, insight.observed_unit)}
                  </span>
                }
                hint={
                  observedAmount !== null ? (
                    <Money value={observedAmount} variant="compact" withTooltip />
                  ) : (
                    insight.dimension_value
                  )
                }
              />
            </div>
            <div className="bg-surface px-4 py-2.5">
              <DataPoint
                label={`Threshold (${insight.threshold_operator})`}
                value={formatByUnit(insight.threshold_value, insight.observed_unit)}
                hint={`from ${scopeLabel}`}
              />
            </div>
            <div className="bg-surface px-4 py-2.5">
              <DataPoint
                label={insight.insight_type === "opportunity" ? "Deployable" : "Affected"}
                value={<Money value={insight.affected_amount} className={meta.textClass} />}
                hint={
                  toNum(insight.breach_magnitude) !== 0
                    ? `${formatPp(insight.breach_magnitude)} beyond the limit`
                    : humanise(insight.dimension)
                }
              />
            </div>
          </div>

          {/* ---- Contributing holdings + suggested action ---- */}
          <div className="grid gap-4 px-4 py-3 md:grid-cols-2">
            <div className="min-w-0">
              <h4 className="mb-2 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                Contributing holdings
              </h4>
              <ContributingHoldings
                holdings={contributing}
                severity={insight.severity}
                limit={3}
                dense
              />
            </div>
            {insight.suggested_action ? (
              <div className="min-w-0">
                <h4 className="mb-2 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                  Conversation prompt
                </h4>
                <p className="flex items-start gap-2 rounded-card border border-border bg-surface-2 px-3 py-2 text-xs leading-relaxed">
                  <Lightbulb aria-hidden className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                  <span>{insight.suggested_action}</span>
                </p>
              </div>
            ) : null}
          </div>

          {/* ---- Why this fired ---- */}
          <div className="border-t border-border">
            <button
              type="button"
              aria-expanded={expanded}
              aria-controls={panelId}
              onClick={() => setExpanded((value) => !value)}
              className="flex w-full items-center gap-1.5 px-4 py-2.5 text-left text-xs font-medium text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
            >
              <ChevronDown
                aria-hidden
                className={cn("size-3.5 transition-transform", expanded && "rotate-180")}
              />
              Why this fired
              <span className="ml-auto font-normal text-faint-foreground">
                {expanded ? "Hide evidence" : "Show observed, threshold source and evidence"}
              </span>
            </button>
            {expanded ? (
              <div id={panelId} className="border-t border-border bg-surface-2 px-4 py-4">
                <ExplainabilityPanel
                  evidence={evidence}
                  severity={insight.severity}
                  className="rounded-card"
                />
              </div>
            ) : null}
          </div>

          {/* ---- Actions + the standing disclaimer ---- */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border px-4 py-3">
            {showActions ? <InsightActions insight={insight} /> : <span />}
            <span className="text-2xs text-faint-foreground">
              {insight.created_at ? `Detected ${formatDate(insight.created_at)}` : null}
            </span>
          </div>
          <div className="border-t border-border px-4 py-2">
            <Disclaimer variant="muted" />
          </div>
        </div>
      </div>
    </Card>
  );
}
