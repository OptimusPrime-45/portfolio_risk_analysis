"use client";

import * as React from "react";
import Link from "next/link";
import { Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/states";
import { TableSkeleton } from "@/components/common/skeletons";
import { Money } from "@/components/common/money";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Select, toOptions } from "@/components/ui/select";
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
import { HealthChip } from "@/components/portfolio/health-score-gauge";
import { SeverityPill } from "@/components/insights/severity-pill";
import { useInvestors, unwrapList } from "@/hooks/use-investors";
import { formatRelative, humanise, initials, toNum } from "@/lib/format";
import { RISK_CATEGORIES, SEGMENTS, SEVERITY } from "@/types/enums";
import type { RiskCategory, Segment } from "@/types/enums";

/**
 * The client list. Sorted by "who needs me most" rather than alphabetically:
 * critical findings first, then high, then by rupees at risk — the same
 * ordering logic the action queue uses, so the two screens agree.
 */
export function ClientListView() {
  const [search, setSearch] = React.useState("");
  const [segment, setSegment] = React.useState<Segment | "">("");
  const [risk, setRisk] = React.useState<RiskCategory | "">("");

  const query = useInvestors({
    q: search.trim() || undefined,
    segment: segment || undefined,
    risk_category: risk || undefined,
  });

  const investors = React.useMemo(() => {
    const rows = unwrapList(query.data);
    return [...rows].sort((a, b) => {
      const critical = (b.critical_insight_count ?? 0) - (a.critical_insight_count ?? 0);
      if (critical !== 0) return critical;
      const high = (b.high_insight_count ?? 0) - (a.high_insight_count ?? 0);
      if (high !== 0) return high;
      const risked = toNum(b.total_amount_at_risk ?? 0) - toNum(a.total_amount_at_risk ?? 0);
      if (risked !== 0) return risked;
      return a.full_name.localeCompare(b.full_name);
    });
  }, [query.data]);

  return (
    <div className="flex flex-col gap-4">
      <PageHeader
        eyebrow="Advisor"
        title="Clients"
        description="Health score, open findings and assets under advice for every client in your book."
      >
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
            />
            <Input
              aria-label="Search clients"
              placeholder="Search name or client code"
              className="h-8 w-60 pl-8 text-xs"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <Select
            aria-label="Segment"
            selectSize="sm"
            className="w-36"
            value={segment}
            onChange={(event) => setSegment(event.target.value as Segment | "")}
            options={[{ value: "", label: "All segments" }, ...toOptions(SEGMENTS, humanise)]}
          />
          <Select
            aria-label="Risk category"
            selectSize="sm"
            className="w-40"
            value={risk}
            onChange={(event) => setRisk(event.target.value as RiskCategory | "")}
            options={[
              { value: "", label: "All risk profiles" },
              ...toOptions(RISK_CATEGORIES, humanise),
            ]}
          />
        </div>
      </PageHeader>

      {query.isError ? (
        <ErrorState
          error={query.error}
          title="Your book could not be loaded"
          onRetry={() => void query.refetch()}
        />
      ) : query.isLoading ? (
        <TableSkeleton rows={6} columns={6} />
      ) : investors.length === 0 ? (
        <EmptyState
          title="No clients match"
          description="Adjust the filters, or upload a CAS file to onboard a client's holdings."
        />
      ) : (
        <TableWrapper>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Client</TableHead>
                <TableHead>Health</TableHead>
                <TableHead>Open findings</TableHead>
                <TableHead className="text-right">Assets</TableHead>
                <TableHead className="text-right">At risk</TableHead>
                <TableHead className="text-right">Last analysed</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {investors.length === 0 ? (
                <TableEmptyRow colSpan={6}>No clients</TableEmptyRow>
              ) : (
                investors.map((investor) => (
                  <TableRow key={investor.id}>
                    <TableCell>
                      <Link
                        href={`/clients/${investor.id}`}
                        className="flex items-center gap-2.5 outline-none focus-visible:underline"
                      >
                        <span
                          aria-hidden
                          className="flex size-7 shrink-0 items-center justify-center rounded-full bg-surface-2 text-2xs font-semibold text-muted-foreground"
                        >
                          {initials(investor.full_name)}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate font-medium">
                            {investor.full_name}
                          </span>
                          <span className="block truncate text-2xs text-faint-foreground">
                            {[
                              investor.client_code,
                              humanise(investor.risk_category),
                              humanise(investor.segment),
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        </span>
                      </Link>
                    </TableCell>
                    <TableCell>
                      <HealthChip score={investor.health_score} />
                    </TableCell>
                    <TableCell>
                      <span className="flex flex-wrap items-center gap-1">
                        {(investor.critical_insight_count ?? 0) > 0 ? (
                          <span className="inline-flex items-center gap-1">
                            <SeverityPill severity={SEVERITY.CRITICAL} size="sm" />
                            <span className="text-2xs tabular-nums text-muted-foreground">
                              {investor.critical_insight_count}
                            </span>
                          </span>
                        ) : null}
                        {(investor.high_insight_count ?? 0) > 0 ? (
                          <span className="inline-flex items-center gap-1">
                            <SeverityPill severity={SEVERITY.HIGH} size="sm" />
                            <span className="text-2xs tabular-nums text-muted-foreground">
                              {investor.high_insight_count}
                            </span>
                          </span>
                        ) : null}
                        <Badge
                          size="sm"
                          variant="outline"
                          className={cn((investor.open_insight_count ?? 0) === 0 && "opacity-60")}
                        >
                          {`${investor.open_insight_count ?? 0} open`}
                        </Badge>
                      </span>
                    </TableCell>
                    <TableCell className="text-right">
                      <Money
                        value={investor.total_current_value ?? 0}
                        variant="compact"
                        withTooltip
                      />
                    </TableCell>
                    <TableCell className="text-right">
                      {toNum(investor.total_amount_at_risk ?? 0) > 0 ? (
                        <Money
                          value={investor.total_amount_at_risk ?? 0}
                          variant="compact"
                          withTooltip
                          className="text-risk"
                        />
                      ) : (
                        <span className="text-faint-foreground">—</span>
                      )}
                    </TableCell>
                    <TableCell className="text-right text-muted-foreground">
                      {investor.last_analysed_at ? (
                        formatRelative(investor.last_analysed_at)
                      ) : (
                        <span className="text-faint-foreground">Never</span>
                      )}
                    </TableCell>
                  </TableRow>
                ))
              )}
            </TableBody>
          </Table>
        </TableWrapper>
      )}
    </div>
  );
}
