"use client";

/**
 * Priced candidate actions and rule insight cards.
 *
 * PHRASING RULE (Readme S17): suggested actions are conversation prompts -
 * "Discuss…", "Review…" - never directives. The system produces analysis for an
 * advisor to act on, not instructions. `toConversationPrompt` enforces that on
 * anything the backend hands us.
 */

import { Badge, Card } from "@/components/ui";
import { cn } from "@/lib/cn";
import {
  formatDeltaPoints,
  formatPercent,
  formatProbability,
  formatRupees,
  formatRupeesCompact,
  humaniseRuleCode,
} from "@/lib/format";
import type { CandidatePricing, Insight } from "@/lib/types";

/**
 * Force a suggestion into conversation-prompt form.
 *
 * Backend templates already phrase actions this way, but this is the last line
 * of defence: a directive reaching the screen would turn rule-based analysis
 * into something that reads like regulated advice.
 */
export function toConversationPrompt(text: string): string {
  const trimmed = text.trim();
  if (/^(discuss|review|consider|explore)\b/i.test(trimmed)) return trimmed;
  return `Discuss: ${trimmed.charAt(0).toLowerCase()}${trimmed.slice(1)}`;
}

const SEVERITY_TONE = {
  critical: "critical",
  high: "high",
  medium: "medium",
  low: "low",
} as const;

/**
 * One priced candidate move.
 *
 * Ineligible moves are SHOWN, greyed, with their reason - not hidden. An
 * advisor who spots an obvious-looking trade and cannot find it in the list will
 * assume the tool missed it; showing why it was rejected is the more honest and
 * more persuasive answer.
 */
export function CandidateActionCard({ candidate }: { candidate: CandidatePricing }) {
  const eligible = candidate.is_eligible;
  const volatilityFell =
    Number(candidate.volatility_after) < Number(candidate.volatility_before);

  return (
    <Card className={cn("p-4", !eligible && "border-dashed bg-slate-50")}>
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <p className="truncate text-sm font-medium text-slate-900">
              {humaniseRuleCode(candidate.rule_code)}
            </p>
            {!eligible ? <Badge tone="low">Not recommended</Badge> : null}
          </div>
          <p className="mt-0.5 truncate text-xs text-slate-500">
            {candidate.dimension_value} · {formatRupees(candidate.amount)}
          </p>
        </div>

        {eligible ? (
          <div className="shrink-0 text-right">
            <p className="numeric text-lg font-semibold text-emerald-600">
              {formatDeltaPoints(candidate.delta_probability)}
            </p>
            <p className="text-[11px] text-slate-500">
              {formatProbability(candidate.probability_before)} →{" "}
              {formatProbability(candidate.probability_after)}
            </p>
          </div>
        ) : null}
      </div>

      {candidate.rationale ? (
        <p className="mt-3 text-sm text-slate-700">
          {toConversationPrompt(candidate.rationale)}
        </p>
      ) : null}

      {eligible ? (
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 border-t border-slate-100 pt-3 text-xs">
          <div className="flex justify-between">
            <dt className="text-slate-500">Volatility</dt>
            <dd className={cn("numeric", volatilityFell ? "text-emerald-600" : "text-slate-700")}>
              {formatPercent(Number(candidate.volatility_before) * 100)} →{" "}
              {formatPercent(Number(candidate.volatility_after) * 100)}
            </dd>
          </div>
          <div className="flex justify-between">
            <dt className="text-slate-500">Concentration</dt>
            <dd className="numeric text-slate-700">
              {Number(candidate.concentration_before).toFixed(2)} →{" "}
              {Number(candidate.concentration_after).toFixed(2)}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="mt-3 rounded-md bg-white px-3 py-2 text-xs text-slate-600 ring-1 ring-slate-200">
          {candidate.ineligible_reason ??
            "This move was not recommended on this run."}
        </p>
      )}

      {/* Cost is deliberately not modelled - saying so beats implying it is free. */}
      {eligible ? (
        <p className="mt-2 text-[11px] text-slate-400">
          Tax and transaction costs are not modelled.
        </p>
      ) : null}
    </Card>
  );
}

/**
 * A rule finding, with the explainability panel.
 *
 * Every number on the card traces to an observed value, a configured threshold
 * and the scope that supplied it - which is the reproducibility promise the
 * whole product rests on (Readme S2).
 */
export function InsightCard({ insight }: { insight: Insight }) {
  const tone = SEVERITY_TONE[insight.severity] ?? "low";
  const isOpportunity = insight.insight_type === "opportunity";

  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-medium text-slate-900">{insight.title}</p>
            <Badge tone={tone}>{insight.severity}</Badge>
            {isOpportunity ? <Badge tone="positive">opportunity</Badge> : null}
          </div>
          <p className="mt-0.5 text-xs text-slate-500">{insight.dimension_value}</p>
        </div>
        <p className="numeric shrink-0 text-sm font-semibold text-slate-900">
          {formatRupeesCompact(insight.affected_amount)}
        </p>
      </div>

      <p className="mt-3 text-sm text-slate-700">{insight.explanation_text}</p>

      <p className="mt-2 text-sm font-medium text-slate-900">
        {toConversationPrompt(insight.suggested_action)}
      </p>

      {/* The explainability panel: observed vs threshold vs where it came from. */}
      <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-slate-100 pt-3 text-xs">
        <div>
          <dt className="text-slate-500">Observed</dt>
          <dd className="numeric mt-0.5 font-medium text-slate-900">
            {insight.observed_unit === "pct"
              ? formatPercent(insight.observed_value)
              : formatRupeesCompact(insight.observed_value)}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Threshold</dt>
          <dd className="numeric mt-0.5 font-medium text-slate-900">
            {insight.observed_unit === "pct"
              ? formatPercent(insight.threshold_value)
              : formatRupeesCompact(insight.threshold_value)}
          </dd>
        </div>
        <div>
          <dt className="text-slate-500">Set by</dt>
          <dd className="mt-0.5 truncate font-medium text-slate-900" title={insight.threshold_source_scope}>
            {insight.threshold_source_scope}
          </dd>
        </div>
      </dl>
    </Card>
  );
}
