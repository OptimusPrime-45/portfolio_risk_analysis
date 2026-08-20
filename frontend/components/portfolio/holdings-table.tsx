"use client";

import * as React from "react";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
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
import { Money, Pct } from "@/components/common/money";
import { EmptyState } from "@/components/common/states";
import { formatDate, formatPct, humanise, toNum } from "@/lib/format";
import { STALE_PRICE_DAYS } from "@/types/enums";
import type { Holding } from "@/types/portfolio";

/**
 * The normalised holdings grid.
 *
 * Two guardrails from README section 17 are visible on the row itself rather
 * than buried in a banner: an unmapped instrument is chipped (never silently
 * classified as equity) and a price older than `STALE_PRICE_DAYS` is chipped
 * next to the date it was taken.
 */

type SortKey =
  | "name"
  | "asset_class"
  | "current_value"
  | "invested_value"
  | "unrealised_gain"
  | "absolute_return_pct"
  | "weight_pct";

const COLUMNS: { key: SortKey; label: string; numeric?: boolean }[] = [
  { key: "name", label: "Instrument" },
  { key: "asset_class", label: "Class" },
  { key: "invested_value", label: "Invested", numeric: true },
  { key: "current_value", label: "Current", numeric: true },
  { key: "unrealised_gain", label: "Gain / loss", numeric: true },
  { key: "absolute_return_pct", label: "Return", numeric: true },
  { key: "weight_pct", label: "Weight", numeric: true },
];

function resolveAssetClass(holding: Holding): string {
  return holding.asset_class ?? holding.instrument.asset_class ?? "unclassified";
}

function sortValue(holding: Holding, key: SortKey): number | string {
  switch (key) {
    case "name":
      return holding.instrument.name.toLowerCase();
    case "asset_class":
      return resolveAssetClass(holding);
    default:
      return toNum(holding[key]);
  }
}

function isStale(holding: Holding): boolean {
  if (!holding.price_date) return false;
  const priced = new Date(holding.price_date).getTime();
  if (Number.isNaN(priced)) return false;
  return Date.now() - priced > STALE_PRICE_DAYS * 24 * 60 * 60 * 1000;
}

export function HoldingsTable({
  holdings,
  className,
  searchable = true,
  maxRows,
  caption,
}: {
  holdings: Holding[] | undefined;
  className?: string;
  searchable?: boolean;
  /** Cap the rows, e.g. the top-10 block on the summary screen. */
  maxRows?: number;
  caption?: React.ReactNode;
}) {
  const [sortKey, setSortKey] = React.useState<SortKey>("current_value");
  const [descending, setDescending] = React.useState(true);
  const [search, setSearch] = React.useState("");

  const rows = React.useMemo(() => {
    const query = search.trim().toLowerCase();
    const filtered = (holdings ?? []).filter((holding) => {
      if (!query) return true;
      return (
        holding.instrument.name.toLowerCase().includes(query) ||
        (holding.instrument.isin ?? "").toLowerCase().includes(query) ||
        (holding.sector ?? holding.instrument.sector ?? "").toLowerCase().includes(query) ||
        resolveAssetClass(holding).includes(query)
      );
    });
    const sorted = [...filtered].sort((a, b) => {
      const left = sortValue(a, sortKey);
      const right = sortValue(b, sortKey);
      const result =
        typeof left === "string" && typeof right === "string"
          ? left.localeCompare(right)
          : Number(left) - Number(right);
      return descending ? -result : result;
    });
    return maxRows ? sorted.slice(0, maxRows) : sorted;
  }, [holdings, search, sortKey, descending, maxRows]);

  function toggleSort(key: SortKey) {
    if (key === sortKey) {
      setDescending((value) => !value);
      return;
    }
    setSortKey(key);
    setDescending(key !== "name" && key !== "asset_class");
  }

  if ((holdings ?? []).length === 0) {
    return (
      <EmptyState
        title="No holdings in this snapshot"
        description="Upload a CAS or holdings file for this client to populate the portfolio."
        className={className}
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {searchable ? (
        <div className="relative w-full max-w-xs">
          <Search
            aria-hidden
            className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
          />
          <Input
            aria-label="Search holdings"
            placeholder="Search instrument, ISIN or sector"
            className="h-8 pl-8 text-xs"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </div>
      ) : null}

      <TableWrapper>
        <Table>
          <TableHeader>
            <TableRow>
              {COLUMNS.map((column) => (
                <TableHead
                  key={column.key}
                  className={cn(column.numeric && "text-right", "whitespace-nowrap")}
                >
                  <button
                    type="button"
                    onClick={() => toggleSort(column.key)}
                    className={cn(
                      "inline-flex items-center gap-1 transition-colors hover:text-foreground",
                      sortKey === column.key && "text-foreground",
                    )}
                  >
                    {column.label}
                    {sortKey === column.key ? (
                      descending ? (
                        <ArrowDown aria-hidden className="size-3" />
                      ) : (
                        <ArrowUp aria-hidden className="size-3" />
                      )
                    ) : null}
                  </button>
                </TableHead>
              ))}
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.length === 0 ? (
              <TableEmptyRow colSpan={COLUMNS.length}>
                <span className="text-xs text-muted-foreground">
                  No holding matches that search.
                </span>
              </TableEmptyRow>
            ) : (
              rows.map((holding) => {
                const stale = isStale(holding);
                return (
                  <TableRow key={holding.id}>
                    <TableCell className="max-w-[280px]">
                      <div className="flex flex-col gap-0.5">
                        <span className="flex items-center gap-1.5">
                          <span className="truncate font-medium">
                            {holding.instrument.name}
                          </span>
                          {holding.instrument.is_unmapped ? (
                            <Tooltip content="This instrument did not match the master; it is bucketed as Unclassified rather than assumed to be equity.">
                              <Badge size="sm" variant="warning">
                                Unmapped
                              </Badge>
                            </Tooltip>
                          ) : null}
                        </span>
                        <span className="truncate text-2xs text-faint-foreground">
                          {[
                            holding.instrument.isin,
                            humanise(holding.instrument.instrument_type),
                            holding.sector ?? holding.instrument.sector,
                            holding.amc ?? holding.instrument.amc_or_issuer,
                          ]
                            .filter(Boolean)
                            .join(" · ")}
                        </span>
                      </div>
                    </TableCell>
                    <TableCell className="whitespace-nowrap">
                      <span className="text-xs">{humanise(resolveAssetClass(holding))}</span>
                      {holding.price_date ? (
                        <span
                          className={cn(
                            "mt-0.5 block text-2xs",
                            stale ? "text-warning" : "text-faint-foreground",
                          )}
                        >
                          {stale ? `Stale · ${formatDate(holding.price_date)}` : formatDate(holding.price_date)}
                        </span>
                      ) : null}
                    </TableCell>
                    <TableCell className="text-right">
                      <Money value={holding.invested_value} />
                    </TableCell>
                    <TableCell className="text-right font-medium">
                      <Money value={holding.current_value} />
                    </TableCell>
                    <TableCell className="text-right">
                      <Money value={holding.unrealised_gain} signed tone />
                    </TableCell>
                    <TableCell className="text-right">
                      <Pct value={holding.absolute_return_pct} signed tone />
                    </TableCell>
                    <TableCell className="text-right text-muted-foreground">
                      {formatPct(holding.weight_pct)}
                    </TableCell>
                  </TableRow>
                );
              })
            )}
          </TableBody>
        </Table>
      </TableWrapper>
      {caption ? <p className="text-2xs text-faint-foreground">{caption}</p> : null}
    </div>
  );
}
