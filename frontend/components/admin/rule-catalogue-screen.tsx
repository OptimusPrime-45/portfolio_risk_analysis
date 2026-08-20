"use client";

/**
 * `/rules` — the rule catalogue.
 *
 * README section 12, Admin.1: every rule, its type and dimension, how many
 * scopes override it and how often it has fired. Section 17 adds the governance
 * constraint the UI has to reflect: **a system rule can be disabled but never
 * deleted**, because historical insights cite it. So there is no delete
 * affordance anywhere on this screen — only an enable/disable switch.
 */
import * as React from "react";
import Link from "next/link";
import { ChevronRight, Power, Search, SlidersHorizontal } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatScopeLabel, humanise } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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
import { PageHeader } from "@/components/common/page-header";
import { EmptyState, ErrorState } from "@/components/common/states";
import { TableSkeleton } from "@/components/common/skeletons";
import { StatTile } from "@/components/common/stat-tile";
import { insightTypeMeta } from "@/lib/severity";
import { useRules } from "@/hooks";
import { toRuleSummaries, type RuleSummaryDto } from "./contracts";
import { useUpdateRuleDefinition } from "./admin-client";

function ToggleRuleButton({ rule }: { rule: RuleSummaryDto }) {
  const mutation = useUpdateRuleDefinition(rule.code);
  const label = rule.is_active ? "Disable" : "Enable";
  return (
    <Tooltip
      content={
        rule.is_system
          ? "System rules can be disabled but never deleted — historical insights cite them."
          : `${label} this rule for the whole firm.`
      }
    >
      <Button
        type="button"
        size="sm"
        variant={rule.is_active ? "ghost" : "subtle"}
        className="h-7 px-2 text-2xs"
        loading={mutation.isPending}
        onClick={() => mutation.mutate({ is_active: !rule.is_active })}
      >
        <Power aria-hidden className="size-3" />
        {label}
      </Button>
    </Tooltip>
  );
}

export function RuleCatalogueScreen() {
  const rulesQuery = useRules();
  const [query, setQuery] = React.useState("");
  const [typeFilter, setTypeFilter] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");

  const rules = React.useMemo(() => toRuleSummaries(rulesQuery.data), [rulesQuery.data]);

  const filtered = React.useMemo(() => {
    const needle = query.trim().toLowerCase();
    return rules.filter((rule) => {
      if (typeFilter && rule.insight_type !== typeFilter) return false;
      if (statusFilter === "active" && !rule.is_active) return false;
      if (statusFilter === "disabled" && rule.is_active) return false;
      if (!needle) return true;
      return (
        rule.name.toLowerCase().includes(needle) ||
        rule.code.toLowerCase().includes(needle) ||
        rule.description.toLowerCase().includes(needle)
      );
    });
  }, [rules, query, typeFilter, statusFilter]);

  const totals = React.useMemo(
    () => ({
      active: rules.filter((rule) => rule.is_active).length,
      scopes: rules.reduce((total, rule) => total + rule.config_count, 0),
      fired: rules.reduce((total, rule) => total + rule.fired_count, 0),
      open: rules.reduce((total, rule) => total + rule.open_count, 0),
    }),
    [rules],
  );

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        eyebrow="Configuration"
        title="Rule catalogue"
        description="Every rule the engine can evaluate, what it is scoped to, and how often it has fired."
      >
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative">
            <Search
              aria-hidden
              className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
            />
            <Input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search rules…"
              aria-label="Search rules"
              className="h-8 w-56 pl-8 text-xs"
            />
          </div>
          <Select
            selectSize="sm"
            aria-label="Filter by insight type"
            className="w-36"
            value={typeFilter}
            onChange={(event) => setTypeFilter(event.target.value)}
            placeholder="All types"
            options={[
              { value: "risk", label: "Risk" },
              { value: "opportunity", label: "Opportunity" },
            ]}
          />
          <Select
            selectSize="sm"
            aria-label="Filter by status"
            className="w-36"
            value={statusFilter}
            onChange={(event) => setStatusFilter(event.target.value)}
            placeholder="All statuses"
            options={[
              { value: "active", label: "Active" },
              { value: "disabled", label: "Disabled" },
            ]}
          />
        </div>
      </PageHeader>

      {rulesQuery.isError ? (
        <ErrorState error={rulesQuery.error} onRetry={() => void rulesQuery.refetch()} />
      ) : rulesQuery.isPending ? (
        <TableSkeleton rows={8} columns={6} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatTile
              label="Rules active"
              value={`${totals.active} / ${rules.length}`}
              icon={<SlidersHorizontal aria-hidden className="size-4" />}
              hint="Disabled rules stay catalogued for historical insights"
            />
            <StatTile label="Scoped configs" value={totals.scopes} hint="Live overrides across all scopes" />
            <StatTile label="Insights produced" value={totals.fired} hint="Across every run ever" />
            <StatTile label="Currently open" value={totals.open} hint="Awaiting advisor action" />
          </div>

          <TableWrapper>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Rule</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Dimension</TableHead>
                  <TableHead>Active scopes</TableHead>
                  <TableHead numeric>Weight</TableHead>
                  <TableHead numeric>Fired</TableHead>
                  <TableHead numeric>Open</TableHead>
                  <TableHead className="w-40">Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {filtered.length === 0 ? (
                  <TableEmptyRow colSpan={8}>
                    <EmptyState
                      variant="bare"
                      title="No rules match these filters"
                      description="Clear the search or filters to see the full catalogue."
                      action={
                        <Button
                          size="sm"
                          variant="secondary"
                          onClick={() => {
                            setQuery("");
                            setTypeFilter("");
                            setStatusFilter("");
                          }}
                        >
                          Clear filters
                        </Button>
                      }
                    />
                  </TableEmptyRow>
                ) : (
                  filtered.map((rule) => {
                    const typeMeta = insightTypeMeta(rule.insight_type);
                    return (
                      <TableRow key={rule.id || rule.code}>
                        <TableCell>
                          <Link
                            href={`/rules/${rule.code}`}
                            className="group flex items-start gap-1.5"
                          >
                            <span className="min-w-0">
                              <span
                                className={cn(
                                  "block text-sm font-medium group-hover:text-primary",
                                  !rule.is_active && "text-muted-foreground",
                                )}
                              >
                                {rule.name}
                              </span>
                              <span className="block font-mono text-2xs text-faint-foreground">
                                {rule.code}
                              </span>
                              {rule.description ? (
                                <span className="mt-0.5 block max-w-md text-2xs text-muted-foreground">
                                  {rule.description}
                                </span>
                              ) : null}
                            </span>
                            <ChevronRight
                              aria-hidden
                              className="mt-0.5 size-3.5 shrink-0 text-faint-foreground group-hover:text-primary"
                            />
                          </Link>
                        </TableCell>
                        <TableCell>
                          <Badge variant="severity" className={typeMeta.badgeClass} size="sm">
                            {typeMeta.label}
                          </Badge>
                        </TableCell>
                        <TableCell className="text-xs text-muted-foreground">
                          {humanise(rule.dimension)}
                        </TableCell>
                        <TableCell>
                          {rule.active_scopes.length === 0 ? (
                            <span className="text-2xs text-faint-foreground">
                              catalogue defaults only
                            </span>
                          ) : (
                            <div className="flex flex-wrap gap-1">
                              {rule.active_scopes.slice(0, 3).map((scope) => (
                                <Badge
                                  key={scope.rule_config_id}
                                  size="sm"
                                  variant={scope.is_enabled ? "outline" : "warning"}
                                  className="font-normal"
                                >
                                  {formatScopeLabel(scope.scope_label)}
                                </Badge>
                              ))}
                              {rule.active_scopes.length > 3 ? (
                                <Badge size="sm" variant="neutral" className="font-normal">
                                  +{rule.active_scopes.length - 3}
                                </Badge>
                              ) : null}
                            </div>
                          )}
                        </TableCell>
                        <TableCell numeric className="text-xs tabular-nums">
                          {rule.default_priority_weight}
                        </TableCell>
                        <TableCell numeric className="text-xs tabular-nums">
                          {rule.fired_count}
                        </TableCell>
                        <TableCell numeric className="text-xs tabular-nums">
                          {rule.open_count}
                        </TableCell>
                        <TableCell>
                          <div className="flex items-center gap-1.5">
                            <Badge
                              size="sm"
                              variant={rule.is_active ? "success" : "warning"}
                              dot
                            >
                              {rule.is_active ? "Active" : "Disabled"}
                            </Badge>
                            <ToggleRuleButton rule={rule} />
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })
                )}
              </TableBody>
            </Table>
          </TableWrapper>

          <p className="text-2xs text-faint-foreground">
            System rules cannot be deleted — only disabled. Insights raised in the past cite the
            rule definition and the exact config version that produced them, so both have to stay
            resolvable.
          </p>
        </>
      )}
    </div>
  );
}
