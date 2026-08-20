"use client";

/**
 * The `superseded_by_id` chain, rendered as a timeline.
 *
 * README section 17: "Every threshold write creates a new version; nothing is
 * destructively updated." An insight raised last month cites the
 * `rule_config_id` that produced it, so a superseded row is not clutter — it is
 * the only way to answer "what was the limit when this fired?".
 *
 * Rows are grouped by scope because that is how the chain actually works: each
 * scope has its own independent version line.
 */
import * as React from "react";
import { ArrowRight, Clock, GitCommitVertical, User } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatDateTime, formatRelative, formatScopeLabel } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/common/states";
import { Money } from "@/components/common/money";
import type { RuleConfigVersionDto } from "./contracts";
import { describeParamValue, paramValuesEqual, type ParamField } from "./param-schema";

interface ChainGroup {
  scopeLabel: string;
  versions: RuleConfigVersionDto[];
}

function groupByScope(versions: RuleConfigVersionDto[]): ChainGroup[] {
  const groups = new Map<string, RuleConfigVersionDto[]>();
  for (const version of versions) {
    const list = groups.get(version.scope_label) ?? [];
    list.push(version);
    groups.set(version.scope_label, list);
  }
  return [...groups.entries()]
    .map(([scopeLabel, rows]) => ({
      scopeLabel,
      versions: [...rows].sort((a, b) => b.version - a.version),
    }))
    .sort((a, b) => a.scopeLabel.localeCompare(b.scopeLabel));
}

function ParamSet({
  params,
  previous,
  fields,
}: {
  params: Record<string, unknown>;
  previous?: Record<string, unknown>;
  fields: ParamField[];
}) {
  const byKey = React.useMemo(
    () => new Map(fields.map((field) => [field.key, field])),
    [fields],
  );
  const keys = Object.keys(params).sort();

  if (keys.length === 0) {
    return (
      <p className="text-2xs text-faint-foreground">
        No parameter overrides — this version only changes rule-level settings.
      </p>
    );
  }

  return (
    <ul className="flex flex-wrap gap-x-3 gap-y-1">
      {keys.map((key) => {
        const field = byKey.get(key);
        const changed = previous ? !paramValuesEqual(params[key], previous[key]) : false;
        const isNew = previous ? !(key in previous) : false;
        return (
          <li key={key} className="flex items-center gap-1 text-2xs">
            <code className="font-mono text-faint-foreground">{key}</code>
            {changed && !isNew ? (
              <>
                <span className="text-faint-foreground line-through tabular-nums">
                  {describeParamValue(field, previous?.[key])}
                </span>
                <ArrowRight aria-hidden className="size-2.5 text-faint-foreground" />
              </>
            ) : null}
            <span
              className={cn(
                "font-medium tabular-nums",
                changed ? "text-primary" : "text-foreground",
              )}
            >
              {describeParamValue(field, params[key])}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

export interface VersionHistoryProps {
  /** Current *and* superseded rows — the component splits them itself. */
  versions: RuleConfigVersionDto[];
  fields: ParamField[];
  /** Highlight one scope (usually the one being edited). */
  focusScopeLabel?: string;
  onSelectScope?: (version: RuleConfigVersionDto) => void;
  className?: string;
}

export function VersionHistory({
  versions,
  fields,
  focusScopeLabel,
  onSelectScope,
  className,
}: VersionHistoryProps) {
  const [showAllScopes, setShowAllScopes] = React.useState(false);

  const groups = React.useMemo(() => groupByScope(versions), [versions]);
  const visible = React.useMemo(() => {
    if (showAllScopes || !focusScopeLabel) return groups;
    const focused = groups.filter((group) => group.scopeLabel === focusScopeLabel);
    return focused.length > 0 ? focused : groups;
  }, [groups, focusScopeLabel, showAllScopes]);

  if (versions.length === 0) {
    return (
      <EmptyState
        icon={<GitCommitVertical aria-hidden className="size-6" />}
        title="No versions yet"
        description="Nothing has been written at any scope for this rule, so it runs on its catalogue defaults. The first save will start the chain at version 1."
        className={className}
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-4", className)}>
      {focusScopeLabel && groups.length > 1 ? (
        <div className="flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant={showAllScopes ? "ghost" : "subtle"}
            className="h-6 px-2 text-2xs"
            onClick={() => setShowAllScopes(false)}
          >
            {formatScopeLabel(focusScopeLabel)} only
          </Button>
          <Button
            type="button"
            size="sm"
            variant={showAllScopes ? "subtle" : "ghost"}
            className="h-6 px-2 text-2xs"
            onClick={() => setShowAllScopes(true)}
          >
            All {groups.length} scopes
          </Button>
        </div>
      ) : null}

      {visible.map((group) => (
        <section key={group.scopeLabel} className="flex flex-col gap-2">
          <div className="flex items-center gap-2">
            <h3 className="text-xs font-semibold">{formatScopeLabel(group.scopeLabel)}</h3>
            <Badge size="sm" variant="outline">
              {group.versions.length} version{group.versions.length === 1 ? "" : "s"}
            </Badge>
            {onSelectScope && group.scopeLabel !== focusScopeLabel ? (
              <Button
                type="button"
                size="sm"
                variant="link"
                className="text-2xs"
                onClick={() => onSelectScope(group.versions[0])}
              >
                Edit this scope
              </Button>
            ) : null}
          </div>

          <ol className="relative flex flex-col gap-2 border-l border-border pl-4">
            {group.versions.map((version, index) => {
              const previous = group.versions[index + 1];
              const isCurrent = version.is_current;
              return (
                <li key={version.id} className="relative">
                  <span
                    aria-hidden
                    className={cn(
                      "absolute top-3 -left-[21px] size-2.5 rounded-full ring-2 ring-surface",
                      isCurrent ? "bg-primary" : "bg-border-strong",
                    )}
                  />
                  <div
                    className={cn(
                      "rounded-md border px-3 py-2",
                      isCurrent ? "border-primary/30 bg-primary-soft/25" : "border-border bg-surface",
                    )}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-xs font-semibold tabular-nums">v{version.version}</span>
                      {isCurrent ? (
                        <Badge size="sm" variant="primary">
                          in force
                        </Badge>
                      ) : (
                        <Badge size="sm" variant="neutral" className="font-normal">
                          superseded
                        </Badge>
                      )}
                      {!version.is_enabled ? (
                        <Badge size="sm" variant="warning">
                          suppressed
                        </Badge>
                      ) : null}
                      <span className="flex items-center gap-1 text-2xs text-muted-foreground">
                        <Clock aria-hidden className="size-3" />
                        <span title={formatDateTime(version.effective_from ?? version.created_at)}>
                          effective {formatRelative(version.effective_from ?? version.created_at)}
                        </span>
                      </span>
                      <span className="flex items-center gap-1 text-2xs text-muted-foreground">
                        <User aria-hidden className="size-3" />
                        {version.created_by_email ?? "system"}
                      </span>
                    </div>

                    <div className="mt-1.5">
                      <ParamSet
                        params={version.params_json}
                        previous={previous?.params_json}
                        fields={fields}
                      />
                    </div>

                    {version.priority_weight !== null ||
                    version.min_opportunity_amount !== null ? (
                      <p className="mt-1 flex flex-wrap gap-x-3 text-2xs text-faint-foreground">
                        {version.priority_weight !== null ? (
                          <span>priority weight {version.priority_weight}</span>
                        ) : null}
                        {version.min_opportunity_amount !== null ? (
                          <span>
                            min opportunity{" "}
                            <Money value={version.min_opportunity_amount} variant="compact" />
                          </span>
                        ) : null}
                      </p>
                    ) : null}

                    {version.superseded_by_id ? (
                      <p className="mt-1 font-mono text-2xs text-faint-foreground">
                        superseded_by {version.superseded_by_id.slice(0, 8)}…
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ol>
        </section>
      ))}
    </div>
  );
}
