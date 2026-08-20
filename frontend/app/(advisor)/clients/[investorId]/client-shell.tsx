"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Play } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ErrorState } from "@/components/common/states";
import { HealthChip } from "@/components/portfolio/health-score-gauge";
import { DataQualityChips } from "@/components/portfolio/data-quality-chips";
import { useClientPortfolio } from "@/components/portfolio/use-client-portfolio";
import { useTriggerAnalysis } from "@/hooks/use-analysis-run";
import { formatRelative, humanise, initials } from "@/lib/format";
import { RUN_STATUS } from "@/types/enums";

const TABS = [
  { segment: "", label: "Summary" },
  { segment: "insights", label: "Insights" },
  { segment: "holdings", label: "Holdings" },
  { segment: "overlap", label: "Fund overlap" },
  { segment: "simulator", label: "Simulator" },
  { segment: "history", label: "History" },
] as const;

function TabStrip({ investorId }: { investorId: string }) {
  const pathname = usePathname();
  const base = `/clients/${investorId}`;

  return (
    <nav
      aria-label="Client sections"
      className="flex gap-1 overflow-x-auto border-b border-border"
    >
      {TABS.map((tab) => {
        const href = tab.segment ? `${base}/${tab.segment}` : base;
        const active = tab.segment ? pathname.startsWith(href) : pathname === base;
        return (
          <Link
            key={tab.label}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-xs font-medium whitespace-nowrap transition-colors",
              active
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {tab.label}
          </Link>
        );
      })}
    </nav>
  );
}

export function ClientShell({
  investorId,
  children,
}: {
  investorId: string;
  children: React.ReactNode;
}) {
  const { investor, portfolioId, summary, run, investorQuery } =
    useClientPortfolio(investorId);
  const trigger = useTriggerAnalysis(portfolioId ?? "");
  const isRunning = run?.status === RUN_STATUS.RUNNING || run?.status === RUN_STATUS.QUEUED;

  if (investorQuery.isError) {
    return (
      <ErrorState
        error={investorQuery.error}
        title="This client could not be loaded"
        onRetry={() => void investorQuery.refetch()}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-center gap-3">
            <span
              aria-hidden
              className="flex size-10 shrink-0 items-center justify-center rounded-full bg-surface-2 text-xs font-semibold text-muted-foreground"
            >
              {investor ? initials(investor.full_name) : "—"}
            </span>
            <div className="min-w-0">
              <p className="text-2xs font-medium tracking-wide text-faint-foreground uppercase">
                <Link href="/clients" className="hover:text-muted-foreground">
                  Clients
                </Link>
                {investor?.client_code ? ` · ${investor.client_code}` : ""}
              </p>
              {investor ? (
                <h1 className="truncate text-lg font-semibold tracking-tight">
                  {investor.full_name}
                </h1>
              ) : (
                <Skeleton className="h-6 w-44" />
              )}
              <div className="mt-1 flex flex-wrap items-center gap-1.5">
                {investor ? (
                  <>
                    <Badge size="sm" variant="outline">
                      {humanise(investor.risk_category)}
                    </Badge>
                    <Badge size="sm" variant="outline">
                      {humanise(investor.segment)}
                    </Badge>
                    {investor.investment_objective ? (
                      <Badge size="sm" variant="outline">
                        {humanise(investor.investment_objective)}
                      </Badge>
                    ) : null}
                    <HealthChip
                      score={summary?.health_score ?? investor.health_score}
                      className="ml-1"
                    />
                  </>
                ) : (
                  <Skeleton className="h-4 w-56" />
                )}
              </div>
            </div>
          </div>

          <div className="flex flex-col items-end gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              disabled={!portfolioId || isRunning}
              loading={trigger.isPending}
              onClick={() => trigger.mutate()}
            >
              <Play aria-hidden />
              {isRunning ? "Analysis running…" : "Run analysis"}
            </Button>
            <span className="text-2xs text-faint-foreground">
              {run?.completed_at
                ? `Last analysed ${formatRelative(run.completed_at)}`
                : investor?.last_analysed_at
                  ? `Last analysed ${formatRelative(investor.last_analysed_at)}`
                  : "Never analysed"}
            </span>
          </div>
        </div>

        <DataQualityChips flags={summary?.data_quality ?? run?.data_quality} />
        <TabStrip investorId={investorId} />
      </header>

      {children}
    </div>
  );
}
