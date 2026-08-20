"use client";

/**
 * Per-asset-class min / target / max bands with live validation.
 *
 * Two invariants, both from README section 9.3: `Σ target_pct = 100` and
 * `min ≤ target ≤ max`. Both are checked as the admin types and both block the
 * save — a model portfolio that does not sum to 100 makes every allocation
 * drift figure downstream meaningless.
 *
 * Reused by the model portfolio editor and by the `model_allocation` band
 * parameter inside the rule config form, so the two cannot disagree.
 */
import * as React from "react";
import { AlertTriangle, Check, RotateCcw } from "lucide-react";
import { cn } from "@/lib/utils";
import { humanise } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { BandMeter } from "@/components/ui/progress";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from "@/components/ui/table";
import { ASSET_CLASSES } from "@/types/enums";

export interface AllocationRow {
  asset_class: string;
  min_pct: number;
  target_pct: number;
  max_pct: number;
}

export interface AllocationValidation {
  /** Row index → the first problem found on that row. */
  rowErrors: Record<number, string>;
  targetTotal: number;
  totalOk: boolean;
  valid: boolean;
}

/** ±0.01 tolerance, matching the backend's Decimal comparison. */
export const TARGET_TOTAL_TOLERANCE = 0.01;

export function validateAllocations(
  rows: AllocationRow[],
  options: { requireTotal100?: boolean } = {},
): AllocationValidation {
  const { requireTotal100 = true } = options;
  const rowErrors: Record<number, string> = {};

  rows.forEach((row, index) => {
    if (![row.min_pct, row.target_pct, row.max_pct].every(Number.isFinite)) {
      rowErrors[index] = "All three values are required.";
      return;
    }
    if (row.min_pct < 0 || row.max_pct > 100) {
      rowErrors[index] = "Bands must sit between 0% and 100%.";
      return;
    }
    if (row.min_pct > row.target_pct) {
      rowErrors[index] = "Minimum is above the target.";
      return;
    }
    if (row.target_pct > row.max_pct) {
      rowErrors[index] = "Target is above the maximum.";
    }
  });

  const targetTotal = rows.reduce(
    (total, row) => total + (Number.isFinite(row.target_pct) ? row.target_pct : 0),
    0,
  );
  const totalOk = !requireTotal100 || Math.abs(targetTotal - 100) <= TARGET_TOTAL_TOLERANCE;

  return {
    rowErrors,
    targetTotal,
    totalOk,
    valid: totalOk && Object.keys(rowErrors).length === 0,
  };
}

/** A numeric cell that lets the admin type freely and normalises on blur. */
function PctCell({
  value,
  onChange,
  disabled,
  invalid,
  label,
}: {
  value: number;
  onChange: (next: number) => void;
  disabled?: boolean;
  invalid?: boolean;
  label: string;
}) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const display = draft ?? (Number.isFinite(value) ? String(value) : "");

  return (
    <div className="relative">
      <Input
        type="number"
        inputMode="decimal"
        min={0}
        max={100}
        step={0.5}
        aria-label={label}
        className="h-8 pr-6 text-right text-xs tabular-nums"
        value={display}
        invalid={invalid}
        disabled={disabled}
        onChange={(event) => {
          setDraft(event.target.value);
          const parsed = Number(event.target.value);
          if (event.target.value !== "" && Number.isFinite(parsed)) onChange(parsed);
        }}
        onBlur={() => setDraft(null)}
      />
      <span
        aria-hidden
        className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-2xs text-faint-foreground"
      >
        %
      </span>
    </div>
  );
}

export interface AllocationBandEditorProps {
  rows: AllocationRow[];
  onChange: (rows: AllocationRow[]) => void;
  disabled?: boolean;
  /** Off for rule params such as `model_allocation` used as a tolerance shape. */
  requireTotal100?: boolean;
  /** Actual portfolio weights, when the caller has them, for the band meter. */
  actualByAssetClass?: Record<string, number>;
  onReset?: () => void;
  className?: string;
}

export function AllocationBandEditor({
  rows,
  onChange,
  disabled,
  requireTotal100 = true,
  actualByAssetClass,
  onReset,
  className,
}: AllocationBandEditorProps) {
  const validation = React.useMemo(
    () => validateAllocations(rows, { requireTotal100 }),
    [rows, requireTotal100],
  );

  const update = (index: number, patch: Partial<AllocationRow>) => {
    onChange(rows.map((row, i) => (i === index ? { ...row, ...patch } : row)));
  };

  const missing = ASSET_CLASSES.filter(
    (assetClass) => !rows.some((row) => row.asset_class === assetClass),
  );

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <TableWrapper>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Asset class</TableHead>
              <TableHead numeric className="w-24">
                Min
              </TableHead>
              <TableHead numeric className="w-24">
                Target
              </TableHead>
              <TableHead numeric className="w-24">
                Max
              </TableHead>
              <TableHead className="w-48">Band</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((row, index) => {
              const error = validation.rowErrors[index];
              const actual = actualByAssetClass?.[row.asset_class];
              return (
                <TableRow key={row.asset_class} className={error ? "bg-danger-soft/40" : undefined}>
                  <TableCell className="font-medium">
                    {humanise(row.asset_class)}
                    {error ? (
                      <p className="flex items-center gap-1 text-2xs font-normal text-danger">
                        <AlertTriangle aria-hidden className="size-3" />
                        {error}
                      </p>
                    ) : null}
                  </TableCell>
                  <TableCell numeric>
                    <PctCell
                      label={`${row.asset_class} minimum`}
                      value={row.min_pct}
                      invalid={Boolean(error)}
                      disabled={disabled}
                      onChange={(next) => update(index, { min_pct: next })}
                    />
                  </TableCell>
                  <TableCell numeric>
                    <PctCell
                      label={`${row.asset_class} target`}
                      value={row.target_pct}
                      invalid={Boolean(error) || !validation.totalOk}
                      disabled={disabled}
                      onChange={(next) => update(index, { target_pct: next })}
                    />
                  </TableCell>
                  <TableCell numeric>
                    <PctCell
                      label={`${row.asset_class} maximum`}
                      value={row.max_pct}
                      invalid={Boolean(error)}
                      disabled={disabled}
                      onChange={(next) => update(index, { max_pct: next })}
                    />
                  </TableCell>
                  <TableCell>
                    <BandMeter
                      value={actual ?? row.target_pct}
                      min={row.min_pct}
                      max={row.max_pct}
                      target={row.target_pct}
                      scaleMax={100}
                    />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableWrapper>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-xs text-muted-foreground">Σ target</span>
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium tabular-nums",
              validation.totalOk
                ? "border-success/25 bg-success-soft text-success"
                : "border-danger/25 bg-danger-soft text-danger",
            )}
          >
            {validation.totalOk ? (
              <Check aria-hidden className="size-3" />
            ) : (
              <AlertTriangle aria-hidden className="size-3" />
            )}
            {validation.targetTotal.toFixed(2)}%
          </span>
          {requireTotal100 && !validation.totalOk ? (
            <span className="text-2xs text-danger">
              Targets must sum to 100.00% (±0.01) before this can be saved.
            </span>
          ) : null}
          {missing.length > 0 ? (
            <span className="text-2xs text-faint-foreground">
              Not modelled: {missing.map(humanise).join(", ")}
            </span>
          ) : null}
        </div>

        {onReset ? (
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={disabled}
            onClick={onReset}
            className="text-2xs"
          >
            <RotateCcw aria-hidden className="size-3" />
            Reset bands
          </Button>
        ) : null}
      </div>
    </div>
  );
}
