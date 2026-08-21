"use client";

/**
 * Client detail: the goal, the odds, what would move them, and what the rules
 * found.
 *
 * The run id is resolved from the triage queue rather than a dedicated
 * "latest run for this investor" endpoint, which does not exist. The queue is a
 * single call over a small book, so this costs one extra request and no backend
 * change. If the book ever grows past a few hundred clients this wants a real
 * endpoint.
 */

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";

import { CandidateActionCard, InsightCard } from "@/components/action-card";
import { CasUploadModal } from "@/components/cas-upload-modal";
import { WhatIfSimulator } from "@/components/what-if-simulator";
import { FundOverlapPanel } from "@/components/fund-overlap-panel";
import { GoalProbabilityHeadline } from "@/components/goal-probability";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
  Stat,
} from "@/components/ui";
import { api } from "@/lib/api-client";
import { formatDate, formatRupeesCompact, formatPercent } from "@/lib/format";
import { useApi } from "@/lib/use-api";
import type { TriageQueueItem } from "@/lib/types";

export default function ClientDetailPage() {
  const params = useParams<{ id: string }>();
  const investorId = params.id;
  const [isCasModalOpen, setIsCasModalOpen] = useState(false);

  const queue = useApi(() => api.triageQueue(), [investorId]);
  const insights = useApi(() => api.insights(investorId), [investorId]);

  const entry: TriageQueueItem | undefined = queue.data
    ? [...queue.data.ranked, ...queue.data.unranked].find(
        (item) => item.investor_id === investorId,
      )
    : undefined;

  const runId = entry?.analysis_run_id ?? null;
  const run = useApi(
    () => (runId ? api.analysisRun(runId) : Promise.resolve(null)),
    [runId],
  );

  const handleReloadAll = () => {
    queue.reload();
    insights.reload();
    if (run.reload) run.reload();
  };

  if (queue.loading) return <LoadingState label="Loading client…" />;
  if (queue.error) return <ErrorState message={queue.error} onRetry={queue.reload} />;

  if (!entry) {
    return (
      <EmptyState
        title="Client not found"
        description="This client is not in your book, or has not been analysed yet."
        action={
          <Link href="/queue" className="text-sm font-medium text-slate-900 hover:underline">
            Back to the queue
          </Link>
        }
      />
    );
  }

  const projection = run.data?.projection ?? null;
  const candidates = projection?.candidates ?? [];
  const eligible = candidates.filter((candidate) => candidate.is_eligible);
  const rejected = candidates.filter((candidate) => !candidate.is_eligible);

  return (
    <div className="space-y-5">
      <header className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
        <div>
          <Link href="/queue" className="text-xs text-slate-500 hover:underline">
            ← Triage queue
          </Link>
          <div className="mt-1 flex flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold text-slate-900">{entry.full_name}</h1>
            <Badge tone="neutral">{entry.risk_category}</Badge>
            {!entry.is_ranked ? <Badge tone="low">Not assessed</Badge> : null}
          </div>
          <p className="mt-1 text-sm text-slate-500">
            {entry.client_code} · {formatRupeesCompact(entry.portfolio_value)}
            {entry.analysed_at ? ` · analysed ${formatDate(entry.analysed_at)}` : ""}
          </p>
        </div>
        <div>
          <Button variant="secondary" onClick={() => setIsCasModalOpen(true)}>
            Upload CAS Portfolio
          </Button>
        </div>
      </header>

      <CasUploadModal
        investorId={investorId}
        investorName={entry.full_name}
        isOpen={isCasModalOpen}
        onClose={() => setIsCasModalOpen(false)}
        onSuccess={handleReloadAll}
      />

      <div className="grid gap-5 lg:grid-cols-3">
        {/* ---- goal probability ------------------------------------ */}
        <Card className="lg:col-span-2">
          <CardHeader
            title="Goal probability"
            subtitle={entry.goal_type ? `Primary goal: ${entry.goal_type}` : undefined}
          />
          <div className="p-5">
            {run.loading ? (
              <LoadingState label="Loading projection…" />
            ) : run.error ? (
              <ErrorState message={run.error} onRetry={run.reload} />
            ) : projection ? (
              <GoalProbabilityHeadline projection={projection} />
            ) : (
              // Named reason, not a blank. The run records why.
              <EmptyState
                title="No probability for this client"
                description={
                  entry.unranked_reason ??
                  run.data?.run.projection_note ??
                  "The latest analysis run produced no goal projection."
                }
              />
            )}
          </div>
        </Card>

        {/* ---- portfolio summary ----------------------------------- */}
        <Card>
          <CardHeader title="Portfolio" />
          <div className="space-y-4 p-5">
            <Stat
              label="Current value"
              value={formatRupeesCompact(entry.portfolio_value)}
            />
            {run.data?.run.health_score ? (
              <Stat
                label="Health score"
                value={Number(run.data.run.health_score).toFixed(0)}
                hint="100 minus severity deductions"
              />
            ) : null}
            <Stat
              label="Open insights"
              value={entry.open_insight_count}
              hint={entry.open_insight_count === 0 ? "No thresholds breached" : undefined}
            />

            {run.data?.metrics?.length ? (
              <div className="border-t border-slate-100 pt-3">
                <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
                  Allocation
                </p>
                <ul className="mt-2 space-y-1">
                  {run.data.metrics
                    .filter((metric) => metric.dimension_type === "asset_class")
                    .map((metric) => (
                      <li
                        key={metric.id}
                        className="flex items-center justify-between text-sm"
                      >
                        <span className="capitalize text-slate-600">
                          {metric.dimension_value}
                        </span>
                        <span className="numeric text-slate-900">
                          {formatPercent(metric.weight_pct)}
                        </span>
                      </li>
                    ))}
                </ul>
              </div>
            ) : null}
          </div>
        </Card>
      </div>

      {/* ---- priced actions ---------------------------------------- */}
      <Card>
        <CardHeader
          title="What would move the needle"
          subtitle="Each action is priced by the goal probability it recovers"
        />
        <div className="p-5">
          {run.loading ? (
            <LoadingState />
          ) : eligible.length === 0 && rejected.length === 0 ? (
            <EmptyState
              title="No priced actions"
              description={
                projection
                  ? "The rules engine found nothing to act on for this client."
                  : "Actions are priced once a goal projection exists."
              }
            />
          ) : (
            <div className="space-y-3">
              {eligible.map((candidate) => (
                <CandidateActionCard key={candidate.id} candidate={candidate} />
              ))}

              {rejected.length > 0 ? (
                <div className="pt-2">
                  <p className="mb-2 text-xs font-medium uppercase tracking-wide text-slate-500">
                    Considered and not recommended
                  </p>
                  <div className="space-y-3">
                    {rejected.map((candidate) => (
                      <CandidateActionCard key={candidate.id} candidate={candidate} />
                    ))}
                  </div>
                </div>
              ) : null}
            </div>
          )}
        </div>
      </Card>

      {/* ---- rule findings ----------------------------------------- */}
      <Card>
        <CardHeader
          title="What the rules found"
          subtitle="Every figure traces to an observed value and a configured threshold"
        />
        <div className="p-5">
          {insights.loading ? (
            <LoadingState />
          ) : insights.error ? (
            <ErrorState message={insights.error} onRetry={insights.reload} />
          ) : !insights.data?.length ? (
            <EmptyState
              title="No open insights"
              description="This portfolio breaches none of its configured thresholds — which is why goal probability, not severity, is what ranks this client."
            />
          ) : (
            <div className="space-y-3">
              {insights.data.map((insight) => (
                <InsightCard key={insight.id} insight={insight} />
              ))}
            </div>
          )}
        </div>
      </Card>

      {/* ---- bonus features ---------------------------------------- */}
      {run.data?.run?.portfolio_id && (
        <div className="grid gap-5 lg:grid-cols-2 mt-5">
          <WhatIfSimulator 
            portfolioId={run.data.run.portfolio_id} 
            currentHealthScore={Number(run.data.run.health_score ?? 100)} 
          />
          <FundOverlapPanel 
            portfolioId={run.data.run.portfolio_id} 
          />
        </div>
      )}
    </div>
  );
}
