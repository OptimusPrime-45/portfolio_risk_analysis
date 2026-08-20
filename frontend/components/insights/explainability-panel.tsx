import * as React from "react";
import { Fingerprint, GitCompare, Scale, Sigma } from "lucide-react";
import { cn } from "@/lib/utils";
import { DataPoint } from "@/components/common/stat-tile";
import { Money } from "@/components/common/money";
import { Tooltip } from "@/components/ui/tooltip";
import { Separator } from "@/components/ui/separator";
import { ContributingHoldings } from "./contributing-holdings";
import {
  formatByUnit,
  formatDateTime,
  formatPp,
  formatRupees,
  formatScopeLabel,
  humanise,
  shortFingerprint,
  toNum,
} from "@/lib/format";
import { severityMeta } from "@/lib/severity";
import { OPERATOR } from "@/types/enums";
import type { Severity } from "@/types/enums";
import type { InsightEvidence } from "@/types/insight";

/**
 * "Why this fired" — the README section 7.4 evidence payload, rendered whole.
 *
 * Every field in the stored payload appears here: observed, threshold (with the
 * *scope* that supplied it and its config version), the breach, the
 * contributing holdings, the plain-English `why`, when it was computed and the
 * config fingerprint that makes the run reproducible. Nothing is derived on the
 * client — if a number is on screen it came off the insight row.
 */

const OPERATOR_LABEL: Record<string, string> = {
  [OPERATOR.GT]: "greater than",
  [OPERATOR.LT]: "less than",
  [OPERATOR.OUTSIDE_BAND]: "outside the band",
};

/** Keys rendered by their own dedicated block; everything else is an extra. */
const KNOWN_KEYS = new Set([
  "rule_code",
  "dimension",
  "dimension_value",
  "observed",
  "threshold",
  "breach",
  "contributing_holdings",
  "why",
  "computed_at",
  "config_fingerprint",
]);

type Primitive = string | number | boolean;

function isPrimitive(value: unknown): value is Primitive {
  return (
    typeof value === "string" || typeof value === "number" || typeof value === "boolean"
  );
}

/** Flattens rule-specific extras (band edges, HHI, the losing threshold). */
function collectExtras(evidence: InsightEvidence): [string, Primitive][] {
  const out: [string, Primitive][] = [];
  for (const [key, value] of Object.entries(evidence)) {
    if (KNOWN_KEYS.has(key)) continue;
    if (isPrimitive(value)) {
      out.push([key, value]);
    } else if (value && typeof value === "object" && !Array.isArray(value)) {
      for (const [nested, nestedValue] of Object.entries(value as Record<string, unknown>)) {
        if (isPrimitive(nestedValue)) out.push([`${key}.${nested}`, nestedValue]);
      }
    }
  }
  return out;
}

/** Extra keys on `breach` beyond the two the spec names. */
function collectBreachExtras(breach: InsightEvidence["breach"]): [string, Primitive][] {
  return Object.entries(breach ?? {})
    .filter(([key]) => key !== "magnitude_pp" && key !== "excess_amount")
    .filter(([, value]) => isPrimitive(value)) as [string, Primitive][];
}

export function ExplainabilityPanel({
  evidence,
  severity = "low",
  className,
}: {
  evidence: InsightEvidence | undefined | null;
  severity?: Severity | string;
  className?: string;
}) {
  if (!evidence) {
    return (
      <p className={cn("text-xs text-muted-foreground", className)}>
        No evidence payload was stored for this insight.
      </p>
    );
  }

  const meta = severityMeta(severity);
  const observed = evidence.observed ?? { value: 0, unit: "pct" };
  const threshold = evidence.threshold ?? {
    value: 0,
    unit: "pct",
    operator: OPERATOR.GT,
    source_scope: "global",
    config_version: 0,
  };
  const breach = evidence.breach ?? {};
  const extras = collectExtras(evidence);
  const breachExtras = collectBreachExtras(breach);
  const magnitude = breach.magnitude_pp;
  const excess = breach.excess_amount;

  return (
    <div className={cn("flex flex-col gap-4 text-sm", className)}>
      {/* ---- Observed vs threshold, side by side ---- */}
      <section className="rounded-card border border-border bg-surface-2">
        <div className="grid gap-px overflow-hidden rounded-card bg-border sm:grid-cols-[1fr_auto_1fr]">
          <div className="bg-surface p-3">
            <DataPoint
              label="Observed"
              value={
                <span className={meta.textClass}>
                  {formatByUnit(observed.value, observed.unit)}
                </span>
              }
              hint={
                observed.amount !== undefined && observed.amount !== null ? (
                  <>
                    {"= "}
                    <Money value={observed.amount} className="text-muted-foreground" />
                  </>
                ) : (
                  humanise(String(evidence.dimension_value ?? ""))
                )
              }
              valueClassName="text-base"
            />
          </div>

          <div className="flex items-center justify-center bg-surface px-3 py-2">
            <Tooltip
              content={`Fires when observed is ${
                OPERATOR_LABEL[String(threshold.operator)] ?? String(threshold.operator)
              } the threshold.`}
            >
              <span className="flex items-center gap-1 font-mono text-xs text-faint-foreground">
                <Scale aria-hidden className="size-3.5" />
                {String(threshold.operator)}
              </span>
            </Tooltip>
          </div>

          <div className="bg-surface p-3">
            <DataPoint
              label="Threshold"
              value={formatByUnit(threshold.value, threshold.unit)}
              hint={
                <>
                  {"from "}
                  <span className="text-muted-foreground">
                    {formatScopeLabel(threshold.source_scope)}
                  </span>
                  {` · config v${threshold.config_version}`}
                </>
              }
              valueClassName="text-base"
            />
          </div>
        </div>
      </section>

      {/* ---- Breach ---- */}
      <section className="flex flex-wrap items-start gap-x-6 gap-y-3">
        {magnitude !== undefined && magnitude !== null ? (
          <DataPoint
            label="Breach magnitude"
            value={formatPp(toNum(magnitude))}
            hint="Observed minus threshold, in percentage points"
            valueClassName={meta.textClass}
          />
        ) : null}
        {excess !== undefined && excess !== null ? (
          <DataPoint
            label="Excess amount"
            value={<Money value={excess} className={meta.textClass} />}
            hint={formatRupees(excess)}
          />
        ) : null}
        <DataPoint
          label="Dimension"
          value={evidence.dimension_value || humanise(String(evidence.dimension))}
          hint={humanise(String(evidence.dimension))}
        />
        {breachExtras.map(([key, value]) => (
          <DataPoint
            key={key}
            label={humanise(key)}
            value={typeof value === "boolean" ? (value ? "Yes" : "No") : String(value)}
          />
        ))}
      </section>

      {/* ---- Why, verbatim from the engine ---- */}
      {evidence.why ? (
        <section className="rounded-card border border-border bg-surface-2 px-3 py-2.5">
          <p className="flex items-start gap-2 text-xs leading-relaxed text-muted-foreground">
            <Sigma aria-hidden className="mt-0.5 size-3.5 shrink-0" />
            <span className="text-foreground">{evidence.why}</span>
          </p>
        </section>
      ) : null}

      {/* ---- Contributing holdings ---- */}
      <section>
        <h4 className="mb-2 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
          Contributing holdings
        </h4>
        <ContributingHoldings
          holdings={evidence.contributing_holdings}
          severity={severity}
        />
      </section>

      {/* ---- Rule-specific extras ---- */}
      {extras.length > 0 ? (
        <section>
          <h4 className="mb-2 flex items-center gap-1.5 text-2xs font-medium tracking-wide text-faint-foreground uppercase">
            <GitCompare aria-hidden className="size-3" />
            Rule inputs
          </h4>
          <dl className="grid gap-x-6 gap-y-1.5 sm:grid-cols-2">
            {extras.map(([key, value]) => (
              <div key={key} className="flex items-baseline justify-between gap-3">
                <dt className="truncate text-2xs text-muted-foreground">
                  {humanise(key.replace(/\./g, " "))}
                </dt>
                <dd className="shrink-0 font-mono text-2xs tabular-nums">
                  {typeof value === "boolean" ? (value ? "true" : "false") : String(value)}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ) : null}

      <Separator />

      {/* ---- Provenance ---- */}
      <footer className="flex flex-wrap items-center gap-x-4 gap-y-1 text-2xs text-faint-foreground">
        <span className="font-mono">{String(evidence.rule_code)}</span>
        <span>Computed {formatDateTime(evidence.computed_at)}</span>
        <Tooltip content={evidence.config_fingerprint || "No fingerprint recorded"}>
          <span className="flex items-center gap-1 font-mono">
            <Fingerprint aria-hidden className="size-3" />
            {shortFingerprint(evidence.config_fingerprint)}
          </span>
        </Tooltip>
      </footer>
    </div>
  );
}
