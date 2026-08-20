"use client";

/**
 * "What would saving this actually do?" — README Demo Scenario 5.
 *
 * The backend resolves the hypothetical config, re-runs the real pipeline in
 * memory over every affected investor's latest snapshot and diffs the two
 * results. **Nothing is persisted**: no analysis run, no insight, no config
 * version. This component's first job is to say so unambiguously; its second is
 * to show the four things an admin actually needs before committing — insights
 * resolved, insights added, how the severity mix moves, and which clients'
 * health scores move.
 */
import * as React from "react";
import {
  ArrowRight,
  CircleAlert,
  Eye,
  Minus,
  Plus,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
} from "lucide-react";
import { cn } from "@/lib/utils";
import {
  formatPp,
  formatScopeLabel,
  formatScore,
  humanise,
  shortFingerprint,
} from "@/lib/format";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  Table,
  TableBody,
  TableCell,
  TableEmptyRow,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from "@/components/ui/table";
import { Money } from "@/components/common/money";
import { EmptyState, ErrorState } from "@/components/common/states";
import { StatTile } from "@/components/common/stat-tile";
import { TableSkeleton } from "@/components/common/skeletons";
import { SEVERITY_ORDER, healthMeta, severityMeta } from "@/lib/severity";
import type { Severity } from "@/types/enums";
import type { Dict, PreviewImpactDto } from "./contracts";
import { describeParamValue, paramValuesEqual, type ParamField } from "./param-schema";

// ---------------------------------------------------------------------------
// Severity mix delta
// ---------------------------------------------------------------------------
type SeverityDelta = Record<Severity, number>;

function emptyDelta(): SeverityDelta {
  return { critical: 0, high: 0, medium: 0, low: 0 };
}

/**
 * The mix movement, derived from the per-investor diff: a resolved insight
 * removes one from its band, an added insight adds one, and a re-banded insight
 * moves between two.
 */
function severityMixDelta(preview: PreviewImpactDto): SeverityDelta {
  const delta = emptyDelta();
  for (const investor of preview.per_investor) {
    for (const insight of investor.insights_resolved) {
      delta[insight.severity] = (delta[insight.severity] ?? 0) - 1;
    }
    for (const insight of investor.insights_added) {
      delta[insight.severity] = (delta[insight.severity] ?? 0) + 1;
    }
    for (const change of investor.severity_changes) {
      delta[change.severity_before] = (delta[change.severity_before] ?? 0) - 1;
      delta[change.severity_after] = (delta[change.severity_after] ?? 0) + 1;
    }
  }
  return delta;
}

function DeltaNumber({ value, invert = false }: { value: number; invert?: boolean }) {
  if (value === 0) {
    return <span className="text-faint-foreground tabular-nums">—</span>;
  }
  const good = invert ? value < 0 : value > 0;
  return (
    <span
      className={cn(
        "inline-flex items-center gap-0.5 font-medium tabular-nums",
        good ? "text-opportunity" : "text-severity-high",
      )}
    >
      {value > 0 ? <Plus aria-hidden className="size-3" /> : <Minus aria-hidden className="size-3" />}
      {Math.abs(value)}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Param diff
// ---------------------------------------------------------------------------
export function ParamDiffList({
  before,
  after,
  fields,
  className,
}: {
  before: Dict;
  after: Dict;
  fields: ParamField[];
  className?: string;
}) {
  const byKey = React.useMemo(
    () => new Map(fields.map((field) => [field.key, field])),
    [fields],
  );

  const keys = React.useMemo(() => {
    const all = new Set([...Object.keys(before), ...Object.keys(after)]);
    return [...all].filter((key) => !paramValuesEqual(before[key], after[key])).sort();
  }, [before, after]);

  if (keys.length === 0) {
    return (
      <p className={cn("text-xs text-muted-foreground", className)}>
        No parameter values change at this scope.
      </p>
    );
  }

  return (
    <ul className={cn("flex flex-col gap-1", className)}>
      {keys.map((key) => {
        const field = byKey.get(key);
        return (
          <li key={key} className="flex flex-wrap items-center gap-2 text-xs">
            <code className="font-mono text-2xs text-muted-foreground">{key}</code>
            <span className="tabular-nums text-faint-foreground line-through">
              {describeParamValue(field, before[key])}
            </span>
            <ArrowRight aria-hidden className="size-3 text-faint-foreground" />
            <span className="font-medium tabular-nums">
              {describeParamValue(field, after[key])}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

// ---------------------------------------------------------------------------
// The preview
// ---------------------------------------------------------------------------
export interface ThresholdImpactPreviewProps {
  preview?: PreviewImpactDto;
  isPending?: boolean;
  error?: unknown;
  fields: ParamField[];
  /** `compact` drops the per-investor table — used inside the confirm dialog. */
  variant?: "full" | "compact";
  className?: string;
}

export function ThresholdImpactPreview({
  preview,
  isPending,
  error,
  fields,
  variant = "full",
  className,
}: ThresholdImpactPreviewProps) {
  if (isPending) {
    return (
      <div className={cn("flex flex-col gap-3", className)}>
        <TableSkeleton rows={3} columns={4} />
      </div>
    );
  }

  if (error) {
    return (
      <ErrorState
        error={error}
        title="Could not compute the impact"
        description="The preview re-runs the engine in memory. If the analysis service is down, save is still possible — but you would be committing blind."
        className={className}
      />
    );
  }

  if (!preview) {
    return (
      <EmptyState
        icon={<Eye aria-hidden className="size-6" />}
        title="No preview yet"
        description="Change a threshold and run the preview to see how many insights would resolve, how many would appear, and which clients' health scores move. Nothing is saved until you commit."
        className={className}
      />
    );
  }

  const mix = severityMixDelta(preview);
  const amountDelta =
    preview.total_amount_at_risk_delta ||
    preview.total_amount_at_risk_after - preview.total_amount_at_risk_before;

  const movers = [...preview.per_investor]
    .filter(
      (investor) =>
        investor.insights_resolved.length > 0 ||
        investor.insights_added.length > 0 ||
        investor.severity_changes.length > 0 ||
        (investor.health_score_delta ?? 0) !== 0,
    )
    .sort((a, b) => Math.abs(b.health_score_delta ?? 0) - Math.abs(a.health_score_delta ?? 0));

  return (
    <div className={cn("flex flex-col gap-4", className)}>
      <Alert
        variant="info"
        icon={<Eye aria-hidden className="size-4" />}
        title="Preview only — nothing has been saved"
      >
        The engine was re-run in memory against {preview.investors_evaluated} of{" "}
        {preview.investors_in_scope} investors in{" "}
        <span className="font-medium">{formatScopeLabel(preview.scope_label)}</span>. No analysis
        run, insight or config version was written. Saving creates a new config version and the
        change takes effect on the next run.
      </Alert>

      {preview.summary ? (
        <p className="text-sm font-medium">{preview.summary}</p>
      ) : (
        <p className="text-sm font-medium">
          {preview.insights_resolved} insight{preview.insights_resolved === 1 ? "" : "s"} would
          resolve, {preview.insights_added} would appear, {preview.severity_changes_count} would
          change severity.
        </p>
      )}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <StatTile
          label="Insights resolved"
          value={preview.insights_resolved}
          valueClassName="text-opportunity"
          icon={<ShieldCheck aria-hidden className="size-4" />}
          hint="Would stop firing under the new threshold"
        />
        <StatTile
          label="Insights added"
          value={preview.insights_added}
          valueClassName={preview.insights_added > 0 ? "text-severity-high" : undefined}
          icon={<CircleAlert aria-hidden className="size-4" />}
          hint="Would newly breach"
        />
        <StatTile
          label="Severity changes"
          value={preview.severity_changes_count}
          hint="Same finding, different band"
        />
        <StatTile
          label="₹ at risk"
          value={<Money value={preview.total_amount_at_risk_after} variant="compact" />}
          valueClassName={amountDelta > 0 ? "text-severity-high" : "text-opportunity"}
          hint={
            <>
              from <Money value={preview.total_amount_at_risk_before} variant="compact" /> ·{" "}
              <Money value={amountDelta} variant="compact" signed />
            </>
          }
          icon={
            amountDelta > 0 ? (
              <TrendingUp aria-hidden className="size-4" />
            ) : (
              <TrendingDown aria-hidden className="size-4" />
            )
          }
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        {/* Severity mix delta */}
        <div className="rounded-card border border-border bg-surface p-3">
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            Severity mix delta
          </p>
          <ul className="mt-2 flex flex-col gap-1.5">
            {SEVERITY_ORDER.map((severity) => {
              const meta = severityMeta(severity);
              const value = mix[severity] ?? 0;
              return (
                <li key={severity} className="flex items-center gap-2 text-xs">
                  <span aria-hidden className={cn("size-2 rounded-full", meta.dotClass)} />
                  <span className="w-16 text-muted-foreground">{meta.label}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-3">
                    <div
                      className={cn("h-full rounded-full", meta.barClass)}
                      style={{
                        width: `${Math.min(100, Math.abs(value) * 20)}%`,
                        marginLeft: value < 0 ? "auto" : undefined,
                        opacity: value === 0 ? 0.25 : 1,
                      }}
                    />
                  </div>
                  <DeltaNumber value={value} invert />
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-2xs text-faint-foreground">
            Negative is fewer insights in that band. A threshold loosening usually moves findings
            down a band rather than clearing them outright.
          </p>
        </div>

        {/* Scope rollup */}
        <div className="rounded-card border border-border bg-surface p-3">
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            Scope rollup
          </p>
          <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
            <div>
              <dt className="text-faint-foreground">Investors in scope</dt>
              <dd className="font-medium tabular-nums">{preview.investors_in_scope}</dd>
            </div>
            <div>
              <dt className="text-faint-foreground">Evaluated</dt>
              <dd className="font-medium tabular-nums">
                {preview.investors_evaluated}
                {preview.investors_skipped > 0 ? (
                  <span className="ml-1 text-faint-foreground">
                    ({preview.investors_skipped} skipped)
                  </span>
                ) : null}
              </dd>
            </div>
            <div>
              <dt className="text-faint-foreground">Net insight change</dt>
              <dd className="font-medium">
                <DeltaNumber value={preview.net_insight_change} invert />
              </dd>
            </div>
            <div>
              <dt className="text-faint-foreground">Avg health movement</dt>
              <dd
                className={cn(
                  "font-medium tabular-nums",
                  preview.average_health_score_delta > 0
                    ? "text-opportunity"
                    : preview.average_health_score_delta < 0
                      ? "text-severity-high"
                      : undefined,
                )}
              >
                {preview.average_health_score_delta > 0 ? "+" : ""}
                {formatScore(preview.average_health_score_delta)}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-faint-foreground">Config fingerprint</dt>
              <dd className="flex items-center gap-1.5 font-mono text-2xs">
                <span className="text-faint-foreground">
                  {shortFingerprint(preview.config_fingerprint_before)}
                </span>
                <ArrowRight aria-hidden className="size-3 text-faint-foreground" />
                <span className="font-medium">
                  {shortFingerprint(preview.config_fingerprint_after)}
                </span>
              </dd>
            </div>
          </dl>

          <Separator className="my-2.5" />
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            Parameter change
          </p>
          <ParamDiffList
            className="mt-1.5"
            before={preview.params_before}
            after={preview.params_after}
            fields={fields}
          />
        </div>
      </div>

      {preview.warnings.length > 0 ? (
        <Alert variant="warning" title="Preview caveats">
          <ul className="list-inside list-disc">
            {preview.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </Alert>
      ) : null}

      {variant === "full" ? (
        <div className="flex flex-col gap-2">
          <p className="text-2xs font-medium tracking-wide text-muted-foreground uppercase">
            Health score movement per investor
          </p>
          <TableWrapper>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Client</TableHead>
                  <TableHead>Profile</TableHead>
                  <TableHead numeric>Insights</TableHead>
                  <TableHead numeric>Health</TableHead>
                  <TableHead numeric>₹ at risk</TableHead>
                  <TableHead>What changes</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {movers.length === 0 ? (
                  <TableEmptyRow colSpan={6}>
                    <EmptyState
                      variant="bare"
                      title="No client outcome changes"
                      description="The new threshold resolves to the same findings for every investor in scope."
                    />
                  </TableEmptyRow>
                ) : (
                  movers.map((investor) => {
                    const delta = investor.health_score_delta ?? 0;
                    const after = investor.health_score_after;
                    return (
                      <TableRow key={investor.investor_id}>
                        <TableCell>
                          <span className="font-medium">{investor.full_name}</span>
                          <span className="block text-2xs text-faint-foreground">
                            {investor.client_code}
                          </span>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {humanise(investor.risk_category)} ·{" "}
                          {investor.segment === "HNI" ? "HNI" : humanise(investor.segment)}
                        </TableCell>
                        <TableCell numeric className="text-xs">
                          <span className="text-faint-foreground">{investor.insights_before}</span>
                          <ArrowRight
                            aria-hidden
                            className="mx-1 inline size-3 text-faint-foreground"
                          />
                          <span className="font-medium">{investor.insights_after}</span>
                        </TableCell>
                        <TableCell numeric className="text-xs">
                          {after === null ? (
                            <span className="text-faint-foreground">—</span>
                          ) : (
                            <>
                              <span className={cn("font-medium", healthMeta(after).textClass)}>
                                {formatScore(after)}
                              </span>
                              <span
                                className={cn(
                                  "ml-1 text-2xs tabular-nums",
                                  delta > 0
                                    ? "text-opportunity"
                                    : delta < 0
                                      ? "text-severity-high"
                                      : "text-faint-foreground",
                                )}
                              >
                                ({delta > 0 ? "+" : ""}
                                {formatScore(delta)})
                              </span>
                            </>
                          )}
                        </TableCell>
                        <TableCell numeric className="text-xs">
                          <Money value={investor.amount_at_risk_after} variant="compact" />
                          <span className="block text-2xs text-faint-foreground">
                            was <Money value={investor.amount_at_risk_before} variant="compact" />
                          </span>
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-wrap gap-1">
                            {investor.insights_resolved.map((insight) => (
                              <Badge
                                key={`r-${insight.insight_fingerprint}`}
                                size="sm"
                                variant="success"
                              >
                                resolved · {insight.dimension_value || insight.rule_code}
                              </Badge>
                            ))}
                            {investor.insights_added.map((insight) => (
                              <Badge
                                key={`a-${insight.insight_fingerprint}`}
                                size="sm"
                                variant="severity"
                                className={severityMeta(insight.severity).badgeClass}
                              >
                                new · {insight.dimension_value || insight.rule_code}
                              </Badge>
                            ))}
                            {investor.severity_changes.map((change) => (
                              <Badge
                                key={`s-${change.insight_fingerprint}`}
                                size="sm"
                                variant="severity"
                                className={severityMeta(change.severity_after).badgeClass}
                              >
                                {severityMeta(change.severity_before).label} →{" "}
                                {severityMeta(change.severity_after).label}
                                {change.threshold_before !== change.threshold_after ? (
                                  <span className="ml-1 text-2xs opacity-80">
                                    {formatPp(change.threshold_after - change.threshold_before)}
                                  </span>
                                ) : null}
                              </Badge>
                            ))}
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableWrapper>
        </div>
      ) : null}
    </div>
  );
}
