"use client";

import * as React from "react";
import { RotateCcw, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select, toOptions } from "@/components/ui/select";
import { SEVERITY_ORDER, severityMeta } from "@/lib/severity";
import { useFiltersStore } from "@/store/filters-store";
import {
  INSIGHT_STATUSES,
  INSIGHT_TYPES,
  RULE_CODES,
  type InsightStatus,
  type InsightType,
  type RuleCode,
} from "@/types/enums";
import { humanise } from "@/lib/format";

/**
 * Filter chips shared by the action queue and the per-client insight list.
 * State lives in `useFiltersStore` so navigating between the two keeps the
 * advisor's chosen view.
 */
export function InsightFilters({
  className,
  showStatus = true,
  showRules = true,
  showSearch = false,
  counts,
}: {
  className?: string;
  showStatus?: boolean;
  showRules?: boolean;
  showSearch?: boolean;
  /** Optional per-severity counts rendered on the chips. */
  counts?: Partial<Record<string, number>>;
}) {
  const filters = useFiltersStore((state) => state.insights);
  const toggleSeverity = useFiltersStore((state) => state.toggleSeverity);
  const toggleStatus = useFiltersStore((state) => state.toggleStatus);
  const toggleRuleCode = useFiltersStore((state) => state.toggleRuleCode);
  const setInsightFilters = useFiltersStore((state) => state.setInsightFilters);
  const reset = useFiltersStore((state) => state.resetInsightFilters);

  const isDirty =
    filters.severity.length > 0 ||
    filters.insightType !== null ||
    filters.ruleCodes.length > 0 ||
    filters.search.length > 0 ||
    filters.status.length !== 1 ||
    filters.status[0] !== "open";

  return (
    <div className={cn("flex flex-wrap items-center gap-2", className)}>
      <div className="flex flex-wrap items-center gap-1">
        {SEVERITY_ORDER.map((severity) => {
          const meta = severityMeta(severity);
          const active = filters.severity.includes(severity);
          const count = counts?.[severity];
          return (
            <button
              key={severity}
              type="button"
              aria-pressed={active}
              onClick={() => toggleSeverity(severity)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium transition-colors",
                active
                  ? meta.badgeClass
                  : "border-border bg-surface text-muted-foreground hover:bg-surface-2",
              )}
            >
              <span aria-hidden className={cn("size-1.5 rounded-full", meta.dotClass)} />
              {meta.label}
              {count !== undefined ? (
                <span className="tabular-nums opacity-70">{count}</span>
              ) : null}
            </button>
          );
        })}
      </div>

      <Select
        selectSize="sm"
        aria-label="Insight type"
        className="w-36"
        value={filters.insightType ?? ""}
        onChange={(event) =>
          setInsightFilters({
            insightType: (event.target.value || null) as InsightType | null,
          })
        }
        options={[
          { value: "", label: "Risk & opportunity" },
          ...toOptions(INSIGHT_TYPES, humanise),
        ]}
      />

      {showStatus ? (
        <Select
          selectSize="sm"
          aria-label="Status"
          className="w-36"
          value={filters.status[0] ?? ""}
          onChange={(event) => {
            const next = event.target.value as InsightStatus | "";
            setInsightFilters({ status: next ? [next] : [] });
          }}
          options={[
            { value: "", label: "Any status" },
            ...toOptions(INSIGHT_STATUSES, humanise),
          ]}
        />
      ) : null}

      {showRules ? (
        <Select
          selectSize="sm"
          aria-label="Rule"
          className="w-52"
          value=""
          onChange={(event) => {
            const code = event.target.value as RuleCode;
            if (code) toggleRuleCode(code);
          }}
          options={[
            { value: "", label: "Add rule filter…" },
            ...toOptions(RULE_CODES, humanise),
          ]}
        />
      ) : null}

      {showSearch ? (
        <div className="relative">
          <Search
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
          />
          <Input
            aria-label="Search insights"
            placeholder="Search title or holding"
            className="h-8 w-52 pl-8 text-xs"
            value={filters.search}
            onChange={(event) => setInsightFilters({ search: event.target.value })}
          />
        </div>
      ) : null}

      {filters.ruleCodes.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1">
          {filters.ruleCodes.map((code) => (
            <button
              key={code}
              type="button"
              onClick={() => toggleRuleCode(code)}
              className="inline-flex items-center gap-1 rounded-full border border-border bg-surface-2 px-2 py-0.5 font-mono text-2xs text-muted-foreground hover:text-foreground"
            >
              {code}
              <span aria-hidden>×</span>
            </button>
          ))}
        </div>
      ) : null}

      {isDirty ? (
        <Button size="sm" variant="ghost" onClick={reset} className="ml-auto">
          <RotateCcw aria-hidden />
          Reset
        </Button>
      ) : null}
    </div>
  );
}

/** Client-side text match, applied after the API filters. */
export function matchesSearch(
  search: string,
  insight: { title: string; explanation_text?: string; dimension_value?: string },
): boolean {
  const q = search.trim().toLowerCase();
  if (!q) return true;
  return (
    insight.title.toLowerCase().includes(q) ||
    (insight.explanation_text ?? "").toLowerCase().includes(q) ||
    (insight.dimension_value ?? "").toLowerCase().includes(q)
  );
}
