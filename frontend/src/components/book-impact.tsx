"use client";

/**
 * Before/after across the whole book.
 *
 * THE DEMO'S CLOSING SCENE. The admin lowers the long-run equity return from
 * 11% to 8%, re-runs, and clients move from on-track to at-risk in front of the
 * audience. The system demonstrates its own model risk - which is the PRD's
 * central argument, shown rather than asserted.
 *
 * HOW THE COMPARISON IS MADE: the queue is snapshotted client-side immediately
 * before the batch fires, and diffed against a fresh fetch afterwards. There is
 * no book-level before/after endpoint - `compare_analysis_runs` compares two
 * runs for ONE portfolio. Diffing in the browser needs no backend change and is
 * exactly "what changed on this screen", which is what the audience is looking
 * at anyway.
 */

import { Badge, Card, CardHeader, EmptyState, Stat } from "@/components/ui";
import { cn } from "@/lib/cn";
import { formatProbability, probabilityBand } from "@/lib/format";
import type { TriageQueueItem } from "@/lib/types";

export interface BookSnapshot {
  takenAt: string;
  items: TriageQueueItem[];
}

interface ClientDelta {
  investorId: string;
  name: string;
  before: string | null;
  after: string | null;
  deltaPoints: number;
  bandBefore: string;
  bandAfter: string;
  crossedIntoRisk: boolean;
}

/** Below this, a client is "at risk" for the purposes of the headline count. */
const AT_RISK_THRESHOLD = 0.5;

export function diffBook(before: BookSnapshot, after: BookSnapshot): ClientDelta[] {
  const beforeById = new Map(before.items.map((item) => [item.investor_id, item]));

  return after.items
    .map((item) => {
      const previous = beforeById.get(item.investor_id);
      const beforeValue = previous?.probability ?? null;
      const afterValue = item.probability ?? null;

      const beforeNumber = beforeValue === null ? null : Number(beforeValue);
      const afterNumber = afterValue === null ? null : Number(afterValue);

      const deltaPoints =
        beforeNumber === null || afterNumber === null
          ? 0
          : (afterNumber - beforeNumber) * 100;

      return {
        investorId: item.investor_id,
        name: item.full_name,
        before: beforeValue,
        after: afterValue,
        deltaPoints,
        bandBefore: probabilityBand(beforeValue).label,
        bandAfter: probabilityBand(afterValue).label,
        crossedIntoRisk:
          beforeNumber !== null &&
          afterNumber !== null &&
          beforeNumber >= AT_RISK_THRESHOLD &&
          afterNumber < AT_RISK_THRESHOLD,
      };
    })
    .sort((a, b) => a.deltaPoints - b.deltaPoints);
}

export function BookImpact({
  before,
  after,
}: {
  before: BookSnapshot;
  after: BookSnapshot;
}) {
  const deltas = diffBook(before, after);
  const moved = deltas.filter((delta) => Math.abs(delta.deltaPoints) >= 0.05);
  const crossed = deltas.filter((delta) => delta.crossedIntoRisk);
  const worsened = deltas.filter((delta) => delta.deltaPoints < 0);

  if (moved.length === 0) {
    return (
      <EmptyState
        title="Nothing moved"
        description="Every client's goal probability is unchanged. If you expected a change, check that the new assumption version is active and that the re-run completed."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-4">
        <Stat
          label="Clients affected"
          value={moved.length}
          hint={`of ${deltas.length} in the book`}
        />
        <Stat
          label="Odds worsened"
          value={worsened.length}
          tone={worsened.length > 0 ? "high" : undefined}
        />
        <Stat
          label="Crossed into at-risk"
          value={crossed.length}
          tone={crossed.length > 0 ? "critical" : undefined}
          hint="Were above 50%, now below"
        />
      </div>

      <Card>
        <CardHeader
          title="Per client"
          subtitle="Largest deterioration first — the same portfolios, a different assumption"
        />
        <ul className="divide-y divide-slate-100">
          {moved.map((delta) => (
            <li
              key={delta.investorId}
              className="flex items-center justify-between gap-4 px-5 py-3"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <p className="truncate text-sm font-medium text-slate-900">
                    {delta.name}
                  </p>
                  {delta.crossedIntoRisk ? (
                    <Badge tone="critical">now at risk</Badge>
                  ) : null}
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  {delta.bandBefore} → {delta.bandAfter}
                </p>
              </div>

              <div className="flex shrink-0 items-center gap-4">
                <span className="numeric text-sm text-slate-500">
                  {formatProbability(delta.before)}
                </span>
                <span className="text-slate-300">→</span>
                <span className="numeric w-16 text-right text-sm font-semibold text-slate-900">
                  {formatProbability(delta.after)}
                </span>
                <span
                  className={cn(
                    "numeric w-20 text-right text-sm font-semibold",
                    delta.deltaPoints < 0 ? "text-red-600" : "text-emerald-600",
                  )}
                >
                  {delta.deltaPoints > 0 ? "+" : ""}
                  {delta.deltaPoints.toFixed(1)} pts
                </span>
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <p className="text-xs text-slate-500">
        Nothing about these portfolios changed. Only the assumption did — which
        is the point: this is how much of each number was an assumption rather
        than a fact.
      </p>
    </div>
  );
}
