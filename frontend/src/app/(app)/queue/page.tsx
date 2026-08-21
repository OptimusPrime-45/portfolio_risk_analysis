"use client";

/**
 * The advisor's Monday morning.
 *
 * ACCEPTANCE CRITERION: cold open to "who do I call, and why" in under 30
 * seconds with no navigation. Everything below serves that - the top row is the
 * whole answer, and the reason sits on the row rather than one click away.
 *
 * The severity comparison is a toggle on this same screen, not a separate page.
 * Seeing both orderings side by side IS the product's argument, and making it a
 * navigation step would mean nobody sees it during a demo.
 */

import Link from "next/link";
import { useState } from "react";

import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui";
import { ProbabilityBar } from "@/components/goal-probability";
import { toConversationPrompt } from "@/components/action-card";
import { CasUploadModal } from "@/components/cas-upload-modal";
import { api } from "@/lib/api-client";
import { cn } from "@/lib/cn";
import {
  formatDeltaPoints,
  formatProbability,
  formatRupeesCompact,
  humaniseRuleCode,
  probabilityBand,
} from "@/lib/format";
import { useApi } from "@/lib/use-api";
import type { ActionQueueItem, TriageQueueItem } from "@/lib/types";

type Ordering = "goal" | "severity";

export default function QueuePage() {
  const [ordering, setOrdering] = useState<Ordering>("goal");
  const [isCasModalOpen, setIsCasModalOpen] = useState(false);
  const [selectedInvestor, setSelectedInvestor] = useState<{ id: string; name: string } | null>(
    null,
  );

  const triage = useApi(() => api.triageQueue());
  // Fetched eagerly so the toggle is instant. The comparison is the point; a
  // spinner between the two orderings would blunt it.
  const severity = useApi(() => api.actionQueue());

  const handleOpenCasUpload = (investorId?: string, investorName?: string) => {
    if (investorId && investorName) {
      setSelectedInvestor({ id: investorId, name: investorName });
    } else {
      setSelectedInvestor(null);
    }
    setIsCasModalOpen(true);
  };

  const handleUploadSuccess = () => {
    triage.reload();
    severity.reload();
  };

  if (triage.loading) return <LoadingState label="Loading your book…" />;
  if (triage.error) return <ErrorState message={triage.error} onRetry={triage.reload} />;
  if (!triage.data || triage.data.total === 0) {
    return (
      <EmptyState
        title="No clients to triage yet"
        description="Seed the demo data and run a batch analysis to populate the queue."
        action={
          <Button variant="primary" onClick={() => handleOpenCasUpload()}>
            Upload CAS Portfolio
          </Button>
        }
      />
    );
  }

  const { ranked, unranked, ranked_count, unranked_count } = triage.data;
  const top = ranked[0];

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Triage queue</h1>
          <p className="mt-1 text-sm text-slate-500">
            {ranked_count} client{ranked_count === 1 ? "" : "s"} ranked by
            recoverable goal risk
            {unranked_count > 0 ? ` · ${unranked_count} not assessed` : ""}
          </p>
        </div>

        <div className="flex items-center gap-3">
          <Button
            variant="secondary"
            className="text-xs"
            onClick={() => handleOpenCasUpload()}
          >
            <svg
              className="h-4 w-4 text-slate-500 mr-1.5"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-8l-4-4m0 0L8 8m4-4v12"
              />
            </svg>
            Upload CAS
          </Button>
          <OrderingToggle value={ordering} onChange={setOrdering} />
        </div>
      </header>

      {/* The answer, before any scrolling. */}
      {ordering === "goal" && top ? <CallFirstBanner item={top} /> : null}

      {ordering === "goal" ? (
        <>
          <Card>
            <CardHeader
              title="Ranked by recoverable goal risk"
              subtitle="Furthest from their objective, weighted by what can be recovered"
            />
            <ul className="divide-y divide-slate-100">
              {ranked.map((item, index) => (
                <TriageRow
                  key={item.investor_id}
                  item={item}
                  position={index + 1}
                  onUploadCas={() => handleOpenCasUpload(item.investor_id, item.full_name)}
                />
              ))}
            </ul>
          </Card>

          {unranked.length > 0 ? (
            <UnrankedSection
              items={unranked}
              onUploadCas={(id, name) => handleOpenCasUpload(id, name)}
            />
          ) : null}
        </>
      ) : (
        <SeverityQueue
          data={severity.data}
          loading={severity.loading}
          error={severity.error}
          onRetry={severity.reload}
        />
      )}

      <CasUploadModal
        investorId={selectedInvestor?.id}
        investorName={selectedInvestor?.name}
        isOpen={isCasModalOpen}
        onClose={() => {
          setIsCasModalOpen(false);
          setSelectedInvestor(null);
        }}
        onSuccess={handleUploadSuccess}
      />
    </div>
  );
}

/** Toggles between the headline triage ranking and the baseline severity ordering. */
function OrderingToggle({
  value,
  onChange,
}: {
  value: Ordering;
  onChange: (value: Ordering) => void;
}) {
  const options: Array<{ id: Ordering; label: string }> = [
    { id: "goal", label: "Goal risk" },
    { id: "severity", label: "Breach severity" },
  ];

  return (
    <div className="inline-flex rounded-lg bg-slate-100 p-0.5" role="group">
      {options.map((option) => (
        <button
          key={option.id}
          type="button"
          onClick={() => onChange(option.id)}
          className={cn(
            "rounded-md px-3 py-1.5 text-sm transition-colors",
            value === option.id
              ? "bg-slate-900 font-medium text-white"
              : "text-slate-600 hover:bg-slate-50",
          )}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

/** The single sentence the whole screen exists to deliver. */
function CallFirstBanner({ item }: { item: TriageQueueItem }) {
  const band = probabilityBand(item.probability);

  return (
    <Card className="border-slate-300 bg-white p-5">
      <p className="text-xs font-medium uppercase tracking-wide text-slate-500">
        Call first
      </p>
      <div className="mt-2 flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <Link
          href={`/clients/${item.investor_id}`}
          className="text-lg font-semibold text-slate-900 hover:underline"
        >
          {item.full_name}
        </Link>
        <Badge tone={band.tone}>{band.label}</Badge>
        <span className="numeric text-sm text-slate-600">
          {formatProbability(item.probability)} chance of reaching{" "}
          {formatRupeesCompact(item.target_amount)}
          {item.horizon_years !== null ? ` in ${item.horizon_years}y` : ""}
        </span>
      </div>

      {item.best_action ? (
        <p className="mt-2 text-sm text-slate-700">
          {toConversationPrompt(
            item.best_action.rationale ??
              `${humaniseRuleCode(item.best_action.rule_code)} on ${item.best_action.dimension_value}`,
          )}{" "}
          <span className="font-medium text-emerald-700">
            {formatDeltaPoints(item.best_action.delta_probability)}
          </span>
        </p>
      ) : (
        // Not a gap - a finding. Say what it means.
        <p className="mt-2 text-sm text-slate-700">
          No portfolio move recovers this goal. The conversation is about the
          goal itself — horizon, contributions or target.
        </p>
      )}
      {item.ranking_reason ? (
        <p className="mt-2 text-sm text-slate-500 italic">
          {item.ranking_reason}
        </p>
      ) : null}
    </Card>
  );
}

function TriageRow({
  item,
  position,
  onUploadCas,
}: {
  item: TriageQueueItem;
  position: number;
  onUploadCas?: () => void;
}) {
  const band = probabilityBand(item.probability);

  return (
    <li className="px-5 py-3 hover:bg-slate-50 transition-colors">
      <div className="flex items-start gap-4">
        <span className="numeric w-5 shrink-0 text-sm text-slate-400 pt-0.5">{position}</span>

        <div className="min-w-0 flex-1">
          <Link href={`/clients/${item.investor_id}`} className="block">
            <div className="flex items-center gap-2">
              <p className="truncate text-sm font-medium text-slate-900 hover:underline">
                {item.full_name}
              </p>
              <Badge tone={band.tone}>{band.label}</Badge>
            </div>
            <p className="mt-0.5 truncate text-xs text-slate-500">
              {item.client_code} · {formatRupeesCompact(item.portfolio_value)}
              {item.goal_type ? ` · ${item.goal_type}` : ""}
              {item.horizon_years !== null ? ` · ${item.horizon_years}y` : ""}
              {item.open_insight_count > 0
                ? ` · ${item.open_insight_count} open insight${item.open_insight_count === 1 ? "" : "s"}`
                : " · no breaches"}
            </p>
          </Link>
          {item.ranking_reason ? (
            <p className="mt-1.5 text-xs text-slate-500 leading-relaxed max-w-xl">
              {item.ranking_reason}
            </p>
          ) : null}
        </div>

        <div className="hidden w-40 shrink-0 sm:block pt-0.5">
          <ProbabilityBar value={item.probability} />
          <p className="numeric mt-1 text-right text-xs text-slate-500">
            {formatProbability(item.probability)}
          </p>
        </div>

        <div className="w-28 shrink-0 text-right pt-0.5">
          {item.best_action ? (
            <>
              <p className="numeric text-sm font-semibold text-emerald-600">
                {formatDeltaPoints(item.best_action.delta_probability)}
              </p>
              <p className="truncate text-[11px] text-slate-500">
                {formatRupeesCompact(item.best_action.amount)}
              </p>
            </>
          ) : (
            <p className="text-[11px] text-slate-400">No action recovers this</p>
          )}
        </div>

        {onUploadCas && (
          <Button
            variant="ghost"
            className="text-xs py-1 px-2.5 shrink-0 text-slate-500 hover:text-slate-900 mt-0.5"
            onClick={(e) => {
              e.preventDefault();
              onUploadCas();
            }}
          >
            Upload CAS
          </Button>
        )}
      </div>
    </li>
  );
}

/**
 * Clients who could not be assessed.
 *
 * A separate card, with the reason on every row. "We cannot assess this client"
 * must never be mistaken for "this client is fine" (PRD M6).
 */
function UnrankedSection({
  items,
  onUploadCas,
}: {
  items: TriageQueueItem[];
  onUploadCas?: (id: string, name: string) => void;
}) {
  return (
    <Card>
      <CardHeader
        title="Not assessed"
        subtitle="These clients are not ranked — each row says why"
      />
      <ul className="divide-y divide-slate-100">
        {items.map((item) => (
          <li key={item.investor_id} className="px-5 py-3 flex items-center justify-between">
            <div>
              <Link href={`/clients/${item.investor_id}`} className="block hover:underline">
                <p className="text-sm font-medium text-slate-900">{item.full_name}</p>
              </Link>
              <p className="mt-0.5 text-xs text-slate-500">
                {item.unranked_reason ?? "No goal projection on the latest run."}
              </p>
            </div>
            {onUploadCas && (
              <Button
                variant="secondary"
                className="text-xs py-1 px-2.5 shrink-0"
                onClick={() => onUploadCas(item.investor_id, item.full_name)}
              >
                Upload CAS
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

/**
 * The ORIGINAL severity ordering, unchanged.
 *
 * Kept live so the two orderings can be compared. Note what it cannot do:
 * a client who breaches nothing does not appear here at all, however far from
 * their goal they are.
 */
function SeverityQueue({
  data,
  loading,
  error,
  onRetry,
}: {
  data: ActionQueueItem[] | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}) {
  if (loading) return <LoadingState label="Loading severity ordering…" />;
  if (error) return <ErrorState message={error} onRetry={onRetry} />;

  if (!data?.length) {
    return (
      <EmptyState
        title="No open insights"
        description="Nothing in the book has breached a threshold — which is exactly why severity alone cannot rank a book."
      />
    );
  }

  return (
    <Card>
      <CardHeader
        title="Ranked by breach severity"
        subtitle="The original ordering. Clients who breach nothing never appear here."
      />
      <ul className="divide-y divide-slate-100">
        {data.map((item) => (
          <li key={item.insight_id} className="px-5 py-3">
            <Link href={`/clients/${item.investor_id}`} className="block hover:underline">
              <div className="flex items-center justify-between gap-4">
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <p className="truncate text-sm font-medium text-slate-900">
                      {item.client_name}
                    </p>
                    <Badge
                      tone={
                        (["critical", "high", "medium", "low"] as const).includes(
                          item.severity as never,
                        )
                          ? (item.severity as "critical" | "high" | "medium" | "low")
                          : "low"
                      }
                    >
                      {item.severity}
                    </Badge>
                  </div>
                  <p className="mt-0.5 truncate text-xs text-slate-500">
                    {item.title} · {item.dimension_value}
                  </p>
                </div>
                <p className="numeric shrink-0 text-sm font-semibold text-slate-900">
                  {formatRupeesCompact(item.affected_amount)}
                </p>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </Card>
  );
}
