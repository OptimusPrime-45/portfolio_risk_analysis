"use client";

/**
 * The threshold form, rendered entirely from `param_schema_json`.
 *
 * Nothing in here knows what a sector limit or an idle-cash floor is. Each
 * param descriptor carries `{type, label, min, max, step, help}` and this file
 * turns that into the right control — ₹ affordance for currency, % for
 * percent, a min/max pair for a band, a per-asset-class grid for a matrix band.
 * Adding rule #11 to the backend catalogue therefore needs **no UI change**.
 *
 * The second job is showing *inheritance*. A config row stores only the keys
 * the admin actually set (README section 7.3, "merged key by key"), so every
 * row here says whether its value is inherited — and from which scope — or
 * overridden at the scope being edited.
 */
import * as React from "react";
import { CornerDownRight, Undo2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { formatRupees, formatScopeLabel } from "@/lib/format";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { BandMeter } from "@/components/ui/progress";
import { Separator } from "@/components/ui/separator";
import { Tooltip } from "@/components/ui/tooltip";
import { EmptyState } from "@/components/common/states";
import type { Dict } from "./contracts";
import {
  describeParamValue,
  paramValuesEqual,
  readMatrixBand,
  readRangeBand,
  type ParamField,
} from "./param-schema";
import { DEFAULT_SOURCE, type Resolution } from "./resolve";
import { AllocationBandEditor, type AllocationRow } from "./allocation-band-editor";

// ---------------------------------------------------------------------------
// Primitive inputs
// ---------------------------------------------------------------------------
interface NumericInputProps {
  id: string;
  value: number | null;
  onChange: (next: number | null) => void;
  field?: Pick<ParamField, "min" | "max" | "step">;
  disabled?: boolean;
  prefix?: string;
  suffix?: string;
  ariaLabel?: string;
  className?: string;
}

/**
 * Controlled number field that keeps a local draft while the admin types, so
 * partial input ("3.", "-") does not get rewritten mid-keystroke, and snaps
 * back to the canonical value on blur.
 */
function NumericInput({
  id,
  value,
  onChange,
  field,
  disabled,
  prefix,
  suffix,
  ariaLabel,
  className,
}: NumericInputProps) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const display = draft ?? (value === null || value === undefined ? "" : String(value));

  return (
    <div className={cn("relative", className)}>
      {prefix ? (
        <span
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-sm text-muted-foreground"
        >
          {prefix}
        </span>
      ) : null}
      <Input
        id={id}
        type="number"
        inputMode="decimal"
        aria-label={ariaLabel}
        min={field?.min}
        max={field?.max}
        step={field?.step ?? "any"}
        disabled={disabled}
        value={display}
        className={cn(
          "tabular-nums",
          prefix && "pl-7",
          suffix && "pr-8",
        )}
        onChange={(event) => {
          setDraft(event.target.value);
          if (event.target.value === "") {
            onChange(null);
            return;
          }
          const parsed = Number(event.target.value);
          if (Number.isFinite(parsed)) onChange(parsed);
        }}
        onBlur={() => setDraft(null)}
      />
      {suffix ? (
        <span
          aria-hidden
          className="pointer-events-none absolute top-1/2 right-3 -translate-y-1/2 text-sm text-muted-foreground"
        >
          {suffix}
        </span>
      ) : null}
    </div>
  );
}

function toNumberOrNull(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

// ---------------------------------------------------------------------------
// One param row
// ---------------------------------------------------------------------------
interface ParamRowProps {
  field: ParamField;
  /** Value in force at this scope (override if set, otherwise inherited). */
  value: unknown;
  inheritedValue: unknown;
  inheritedFrom: string;
  isOverridden: boolean;
  onChange: (next: unknown) => void;
  onInherit: () => void;
  disabled?: boolean;
}

function ParamRow({
  field,
  value,
  inheritedValue,
  inheritedFrom,
  isOverridden,
  onChange,
  onInherit,
  disabled,
}: ParamRowProps) {
  const controlId = React.useId();

  const sourceLabel =
    inheritedFrom === DEFAULT_SOURCE
      ? "Rule default"
      : formatScopeLabel(inheritedFrom);

  const control = (() => {
    switch (field.type) {
      case "currency":
        return (
          <div className="flex flex-col gap-1">
            <NumericInput
              id={controlId}
              value={toNumberOrNull(value)}
              onChange={onChange}
              field={field}
              disabled={disabled}
              prefix="₹"
            />
            <span className="text-2xs text-faint-foreground tabular-nums">
              {formatRupees(toNumberOrNull(value) ?? 0)}
            </span>
          </div>
        );

      case "percent":
        return (
          <NumericInput
            id={controlId}
            value={toNumberOrNull(value)}
            onChange={onChange}
            field={field}
            disabled={disabled}
            suffix="%"
          />
        );

      case "integer":
      case "number":
        return (
          <NumericInput
            id={controlId}
            value={toNumberOrNull(value)}
            onChange={onChange}
            field={{ ...field, step: field.step ?? (field.type === "integer" ? 1 : undefined) }}
            disabled={disabled}
          />
        );

      case "boolean":
        return (
          <label className="flex h-9 items-center gap-2 text-sm">
            <input
              id={controlId}
              type="checkbox"
              className="size-4 accent-[var(--color-primary)]"
              checked={value === true}
              disabled={disabled}
              onChange={(event) => onChange(event.target.checked)}
            />
            <span className="text-muted-foreground">{value === true ? "On" : "Off"}</span>
          </label>
        );

      case "string":
        return (
          <Input
            id={controlId}
            value={typeof value === "string" ? value : ""}
            disabled={disabled}
            onChange={(event) => onChange(event.target.value)}
          />
        );

      case "band": {
        if (field.bandKind === "matrix") {
          const matrix = readMatrixBand(value);
          const rows: AllocationRow[] = Object.entries(matrix).map(([assetClass, band]) => ({
            asset_class: assetClass,
            min_pct: band.min,
            target_pct: band.target,
            max_pct: band.max,
          }));
          if (rows.length === 0) {
            return (
              <p className="text-xs text-muted-foreground">
                No bands stored at this scope yet — inherited from{" "}
                <span className="font-medium">{sourceLabel}</span>.
              </p>
            );
          }
          return (
            <AllocationBandEditor
              rows={rows}
              disabled={disabled}
              requireTotal100={false}
              onChange={(next) => {
                const out: Dict = {};
                for (const row of next) {
                  out[row.asset_class] = {
                    min: row.min_pct,
                    target: row.target_pct,
                    max: row.max_pct,
                  };
                }
                onChange(out);
              }}
            />
          );
        }

        const band = readRangeBand(value);
        return (
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <NumericInput
                id={`${controlId}-min`}
                ariaLabel={`${field.label} minimum`}
                value={band.min}
                field={field}
                disabled={disabled}
                suffix="%"
                className="flex-1"
                onChange={(next) => onChange({ ...band, min: next ?? 0 })}
              />
              <span className="text-xs text-faint-foreground">to</span>
              <NumericInput
                id={`${controlId}-max`}
                ariaLabel={`${field.label} maximum`}
                value={band.max}
                field={field}
                disabled={disabled}
                suffix="%"
                className="flex-1"
                onChange={(next) => onChange({ ...band, max: next ?? 0 })}
              />
            </div>
            <BandMeter
              value={(band.min + band.max) / 2}
              min={band.min}
              max={band.max}
              scaleMax={field.max ?? 100}
            />
            {band.min > band.max ? (
              <p className="text-2xs text-danger">Minimum is above the maximum.</p>
            ) : null}
          </div>
        );
      }

      default:
        return null;
    }
  })();

  const outOfRange = (() => {
    const n = toNumberOrNull(value);
    if (n === null) return null;
    if (field.min !== undefined && n < field.min) return `Below the allowed minimum of ${field.min}.`;
    if (field.max !== undefined && n > field.max) return `Above the allowed maximum of ${field.max}.`;
    return null;
  })();

  return (
    <div
      className={cn(
        "grid gap-3 rounded-md border px-3 py-3 transition-colors md:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]",
        isOverridden ? "border-primary/30 bg-primary-soft/30" : "border-border bg-surface",
      )}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-1.5">
          <Label htmlFor={controlId} className="text-xs font-medium text-foreground">
            {field.label}
          </Label>
          {isOverridden ? (
            <Badge size="sm" variant="primary">
              Overridden here
            </Badge>
          ) : (
            <Tooltip content={`Value comes from ${sourceLabel}. Nothing is stored at this scope.`}>
              <Badge size="sm" variant="neutral" className="font-normal">
                Inherited · {sourceLabel}
              </Badge>
            </Tooltip>
          )}
        </div>
        <p className="mt-0.5 font-mono text-2xs text-faint-foreground">{field.key}</p>
        {field.help ? (
          <p className="mt-1 text-2xs text-muted-foreground">{field.help}</p>
        ) : null}
        {isOverridden ? (
          <p className="mt-1.5 flex items-center gap-1 text-2xs text-faint-foreground">
            <CornerDownRight aria-hidden className="size-3" />
            Was {describeParamValue(field, inheritedValue)} from {sourceLabel}
          </p>
        ) : null}
      </div>

      <div className="flex flex-col gap-1.5">
        {control}
        {outOfRange ? <p className="text-2xs text-danger">{outOfRange}</p> : null}
        {isOverridden ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            className="h-6 self-start px-1.5 text-2xs"
            disabled={disabled}
            onClick={onInherit}
          >
            <Undo2 aria-hidden className="size-3" />
            Revert to inherited
          </Button>
        ) : null}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------------------
// The form
// ---------------------------------------------------------------------------
export interface RuleConfigFormProps {
  fields: ParamField[];
  /** Everything the selected scope would inherit if it stored nothing. */
  inherited: Resolution;
  /** The partial override being drafted at the selected scope. */
  overrides: Dict;
  onOverridesChange: (next: Dict) => void;
  priorityWeight: number | null;
  onPriorityWeightChange: (next: number | null) => void;
  minOpportunityAmount: number | null;
  onMinOpportunityAmountChange: (next: number | null) => void;
  isEnabled: boolean;
  onIsEnabledChange: (next: boolean) => void;
  defaultPriorityWeight: number;
  disabled?: boolean;
  className?: string;
}

export function RuleConfigForm({
  fields,
  inherited,
  overrides,
  onOverridesChange,
  priorityWeight,
  onPriorityWeightChange,
  minOpportunityAmount,
  onMinOpportunityAmountChange,
  isEnabled,
  onIsEnabledChange,
  defaultPriorityWeight,
  disabled,
  className,
}: RuleConfigFormProps) {
  const weightId = React.useId();
  const minAmountId = React.useId();

  const setValue = (key: string, next: unknown) => {
    onOverridesChange({ ...overrides, [key]: next });
  };

  const inheritKey = (key: string) => {
    const next = { ...overrides };
    delete next[key];
    onOverridesChange(next);
  };

  if (fields.length === 0) {
    return (
      <EmptyState
        title="This rule has no editable parameters"
        description="Its param_schema_json is empty, so there is nothing to threshold. Add a schema to the rule definition to make it configurable here."
      />
    );
  }

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      {fields.map((field) => {
        const isOverridden = Object.prototype.hasOwnProperty.call(overrides, field.key);
        const inheritedValue = inherited.values[field.key];
        const value = isOverridden ? overrides[field.key] : inheritedValue;
        return (
          <ParamRow
            key={field.key}
            field={field}
            value={value}
            inheritedValue={inheritedValue}
            inheritedFrom={inherited.sources[field.key] ?? DEFAULT_SOURCE}
            isOverridden={isOverridden}
            disabled={disabled}
            onChange={(next) => setValue(field.key, next)}
            onInherit={() => inheritKey(field.key)}
          />
        );
      })}

      <Separator className="my-1" />

      <div className="grid gap-3 md:grid-cols-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor={weightId} hint={`default ${defaultPriorityWeight}`}>
            Priority weight
          </Label>
          <NumericInput
            id={weightId}
            value={priorityWeight}
            onChange={onPriorityWeightChange}
            field={{ min: 1, max: 10, step: 1 }}
            disabled={disabled}
          />
          <p className="text-2xs text-faint-foreground">
            Feeds <code className="font-mono">rule_norm</code> in the priority score. Leave blank to
            inherit.
          </p>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label htmlFor={minAmountId}>Minimum opportunity amount</Label>
          <NumericInput
            id={minAmountId}
            value={minOpportunityAmount}
            onChange={onMinOpportunityAmountChange}
            field={{ min: 0, step: 5000 }}
            disabled={disabled}
            prefix="₹"
          />
          <p className="text-2xs text-faint-foreground">
            Findings below this are suppressed but still logged, so an advisor can ask why a rule
            did not fire.
          </p>
        </div>

        <div className="flex flex-col gap-1.5">
          <Label>Rule at this scope</Label>
          <label className="flex h-9 items-center gap-2 rounded-md border border-border bg-surface px-3 text-sm">
            <input
              type="checkbox"
              className="size-4 accent-[var(--color-primary)]"
              checked={isEnabled}
              disabled={disabled}
              onChange={(event) => onIsEnabledChange(event.target.checked)}
            />
            <span className={isEnabled ? "text-foreground" : "text-muted-foreground"}>
              {isEnabled ? "Enabled" : "Suppressed"}
            </span>
          </label>
          <p className="text-2xs text-faint-foreground">
            Suppressing stops this rule firing for the selected scope without touching the catalogue.
          </p>
        </div>
      </div>
    </div>
  );
}

/**
 * Drop keys whose drafted override is identical to what would be inherited —
 * storing them would be a no-op version that muddies the audit trail.
 */
export function pruneRedundantOverrides(overrides: Dict, inherited: Resolution): Dict {
  const out: Dict = {};
  for (const [key, value] of Object.entries(overrides)) {
    if (paramValuesEqual(value, inherited.values[key])) continue;
    out[key] = value;
  }
  return out;
}
