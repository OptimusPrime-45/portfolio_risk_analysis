"use client";

/**
 * Pick the scope a threshold is written at, and make the precedence visible.
 *
 * README section 7.3: `investor > advisor > segment > risk_category > global`,
 * merged key by key. An admin editing `risk_category:moderate` needs to see
 * both what sits below them (global) and what could still override them
 * (advisor, investor), otherwise "why is this client still breaching?" has no
 * answer on screen.
 */
import * as React from "react";
import { ChevronRight, Layers, Lock } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatScopeLabel, humanise } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/label";
import { Select, toOptions } from "@/components/ui/select";
import { Tooltip } from "@/components/ui/tooltip";
import {
  RISK_CATEGORIES,
  SCOPE_PRECEDENCE,
  SCOPE_TYPE,
  SEGMENTS,
  type ScopeType,
} from "@/types/enums";
import type { InvestorSummary } from "@/types/investor";
import type { AdminUserDto, RuleConfigVersionDto } from "./contracts";
import {
  GLOBAL_SCOPE,
  scopeSelectionLabel,
  type ResolutionLayer,
  type ScopeContext,
  type ScopeSelection,
} from "./resolve";

const SCOPE_LABELS: Record<ScopeType, string> = {
  global: "Global default",
  risk_category: "Risk category",
  segment: "Segment",
  advisor: "Advisor",
  investor: "Investor",
};

const SCOPE_HELP: Record<ScopeType, string> = {
  global: "The firm-wide fallback every other scope inherits from.",
  risk_category: "Conservative / moderate / aggressive risk profiles.",
  segment: "Mass, affluent or HNI book segments.",
  advisor: "Everything in one advisor's book.",
  investor: "A single client — the most specific override there is.",
};

export interface ScopeSelectorProps {
  value: ScopeSelection;
  onChange: (selection: ScopeSelection, context: ScopeContext) => void;
  /** Current (non-superseded) configs for this rule, for the "has override" dots. */
  configs: RuleConfigVersionDto[];
  /** The resolved ladder for the current selection. */
  layers: ResolutionLayer[];
  advisors: AdminUserDto[];
  investors: InvestorSummary[];
  disabled?: boolean;
  className?: string;
}

function contextFor(
  scopeType: ScopeType,
  refKey: string | null,
  refId: string | null,
  investors: InvestorSummary[],
): ScopeContext {
  switch (scopeType) {
    case SCOPE_TYPE.RISK_CATEGORY:
      return { riskCategory: refKey };
    case SCOPE_TYPE.SEGMENT:
      return { segment: refKey };
    case SCOPE_TYPE.ADVISOR:
      return { advisorId: refId };
    case SCOPE_TYPE.INVESTOR: {
      const investor = investors.find((row) => row.id === refId);
      return {
        investorId: refId,
        riskCategory: investor?.risk_category ?? null,
        segment: investor?.segment ?? null,
        advisorId: investor?.advisor_id ?? null,
      };
    }
    default:
      return {};
  }
}

export function ScopeSelector({
  value,
  onChange,
  configs,
  layers,
  advisors,
  investors,
  disabled,
  className,
}: ScopeSelectorProps) {
  const selectId = React.useId();

  const overriddenLabels = React.useMemo(
    () => new Set(configs.map((config) => config.scope_label)),
    [configs],
  );

  const emit = React.useCallback(
    (scopeType: ScopeType, refKey: string | null, refId: string | null) => {
      const selection: ScopeSelection = {
        scope_type: scopeType,
        scope_ref_key: refKey,
        scope_ref_id: refId,
      };
      onChange(selection, contextFor(scopeType, refKey, refId, investors));
    },
    [investors, onChange],
  );

  const handleScopeType = (next: ScopeType) => {
    if (next === SCOPE_TYPE.GLOBAL) {
      emit(SCOPE_TYPE.GLOBAL, null, null);
      return;
    }
    if (next === SCOPE_TYPE.RISK_CATEGORY) {
      emit(next, value.scope_ref_key ?? RISK_CATEGORIES[0], null);
      return;
    }
    if (next === SCOPE_TYPE.SEGMENT) {
      emit(next, value.scope_ref_key ?? SEGMENTS[0], null);
      return;
    }
    if (next === SCOPE_TYPE.ADVISOR) {
      emit(next, null, advisors[0]?.id ?? null);
      return;
    }
    emit(next, null, investors[0]?.id ?? null);
  };

  const refOptions = React.useMemo(() => {
    switch (value.scope_type) {
      case SCOPE_TYPE.RISK_CATEGORY:
        return toOptions(RISK_CATEGORIES, humanise);
      case SCOPE_TYPE.SEGMENT:
        return toOptions(SEGMENTS, (segment) => (segment === "HNI" ? "HNI" : humanise(segment)));
      case SCOPE_TYPE.ADVISOR:
        return advisors.map((advisor) => ({
          value: advisor.id,
          label: `${advisor.full_name}${advisor.investor_count ? ` · ${advisor.investor_count} clients` : ""}`,
        }));
      case SCOPE_TYPE.INVESTOR:
        return investors.map((investor) => ({
          value: investor.id,
          label: `${investor.full_name} · ${investor.client_code}`,
        }));
      default:
        return [];
    }
  }, [advisors, investors, value.scope_type]);

  const usesKey =
    value.scope_type === SCOPE_TYPE.RISK_CATEGORY || value.scope_type === SCOPE_TYPE.SEGMENT;
  const currentRef = usesKey ? (value.scope_ref_key ?? "") : (value.scope_ref_id ?? "");
  const selectedLabel = scopeSelectionLabel(value);

  const quickJumps = React.useMemo(
    () =>
      [...configs]
        .sort((a, b) => a.scope_label.localeCompare(b.scope_label))
        .slice(0, 8),
    [configs],
  );

  return (
    <div className={cn("flex flex-col gap-4", className)}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field
          label="Scope"
          htmlFor={`${selectId}-type`}
          description={SCOPE_HELP[value.scope_type]}
        >
          <Select
            id={`${selectId}-type`}
            value={value.scope_type}
            disabled={disabled}
            onChange={(event) => handleScopeType(event.target.value as ScopeType)}
            options={SCOPE_PRECEDENCE.map((scope) => ({
              value: scope,
              label: SCOPE_LABELS[scope],
            }))}
          />
        </Field>

        {value.scope_type === SCOPE_TYPE.GLOBAL ? (
          <Field label="Applies to" description="Every investor in the firm.">
            <div className="flex h-9 items-center gap-2 rounded-md border border-dashed border-border px-3 text-sm text-muted-foreground">
              <Layers aria-hidden className="size-3.5" />
              Firm-wide fallback
            </div>
          </Field>
        ) : (
          <Field
            label={SCOPE_LABELS[value.scope_type]}
            htmlFor={`${selectId}-ref`}
            required
            error={
              refOptions.length === 0
                ? `No ${SCOPE_LABELS[value.scope_type].toLowerCase()} records available.`
                : !currentRef
                  ? "Pick which one this threshold applies to."
                  : undefined
            }
          >
            <Select
              id={`${selectId}-ref`}
              value={currentRef}
              disabled={disabled || refOptions.length === 0}
              placeholder="Select…"
              onChange={(event) => {
                const next = event.target.value;
                emit(
                  value.scope_type,
                  usesKey ? next : null,
                  usesKey ? null : next,
                );
              }}
              options={refOptions}
            />
          </Field>
        )}
      </div>

      {/* Precedence ladder */}
      <div className="rounded-card border border-border bg-surface-2/40 p-3">
        <div className="flex items-center justify-between gap-2">
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            Resolution order
          </p>
          <Tooltip content="Least specific first. Later rungs win, key by key.">
            <span className="text-2xs text-faint-foreground">
              global → investor
            </span>
          </Tooltip>
        </div>

        <ol className="mt-2 flex flex-wrap items-center gap-1.5">
          {SCOPE_PRECEDENCE.map((scopeType, index) => {
            const layer = layers.find((row) => row.scope.scope_type === scopeType);
            const isTarget = scopeType === value.scope_type;
            const isAbove =
              SCOPE_PRECEDENCE.indexOf(scopeType) > SCOPE_PRECEDENCE.indexOf(value.scope_type);
            const hasConfig = Boolean(layer?.config);

            return (
              <li key={scopeType} className="flex items-center gap-1.5">
                {index > 0 ? (
                  <ChevronRight aria-hidden className="size-3 text-faint-foreground" />
                ) : null}
                <span
                  className={cn(
                    "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-2xs",
                    isTarget
                      ? "border-primary/40 bg-primary-soft font-medium text-primary"
                      : hasConfig
                        ? "border-border-strong bg-surface text-foreground"
                        : "border-border bg-transparent text-faint-foreground",
                    isAbove && "opacity-60",
                  )}
                >
                  <span
                    aria-hidden
                    className={cn(
                      "size-1.5 rounded-full",
                      hasConfig ? "bg-primary" : "bg-border-strong",
                    )}
                  />
                  {SCOPE_LABELS[scopeType]}
                  {layer?.keys.length ? (
                    <span className="tabular-nums">({layer.keys.length})</span>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ol>

        <p className="mt-2 text-2xs text-faint-foreground">
          Editing <span className="font-medium text-foreground">{formatScopeLabel(selectedLabel)}</span>.
          {" "}
          Rungs to its right can still override it for individual clients.
        </p>
      </div>

      {quickJumps.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-2xs tracking-wide text-faint-foreground uppercase">
            Existing overrides
          </span>
          {quickJumps.map((config) => {
            const active = config.scope_label === selectedLabel;
            return (
              <Button
                key={config.id}
                type="button"
                size="sm"
                variant={active ? "subtle" : "ghost"}
                disabled={disabled}
                className="h-6 px-2 text-2xs"
                onClick={() =>
                  emit(config.scope_type, config.scope_ref_key, config.scope_ref_id)
                }
              >
                {formatScopeLabel(config.scope_label)}
                <Badge size="sm" variant="outline" className="ml-1 border-none px-1 py-0">
                  v{config.version}
                </Badge>
              </Button>
            );
          })}
          {overriddenLabels.size > quickJumps.length ? (
            <span className="text-2xs text-faint-foreground">
              +{overriddenLabels.size - quickJumps.length} more
            </span>
          ) : null}
        </div>
      ) : null}

      {value.scope_type !== SCOPE_TYPE.GLOBAL && !currentRef ? (
        <p className="flex items-center gap-1.5 text-2xs text-warning">
          <Lock aria-hidden className="size-3" />
          Saving is blocked until a {SCOPE_LABELS[value.scope_type].toLowerCase()} is chosen.
        </p>
      ) : null}
    </div>
  );
}

export { GLOBAL_SCOPE, SCOPE_LABELS };
