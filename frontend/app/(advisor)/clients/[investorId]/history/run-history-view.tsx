"use client";

import * as React from "react";
import { ArrowRight, GitCompare, History } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/select";
import { Tooltip } from "@/components/ui/tooltip";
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
import { StatTile, DataPoint } from "@/components/common/stat-tile";
import { Money } from "@/components/common/money";
import { EmptyState, ErrorState } from "@/components/common/states";
import { PageSkeleton, TableSkeleton } from "@/components/common/skeletons";
import { SeverityPill } from "@/components/insights/severity-pill";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { useAnalysisHistory, useRunComparison } from "@/hooks/use-analysis-run";
import { useFiltersStore } from "@/store/filters-store";
import { SEVERITY_ORDER, healthMeta, severityMeta } from "@/lib/severity";
import {
  formatDateTime,
  formatDuration,
  formatScore,
  humanise,
  shortFingerprint,
  toNum,
} from "@/lib/format";
import { RUN_STATUS } from "@/types/enums";
import type { AnalysisRun, RunComparisonDelta } from "@/types/analysis";

const CHANGE_TONE: Record<RunComparisonDelta["change"], "danger" | "success" | "warning" | "neutral"> = {
  added: "danger",
  removed: "success",
  severity_changed: "warning",
  amount_changed: "warning",
  unchanged: "neutral",
};

const CHANGE_LABEL: Record<RunComparisonDelta["change"], string> = {
  added: "New",
  removed: "Resolved",
  severity_changed: "Severity changed",
  amount_changed: "Amount changed",
  unchanged: "Unchanged",
};

function runLabel(run: AnalysisRun): string {
  return `${formatDateTime(run.completed_at ?? run.started_at)} · ${shortFingerprint(run.config_fingerprint)}`;
}

export function RunHistoryView({ investorId }: { investorId: string }) {
  const { portfolioId } = useClientPortfolio(investorId);
  const compareRunId = useFiltersStore((state) => state.compareRunId);
  const setCompareRunId = useFiltersStore((state) => state.setCompareRunId);
  const [afterRunId, setAfterRunId] = React.useState<string | null>(null);

  const historyQuery = useAnalysisHistory(
    { portfolio_id: portfolioId, limit: 30 },
    { enabled: Boolean(portfolioId) },
  );

  const runs = React.useMemo(
    () => (historyQuery.data ?? []).filter((run) => run.status === RUN_STATUS.SUCCESS),
    [historyQuery.data],
  );

  // Default to the two most recent successful runs — the config-change demo.
  const after = afterRunId ?? runs[0]?.id ?? null;
  const before = compareRunId ?? runs[1]?.id ?? null;

  const comparison = useRunComparison(before ?? undefined, after ?? undefined);
  const data = comparison.data;

  if (historyQuery.isError) {
    return (
      <ErrorState
        error={historyQuery.error}
        title="Run history could not be loaded"
        onRetry={() => void historyQuery.refetch()}
      />
    );
  }

  if (historyQuery.isLoading) return <PageSkeleton />;

  if (runs.length === 0) {
    return (
      <EmptyState
        title="No completed runs yet"
        description="Run an analysis on this client to start building a history you can compare against."
        icon={<History aria-hidden className="size-6" />}
      />
    );
  }

  const healthDelta = data
    ? toNum(data.after.health_score ?? 0) - toNum(data.before.health_score ?? 0)
    : 0;
  const countDelta = data ? data.after.insights_count - data.before.insights_count : 0;

  return (
    <div className="flex flex-col gap-4">
      {/* ---- Run pickers ---- */}
      <Card>
        <CardHeader>
          <CardTitle>Compare two runs</CardTitle>
          <CardDescription>
            Analysis output is immutable per run, so this diff is exact: same
            snapshot, different resolved config.
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-wrap items-end gap-3">
          <label className="flex flex-col gap-1">
            <span className="text-2xs tracking-wide text-faint-foreground uppercase">
              Before
            </span>
            <Select
              selectSize="sm"
              className="w-64"
              value={before ?? ""}
              onChange={(event) => setCompareRunId(event.target.value || null)}
              placeholder="Choose a run"
              options={runs.map((run) => ({ value: run.id, label: runLabel(run) }))}
            />
          </label>
          <ArrowRight aria-hidden className="mb-2 size-4 text-faint-foreground" />
          <label className="flex flex-col gap-1">
            <span className="text-2xs tracking-wide text-faint-foreground uppercase">
              After
            </span>
            <Select
              selectSize="sm"
              className="w-64"
              value={after ?? ""}
              onChange={(event) => setAfterRunId(event.target.value || null)}
              placeholder="Choose a run"
              options={runs.map((run) => ({ value: run.id, label: runLabel(run) }))}
            />
          </label>
        </CardContent>
      </Card>

      {!before || !after ? (
        <EmptyState
          title="Pick two runs"
          description="Choose a run on each side to see what a threshold change did."
          icon={<GitCompare aria-hidden className="size-6" />}
        />
      ) : comparison.isError ? (
        <ErrorState
          error={comparison.error}
          title="The comparison could not be loaded"
          onRetry={() => void comparison.refetch()}
        />
      ) : comparison.isLoading || !data ? (
        <TableSkeleton rows={6} columns={5} />
      ) : (
        <>
          {/* ---- Headline deltas ---- */}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label="Insights"
              value={`${data.before.insights_count} → ${data.after.insights_count}`}
              hint={countDelta === 0 ? "No change" : `${countDelta > 0 ? "+" : ""}${countDelta}`}
              valueClassName={cn(
                countDelta > 0 && "text-severity-high",
                countDelta < 0 && "text-opportunity",
              )}
            />
            <StatTile
              label="Health score"
              value={`${formatScore(data.before.health_score ?? 0, 0)} → ${formatScore(data.after.health_score ?? 0, 0)}`}
              hint={healthDelta === 0 ? "No movement" : `${healthDelta > 0 ? "+" : ""}${formatScore(healthDelta, 0)} points`}
              valueClassName={healthMeta(data.after.health_score).textClass}
            />
            <StatTile label="Resolved" value={data.insights_resolved} valueClassName="text-opportunity" />
            <StatTile label="Newly raised" value={data.insights_added} valueClassName="text-severity-high" />
          </div>

          {/* ---- Severity mix + fingerprints ---- */}
          <div className="grid gap-3 lg:grid-cols-2">
            <Card>
              <CardHeader>
                <CardTitle>Severity mix</CardTitle>
              </CardHeader>
              <CardContent>
                <ul className="flex flex-col gap-2">
                  {SEVERITY_ORDER.map((severity) => {
                    const meta = severityMeta(severity);
                    const beforeCount = data.before.counts_by_severity?.[severity] ?? 0;
                    const afterCount = data.after.counts_by_severity?.[severity] ?? 0;
                    const delta = afterCount - beforeCount;
                    return (
                      <li key={severity} className="flex items-center gap-3 text-xs">
                        <SeverityPill severity={severity} size="sm" className="w-20 shrink-0" />
                        <span className="w-8 text-right tabular-nums text-muted-foreground">
                          {beforeCount}
                        </span>
                        <ArrowRight aria-hidden className="size-3 text-faint-foreground" />
                        <span className={cn("w-8 tabular-nums font-medium", meta.textClass)}>
                          {afterCount}
                        </span>
                        <span className="flex-1 text-2xs text-faint-foreground">
                          {delta === 0 ? "no change" : `${delta > 0 ? "+" : ""}${delta}`}
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Configuration on each side</CardTitle>
                <CardDescription>
                  A different fingerprint means a different resolved threshold set —
                  that is what makes the numbers reproducible.
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4 sm:grid-cols-2">
                {[data.before, data.after].map((side, index) => (
                  <div key={index} className="flex flex-col gap-2">
                    <span className="text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                      {index === 0 ? "Before" : "After"}
                    </span>
                    <Tooltip content={side.run.config_fingerprint}>
                      <span className="font-mono text-sm">
                        {shortFingerprint(side.run.config_fingerprint)}
                      </span>
                    </Tooltip>
                    <DataPoint
                      label="Completed"
                      value={formatDateTime(side.run.completed_at ?? side.run.started_at)}
                      hint={
                        side.run.duration_ms
                          ? `Took ${formatDuration(side.run.duration_ms)}`
                          : undefined
                      }
                    />
                    <DataPoint
                      label="At risk"
                      value={<Money value={side.total_amount_at_risk} variant="compact" />}
                      hint={humanise(side.run.trigger_type)}
                    />
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>

          {/* ---- Per-insight deltas ---- */}
          <Card>
            <CardHeader>
              <CardTitle>What changed, finding by finding</CardTitle>
              <CardDescription>
                Matched on `insight_fingerprint`, the same key the engine uses to carry
                advisor decisions across re-runs.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <TableWrapper>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Change</TableHead>
                      <TableHead>Finding</TableHead>
                      <TableHead>Before</TableHead>
                      <TableHead>After</TableHead>
                      <TableHead className="text-right">Affected</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {data.deltas.length === 0 ? (
                      <TableEmptyRow colSpan={5}>
                        <span className="text-xs text-muted-foreground">
                          Nothing differs between these two runs.
                        </span>
                      </TableEmptyRow>
                    ) : (
                      data.deltas.map((delta, index) => (
                        <TableRow key={`${delta.insight_fingerprint}-${index}`}>
                          <TableCell>
                            <Badge size="sm" variant={CHANGE_TONE[delta.change]}>
                              {CHANGE_LABEL[delta.change]}
                            </Badge>
                          </TableCell>
                          <TableCell className="max-w-[320px]">
                            <span className="block truncate text-xs font-medium">
                              {delta.title}
                            </span>
                            <span className="block truncate font-mono text-2xs text-faint-foreground">
                              {String(delta.rule_code)}
                            </span>
                          </TableCell>
                          <TableCell>
                            {delta.before ? (
                              <SeverityPill severity={delta.before.severity} size="sm" />
                            ) : (
                              <span className="text-2xs text-faint-foreground">—</span>
                            )}
                          </TableCell>
                          <TableCell>
                            {delta.after ? (
                              <SeverityPill severity={delta.after.severity} size="sm" />
                            ) : (
                              <span className="text-2xs text-faint-foreground">—</span>
                            )}
                          </TableCell>
                          <TableCell className="text-right">
                            <Money
                              value={
                                delta.after?.affected_amount ??
                                delta.before?.affected_amount ??
                                0
                              }
                              variant="compact"
                              withTooltip
                            />
                          </TableCell>
                        </TableRow>
                      ))
                    )}
                  </TableBody>
                </Table>
              </TableWrapper>
            </CardContent>
          </Card>
        </>
      )}

      {/* ---- Full run history ---- */}
      <Card>
        <CardHeader>
          <CardTitle>Run history</CardTitle>
        </CardHeader>
        <CardContent>
          <TableWrapper>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Completed</TableHead>
                  <TableHead>Trigger</TableHead>
                  <TableHead>Config</TableHead>
                  <TableHead className="text-right">Insights</TableHead>
                  <TableHead className="text-right">Health</TableHead>
                  <TableHead className="text-right">At risk</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.map((run) => (
                  <TableRow key={run.id}>
                    <TableCell className="whitespace-nowrap">
                      {formatDateTime(run.completed_at ?? run.started_at)}
                    </TableCell>
                    <TableCell>{humanise(run.trigger_type)}</TableCell>
                    <TableCell>
                      <Tooltip content={run.config_fingerprint}>
                        <span className="font-mono text-2xs">
                          {shortFingerprint(run.config_fingerprint)}
                        </span>
                      </Tooltip>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {run.insights_count}
                    </TableCell>
                    <TableCell
                      className={cn("text-right tabular-nums", healthMeta(run.health_score).textClass)}
                    >
                      {run.health_score == null ? "—" : formatScore(run.health_score, 0)}
                    </TableCell>
                    <TableCell className="text-right">
                      <Money value={run.total_amount_at_risk} variant="compact" withTooltip />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableWrapper>
        </CardContent>
      </Card>
    </div>
  );
}
