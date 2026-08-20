"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowRight, PhoneCall } from "lucide-react";
import { cn } from "@/lib/utils";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Money } from "@/components/common/money";
import { EmptyState } from "@/components/common/states";
import { Tooltip } from "@/components/ui/tooltip";
import { SeverityPill } from "./severity-pill";
import { compareBySeverity, healthMeta, severityMeta } from "@/lib/severity";
import { formatCompactRupees, formatScore, initials, toNum } from "@/lib/format";
import type { ActionQueueGroup } from "@/types/insight";

/**
 * README section 6.1 STEP 9 — the cross-client queue, grouped by investor and
 * ordered severity → priority_score → affected ₹.
 *
 * The rollup line is the whole point of the screen: an advisor should be able
 * to read one sentence and know who to ring, e.g.
 * "Call Ramesh first: 2 high-severity, ₹6.6L affected".
 */

function firstName(fullName: string): string {
  return fullName.trim().split(/\s+/)[0] ?? fullName;
}

/** The one-sentence reason this client is at the top of the list. */
export function rollupLine(group: ActionQueueGroup, isFirst: boolean): string {
  const meta = severityMeta(group.top_severity);
  const atTopSeverity = group.insights.filter(
    (insight) => insight.severity === group.top_severity,
  ).length;
  const count = atTopSeverity || group.open_insight_count || group.insights.length;
  const noun = count === 1 ? "finding" : "findings";
  const amount = formatCompactRupees(group.total_affected_amount);
  const who = isFirst ? `Call ${firstName(group.investor_name)} first` : group.investor_name;
  return `${who}: ${count} ${meta.label.toLowerCase()}-severity ${noun}, ${amount} affected`;
}

function GroupHeader({ group, isFirst }: { group: ActionQueueGroup; isFirst: boolean }) {
  const meta = severityMeta(group.top_severity);
  const health = group.health_score;
  const healthTone = healthMeta(health);

  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface-2 px-4 py-3">
      <span
        aria-hidden
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-full text-2xs font-semibold",
          meta.softBgClass,
          meta.textClass,
        )}
      >
        {initials(group.investor_name)}
      </span>
      <div className="min-w-0 flex-1">
        <p className="flex items-center gap-1.5 truncate text-sm font-semibold tracking-tight">
          {isFirst ? (
            <PhoneCall aria-hidden className={cn("size-3.5 shrink-0", meta.textClass)} />
          ) : null}
          {rollupLine(group, isFirst)}
        </p>
        <p className="mt-0.5 truncate text-2xs text-faint-foreground">
          {group.client_code ? `${group.client_code} · ` : ""}
          {group.open_insight_count} open
          {health !== null && health !== undefined
            ? ` · health ${formatScore(health, 0)}`
            : ""}
        </p>
      </div>
      {health !== null && health !== undefined ? (
        <Tooltip content="Portfolio health score — 100 minus the capped severity deductions.">
          <span className={cn("text-sm font-semibold tabular-nums", healthTone.textClass)}>
            {formatScore(health, 0)}
          </span>
        </Tooltip>
      ) : null}
      <Link
        href={`/clients/${group.investor_id}/insights`}
        className={cn(buttonVariants({ size: "sm", variant: "secondary" }), "shrink-0")}
      >
        Open client
      </Link>
    </div>
  );
}

function QueueRow({
  investorId,
  insight,
}: {
  investorId: string;
  insight: ActionQueueGroup["insights"][number];
}) {
  const meta = severityMeta(insight.severity);
  return (
    <li className="group/row flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2.5 transition-colors hover:bg-surface-2 sm:flex-nowrap">
      <span aria-hidden className={cn("h-8 w-0.5 shrink-0 rounded-full", meta.railClass)} />
      <SeverityPill severity={insight.severity} size="sm" className="shrink-0" />
      <div className="min-w-0 flex-1 basis-full sm:basis-auto">
        <p className="truncate text-xs font-medium">{insight.title}</p>
        <p className="truncate text-2xs text-muted-foreground">
          {insight.explanation_text || insight.suggested_action}
        </p>
      </div>
      <Money
        value={insight.affected_amount}
        variant="compact"
        withTooltip
        className={cn("shrink-0 text-xs font-semibold", meta.textClass)}
      />
      <Link
        href={`/clients/${investorId}/insights?insight=${insight.id}`}
        className={cn(
          buttonVariants({ size: "sm", variant: "secondary" }),
          "shrink-0 opacity-80 group-hover/row:opacity-100",
        )}
      >
        Discuss
        <ArrowRight aria-hidden className="size-3.5" />
      </Link>
    </li>
  );
}

export function ActionQueue({
  groups,
  className,
  perGroupLimit = 4,
}: {
  groups: ActionQueueGroup[];
  className?: string;
  perGroupLimit?: number;
}) {
  const ordered = React.useMemo(
    () =>
      [...groups].sort((a, b) => {
        const bySeverity = compareBySeverity(
          { severity: a.top_severity, affected_amount: a.total_affected_amount },
          { severity: b.top_severity, affected_amount: b.total_affected_amount },
        );
        if (bySeverity !== 0) return bySeverity;
        return toNum(b.total_affected_amount) - toNum(a.total_affected_amount);
      }),
    [groups],
  );

  if (ordered.length === 0) {
    return (
      <EmptyState
        title="Nothing needs a call right now"
        description="No open insights match these filters across your book. Run an analysis or widen the severity filter."
        className={className}
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {ordered.map((group, index) => (
        <QueueGroupCard
          key={group.investor_id}
          group={group}
          isFirst={index === 0}
          perGroupLimit={perGroupLimit}
        />
      ))}
    </div>
  );
}

function QueueGroupCard({
  group,
  isFirst,
  perGroupLimit,
}: {
  group: ActionQueueGroup;
  isFirst: boolean;
  perGroupLimit: number;
}) {
  const [showAll, setShowAll] = React.useState(false);
  const sorted = React.useMemo(
    () => [...group.insights].sort(compareBySeverity),
    [group.insights],
  );
  const visible = showAll ? sorted : sorted.slice(0, perGroupLimit);
  const hidden = sorted.length - visible.length;

  return (
    <Card className="overflow-hidden">
      <GroupHeader group={group} isFirst={isFirst} />
      <ul className="divide-y divide-border">
        {visible.map((insight) => (
          <QueueRow key={insight.id} investorId={group.investor_id} insight={insight} />
        ))}
      </ul>
      {hidden > 0 ? (
        <button
          type="button"
          onClick={() => setShowAll(true)}
          className="w-full border-t border-border px-4 py-2 text-2xs text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
        >
          {`Show ${hidden} more for ${firstName(group.investor_name)}`}
        </button>
      ) : null}
    </Card>
  );
}
