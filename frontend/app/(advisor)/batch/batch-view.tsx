"use client";

import * as React from "react";
import { AlertTriangle, Layers, Play, Sparkles, Wallet } from "lucide-react";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/common/page-header";
import { StatTile } from "@/components/common/stat-tile";
import { Disclaimer } from "@/components/common/disclaimer";
import { EmptyState, ErrorState } from "@/components/common/states";
import { StatRowSkeleton, TableSkeleton } from "@/components/common/skeletons";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Select } from "@/components/ui/select";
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
import { SeverityPill } from "@/components/insights/severity-pill";
import { useBatchRun, useBatchRuns, useTriggerBatch } from "@/hooks/use-batch";
import { useSession } from "@/hooks/use-session";
import { SEVERITY_ORDER } from "@/lib/severity";
import { formatCompactRupees, formatDateTime, humanise, toNum } from "@/lib/format";
import { BATCH_SCOPE, BATCH_STATUS, type BatchScope } from "@/types/enums";

const STATUS_TONE: Record<string, "info" | "success" | "warning" | "danger"> = {
  [BATCH_STATUS.QUEUED]: "info",
  [BATCH_STATUS.RUNNING]: "info",
  [BATCH_STATUS.SUCCESS]: "success",
  [BATCH_STATUS.PARTIAL]: "warning",
  [BATCH_STATUS.FAILED]: "danger",
};

export function BatchView() {
  const { isAdmin } = useSession();
  const [scope, setScope] = React.useState<BatchScope>(BATCH_SCOPE.MY_BOOK);
  const [activeId, setActiveId] = React.useState<string | null>(null);

  const trigger = useTriggerBatch();
  const runsQuery = useBatchRuns({ limit: 10 });
  const runs = runsQuery.data ?? [];
  const selectedId = activeId ?? runs[0]?.id ?? null;
  const runQuery = useBatchRun(selectedId ?? undefined);
  const run = runQuery.data ?? runs.find((item) => item.id === selectedId);

  const summary = run?.summary_json;
  const inFlight =
    run?.status === BATCH_STATUS.QUEUED || run?.status === BATCH_STATUS.RUNNING;
  const progress =
    run && run.investor_count > 0
      ? ((run.completed_count + run.failed_count) / run.investor_count) * 100
      : 0;

  const scopeOptions = [
    { value: BATCH_SCOPE.MY_BOOK, label: "My book" },
    ...(isAdmin ? [{ value: BATCH_SCOPE.FIRM, label: "Whole firm" }] : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Analysis"
        title="Book opportunities"
        description="Fan the engine out over every client's latest snapshot, then read the rollup: where the idle cash is, and who is breaching which limit."
        actions={
          <div className="flex items-center gap-2">
            <Select
              aria-label="Batch scope"
              selectSize="sm"
              className="w-36"
              value={scope}
              onChange={(event) => setScope(event.target.value as BatchScope)}
              options={scopeOptions}
            />
            <Button
              size="sm"
              loading={trigger.isPending}
              onClick={() =>
                trigger.mutate(
                  { scope },
                  { onSuccess: (created) => setActiveId(created.id) },
                )
              }
            >
              <Play aria-hidden />
              Run batch
            </Button>
          </div>
        }
      />

      {trigger.isError ? (
        <ErrorState
          variant="bare"
          error={trigger.error}
          title="The batch run could not be started"
        />
      ) : null}

      {runsQuery.isError ? (
        <ErrorState
          error={runsQuery.error}
          title="Batch history could not be loaded"
          onRetry={() => void runsQuery.refetch()}
        />
      ) : runsQuery.isLoading ? (
        <StatRowSkeleton />
      ) : !run ? (
        <EmptyState
          title="No batch run yet"
          description="Run one across your book to see where the rupees are — idle cash, sector breaches and allocation drift, aggregated."
          icon={<Layers aria-hidden className="size-6" />}
        />
      ) : (
        <>
          {/* ---- Progress ---- */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                {`${humanise(run.scope)} run`}
                <Badge size="sm" variant={STATUS_TONE[run.status] ?? "neutral"}>
                  {humanise(run.status)}
                </Badge>
              </CardTitle>
              <CardDescription>
                {`${run.completed_count} of ${run.investor_count} clients analysed`}
                {run.failed_count > 0 ? ` · ${run.failed_count} failed` : ""}
                {run.completed_at ? ` · finished ${formatDateTime(run.completed_at)}` : ""}
              </CardDescription>
            </CardHeader>
            <CardContent>
              <Progress
                value={progress}
                indicatorClassName={inFlight ? "bg-primary" : "bg-opportunity"}
                label="Batch progress"
              />
            </CardContent>
          </Card>

          {/* ---- Rollup ---- */}
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label="At risk across the book"
              value={formatCompactRupees(summary?.total_amount_at_risk ?? 0)}
              icon={<AlertTriangle aria-hidden className="size-4" />}
              valueClassName="text-risk"
            />
            <StatTile
              label="Opportunity"
              value={formatCompactRupees(summary?.total_opportunity_amount ?? 0)}
              icon={<Sparkles aria-hidden className="size-4" />}
              valueClassName="text-opportunity"
            />
            <StatTile
              label="Idle cash"
              value={formatCompactRupees(summary?.total_idle_cash ?? 0)}
              icon={<Wallet aria-hidden className="size-4" />}
              hint={
                summary?.clients_with_idle_cash
                  ? `across ${summary.clients_with_idle_cash} clients`
                  : "No client is over the idle-cash threshold"
              }
            />
            <StatTile
              label="Breaching allocation"
              value={summary?.clients_breaching_allocation ?? 0}
              hint="Clients outside their model band"
            />
          </div>

          {summary?.counts_by_severity ? (
            <Card>
              <CardHeader>
                <CardTitle>Severity mix across the book</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-4">
                {SEVERITY_ORDER.map((severity) => (
                  <span key={severity} className="flex items-center gap-2">
                    <SeverityPill severity={severity} size="sm" />
                    <span className="text-sm font-semibold tabular-nums">
                      {summary.counts_by_severity?.[severity] ?? 0}
                    </span>
                  </span>
                ))}
              </CardContent>
            </Card>
          ) : null}

          {/* ---- Top rules ---- */}
          <Card>
            <CardHeader>
              <CardTitle>Which rules fired most</CardTitle>
              <CardDescription>
                Ranked by clients affected. This is where a threshold conversation with
                the admin usually starts.
              </CardDescription>
            </CardHeader>
            <CardContent>
              {runQuery.isLoading ? (
                <TableSkeleton rows={5} columns={4} />
              ) : (
                <TableWrapper>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Rule</TableHead>
                        <TableHead className="text-right">Clients</TableHead>
                        <TableHead className="text-right">Findings</TableHead>
                        <TableHead className="text-right">Amount</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {(summary?.top_rules ?? []).length === 0 ? (
                        <TableEmptyRow colSpan={4}>
                          <span className="text-xs text-muted-foreground">
                            {inFlight
                              ? "The rollup appears when the batch finishes."
                              : "No rule fired across this scope."}
                          </span>
                        </TableEmptyRow>
                      ) : (
                        (summary?.top_rules ?? []).map((rule) => (
                          <TableRow key={String(rule.rule_code)}>
                            <TableCell>
                              <span className="block text-xs font-medium">
                                {rule.label ?? humanise(String(rule.rule_code))}
                              </span>
                              <span className="block font-mono text-2xs text-faint-foreground">
                                {String(rule.rule_code)}
                              </span>
                            </TableCell>
                            <TableCell className="text-right tabular-nums">
                              {rule.affected_investors}
                            </TableCell>
                            <TableCell className="text-right tabular-nums">
                              {rule.fired_count}
                            </TableCell>
                            <TableCell
                              className={cn(
                                "text-right",
                                toNum(rule.total_amount) > 0 && "font-medium",
                              )}
                            >
                              <Money value={rule.total_amount} variant="compact" withTooltip />
                            </TableCell>
                          </TableRow>
                        ))
                      )}
                    </TableBody>
                  </Table>
                </TableWrapper>
              )}
            </CardContent>
          </Card>
        </>
      )}

      {/* ---- Previous runs ---- */}
      {runs.length > 1 ? (
        <Card>
          <CardHeader>
            <CardTitle>Previous batch runs</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y divide-border">
              {runs.map((item) => (
                <li key={item.id} className="flex items-center gap-3 py-2 first:pt-0 last:pb-0">
                  <button
                    type="button"
                    onClick={() => setActiveId(item.id)}
                    className={cn(
                      "min-w-0 flex-1 truncate text-left text-xs hover:underline",
                      item.id === selectedId && "font-medium",
                    )}
                  >
                    {`${humanise(item.scope)} · ${formatDateTime(item.completed_at ?? item.started_at)}`}
                  </button>
                  <Badge size="sm" variant={STATUS_TONE[item.status] ?? "neutral"}>
                    {humanise(item.status)}
                  </Badge>
                  <span className="w-24 shrink-0 text-right text-2xs tabular-nums text-muted-foreground">
                    {`${item.completed_count}/${item.investor_count}`}
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}

      <Disclaimer variant="block" />
    </div>
  );
}
