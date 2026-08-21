"use client";

/**
 * Client detail: the goal, the odds, what would move them, what the rules
 * found, and the model portfolio mapping / allocation fit.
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
import type { AllocationFitLineItem, TriageQueueItem } from "@/lib/types";

export default function ClientDetailPage() {
  const params = useParams<{ id: string }>();
  const investorId = params.id;
  const [isCasModalOpen, setIsCasModalOpen] = useState(false);
  const [isAssigning, setIsAssigning] = useState(false);

  const queue = useApi(() => api.triageQueue(), [investorId]);
  const insights = useApi(() => api.insights(investorId), [investorId]);
  const recommendation = useApi(
    () => api.modelPortfolioRecommendation(investorId),
    [investorId],
  );
  const fit = useApi(() => api.modelPortfolioFit(investorId), [investorId]);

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
    recommendation.reload();
    fit.reload();
    if (run.reload) run.reload();
  };

  const handleAssign = async (modelPortfolioId: string) => {
    setIsAssigning(true);
    try {
      await api.assignModelPortfolio(investorId, modelPortfolioId);
      handleReloadAll();
    } finally {
      setIsAssigning(false);
    }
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

      {/* ---- model portfolio mapping & allocation fit -------------------- */}
      <Card>
        <CardHeader
          title="Model Portfolio"
          subtitle="Deterministic recommendation based on risk category and investment objective"
        />
        <div className="p-5 space-y-5">
          {/* --- Recommendation section --- */}
          {recommendation.loading ? (
            <LoadingState label="Loading recommendation…" />
          ) : recommendation.error ? (
            <ErrorState
              message={recommendation.error}
              onRetry={recommendation.reload}
            />
          ) : recommendation.data?.cannot_determine ? (
            <EmptyState
              title="Recommendation cannot be determined"
              description={recommendation.data.reason_text}
            />
          ) : recommendation.data ? (
            <div className="space-y-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="text-sm font-semibold text-slate-900">
                      {recommendation.data.recommended_model?.name}
                    </p>
                    <Badge tone="neutral">
                      {recommendation.data.recommended_model?.risk_category}
                    </Badge>
                    {recommendation.data.differs_from_current === false && (
                      <Badge tone="positive">Currently assigned</Badge>
                    )}
                    {recommendation.data.differs_from_current === true && (
                      <Badge tone="medium">Different from current</Badge>
                    )}
                  </div>
                  <p className="mt-1 text-xs text-slate-500 max-w-xl leading-relaxed">
                    {recommendation.data.reason_text}
                  </p>
                </div>
                {recommendation.data.recommended_model &&
                  recommendation.data.differs_from_current !== false && (
                    <Button
                      variant="secondary"
                      disabled={isAssigning}
                      onClick={() =>
                        handleAssign(recommendation.data!.recommended_model!.id)
                      }
                    >
                      {isAssigning ? "Assigning…" : "Assign Model Portfolio"}
                    </Button>
                  )}
              </div>

              {/* Reasoning inputs chips */}
              <div className="flex flex-wrap gap-1.5">
                <span className="inline-flex items-center rounded px-2 py-0.5 text-xs bg-slate-100 text-slate-600">
                  Risk: {recommendation.data.reasoning_inputs.risk_category}
                </span>
                {recommendation.data.reasoning_inputs.investment_objective && (
                  <span className="inline-flex items-center rounded px-2 py-0.5 text-xs bg-slate-100 text-slate-600">
                    Objective:{" "}
                    {recommendation.data.reasoning_inputs.investment_objective.replace(
                      "_",
                      " ",
                    )}
                  </span>
                )}
                {recommendation.data.reasoning_inputs.investment_horizon_years && (
                  <span className="inline-flex items-center rounded px-2 py-0.5 text-xs bg-slate-100 text-slate-600">
                    Horizon:{" "}
                    {recommendation.data.reasoning_inputs.investment_horizon_years}y
                  </span>
                )}
              </div>
            </div>
          ) : null}

          {/* --- Allocation fit section --- */}
          <div className="border-t border-slate-100 pt-5">
            <p className="text-xs font-medium uppercase tracking-wide text-slate-500 mb-3">
              Allocation fit
            </p>
            {fit.loading ? (
              <LoadingState label="Loading allocation fit…" />
            ) : fit.error ? (
              <p className="text-xs text-slate-400">
                {fit.error.includes("404") || fit.error.includes("No model portfolio")
                  ? "Assign a model portfolio to see the allocation fit."
                  : fit.error}
              </p>
            ) : fit.data ? (
              <div className="space-y-3">
                {/* Summary badge */}
                <div className="flex items-center gap-2">
                  <Badge
                    tone={
                      fit.data.fit_summary.status === "within_band"
                        ? "positive"
                        : "medium"
                    }
                  >
                    {fit.data.fit_summary.status === "within_band"
                      ? "All within band"
                      : `${fit.data.fit_summary.mismatch_count} outside band`}
                  </Badge>
                  <span className="text-xs text-slate-500">
                    vs {fit.data.model_portfolio.name} (v
                    {fit.data.model_portfolio.version})
                  </span>
                </div>

                {/* Allocation table */}
                <div className="overflow-x-auto">
                  <table className="w-full text-sm">
                    <thead>
                      <tr className="border-b border-slate-100">
                        <th className="pb-2 text-left text-xs font-medium uppercase tracking-wide text-slate-500">
                          Asset class
                        </th>
                        <th className="pb-2 text-right text-xs font-medium uppercase tracking-wide text-slate-500">
                          Current
                        </th>
                        <th className="pb-2 text-right text-xs font-medium uppercase tracking-wide text-slate-500">
                          Band
                        </th>
                        <th className="pb-2 text-right text-xs font-medium uppercase tracking-wide text-slate-500">
                          Target
                        </th>
                        <th className="pb-2 text-right text-xs font-medium uppercase tracking-wide text-slate-500">
                          Dev.
                        </th>
                        <th className="pb-2 text-left text-xs font-medium uppercase tracking-wide text-slate-500 pl-3">
                          Status
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-50">
                      {fit.data.allocations.map((row) => (
                        <AllocationFitRow key={row.asset_class} row={row} />
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Summary text */}
                <p className="text-xs text-slate-500 leading-relaxed">
                  {fit.data.summary_text}
                </p>
              </div>
            ) : null}
          </div>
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

// ---------------------------------------------------------------------------
// AllocationFitRow — one row in the allocation fit table
// ---------------------------------------------------------------------------

function AllocationFitRow({ row }: { row: AllocationFitLineItem }) {
  const statusTone =
    row.status === "within_band"
      ? "positive"
      : row.status === "above_band"
        ? "high"
        : "medium";

  const statusLabel =
    row.status === "within_band"
      ? "Within"
      : row.status === "above_band"
        ? "Above"
        : "Below";

  const dev = Number(row.deviation_from_target_pp);
  const devLabel = dev > 0 ? `+${dev.toFixed(1)} pp` : `${dev.toFixed(1)} pp`;

  return (
    <tr className="hover:bg-slate-50" title={row.explanation_text}>
      <td className="py-2 capitalize text-slate-700">{row.asset_class}</td>
      <td className="py-2 text-right numeric text-slate-900">
        {Number(row.current_pct).toFixed(1)}%
      </td>
      <td className="py-2 text-right numeric text-slate-500">
        {Number(row.min_pct).toFixed(0)}–{Number(row.max_pct).toFixed(0)}%
      </td>
      <td className="py-2 text-right numeric text-slate-500">
        {Number(row.target_pct).toFixed(0)}%
      </td>
      <td
        className={`py-2 text-right numeric ${dev > 0 ? "text-orange-600" : dev < 0 ? "text-sky-600" : "text-slate-400"}`}
      >
        {devLabel}
      </td>
      <td className="py-2 pl-3">
        <Badge tone={statusTone}>{statusLabel}</Badge>
      </td>
    </tr>
  );
}
