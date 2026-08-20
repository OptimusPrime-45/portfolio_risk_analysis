"use client";

/**
 * The severity band table (README section 8).
 *
 * A band decides both the label an advisor sees and the health-score deduction
 * it carries, so the bands have to tile 0–100 exactly once: no gaps (a score
 * with no band is unclassifiable) and no overlaps (two labels for one score).
 * The backend enforces exactly that; this editor enforces it as you type so the
 * save button never fires a request that is going to 422.
 */
import * as React from "react";
import { AlertTriangle, Check } from "lucide-react";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
  TableWrapper,
} from "@/components/ui/table";
import { SEVERITY_ORDER, severityMeta } from "@/lib/severity";
import { SEVERITIES, type Severity } from "@/types/enums";
import type { SeverityBandDto } from "./contracts";

export interface BandValidation {
  bandErrors: Record<Severity, string | undefined>;
  problems: string[];
  valid: boolean;
}

/** Mirrors `_validate_bands` in `app/api/v1/routes/admin/scoring.py`. */
export function validateSeverityBands(bands: SeverityBandDto[]): BandValidation {
  const bandErrors: Record<string, string | undefined> = {};
  const problems: string[] = [];

  const names = bands.map((band) => band.name);
  const missing = SEVERITIES.filter((severity) => !names.includes(severity));
  if (missing.length > 0) {
    problems.push(`Missing band${missing.length === 1 ? "" : "s"}: ${missing.join(", ")}.`);
  }
  if (new Set(names).size !== names.length) {
    problems.push("The same severity is defined more than once.");
  }

  for (const band of bands) {
    if (!Number.isFinite(band.min_score) || !Number.isFinite(band.max_score)) {
      bandErrors[band.name] = "Both ends of the range are required.";
      continue;
    }
    if (band.min_score > band.max_score) {
      bandErrors[band.name] = "Minimum score is above the maximum.";
    }
    if (band.health_deduction < 0 || band.health_deduction > 100) {
      bandErrors[band.name] = "Health deduction must sit between 0 and 100.";
    }
  }

  const ordered = [...bands].sort((a, b) => a.min_score - b.min_score);
  for (let i = 0; i < ordered.length - 1; i += 1) {
    const lower = ordered[i];
    const upper = ordered[i + 1];
    const gap = upper.min_score - lower.max_score;
    if (gap <= 0) {
      problems.push(`${lower.name} and ${upper.name} overlap.`);
      bandErrors[upper.name] = bandErrors[upper.name] ?? "Overlaps the band below it.";
    } else if (gap > 1) {
      problems.push(
        `Scores between ${lower.max_score} and ${upper.min_score} fall into no band.`,
      );
      bandErrors[upper.name] = bandErrors[upper.name] ?? "Leaves a gap below it.";
    }
  }

  if (ordered.length > 0) {
    if (ordered[0].min_score > 0) problems.push("The lowest band must start at 0.");
    if (ordered[ordered.length - 1].max_score < 100) {
      problems.push("The highest band must reach 100.");
    }
  }

  return {
    bandErrors: bandErrors as Record<Severity, string | undefined>,
    problems,
    valid: problems.length === 0 && Object.values(bandErrors).every((error) => !error),
  };
}

function ScoreCell({
  value,
  onChange,
  invalid,
  disabled,
  label,
  max = 100,
}: {
  value: number;
  onChange: (next: number) => void;
  invalid?: boolean;
  disabled?: boolean;
  label: string;
  max?: number;
}) {
  const [draft, setDraft] = React.useState<string | null>(null);
  const display = draft ?? (Number.isFinite(value) ? String(value) : "");
  return (
    <Input
      type="number"
      inputMode="decimal"
      min={0}
      max={max}
      step={1}
      aria-label={label}
      className="h-8 text-right text-xs tabular-nums"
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
  );
}

export interface SeverityBandEditorProps {
  bands: SeverityBandDto[];
  onChange: (bands: SeverityBandDto[]) => void;
  disabled?: boolean;
  className?: string;
}

export function SeverityBandEditor({
  bands,
  onChange,
  disabled,
  className,
}: SeverityBandEditorProps) {
  const validation = React.useMemo(() => validateSeverityBands(bands), [bands]);

  const ordered = React.useMemo(
    () =>
      [...bands].sort(
        (a, b) => SEVERITY_ORDER.indexOf(a.name) - SEVERITY_ORDER.indexOf(b.name),
      ),
    [bands],
  );

  const update = (name: Severity, patch: Partial<SeverityBandDto>) => {
    onChange(bands.map((band) => (band.name === name ? { ...band, ...patch } : band)));
  };

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      {/* Coverage strip: the whole point is that 0–100 is tiled exactly once. */}
      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-3">
        {[...bands]
          .sort((a, b) => a.min_score - b.min_score)
          .map((band) => {
            const width = Math.max(0, band.max_score - band.min_score);
            return (
              <span
                key={band.name}
                aria-hidden
                className={cn("h-full", severityMeta(band.name).barClass)}
                style={{ width: `${width}%` }}
              />
            );
          })}
      </div>
      <div className="flex justify-between text-2xs text-faint-foreground tabular-nums">
        <span>0</span>
        <span>50</span>
        <span>100</span>
      </div>

      <TableWrapper>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Band</TableHead>
              <TableHead numeric className="w-24">
                Min score
              </TableHead>
              <TableHead numeric className="w-24">
                Max score
              </TableHead>
              <TableHead numeric className="w-28">
                Health deduction
              </TableHead>
              <TableHead className="w-28">Colour token</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {ordered.map((band) => {
              const meta = severityMeta(band.name);
              const error = validation.bandErrors[band.name];
              return (
                <TableRow key={band.name}>
                  <TableCell>
                    <Badge variant="severity" className={meta.badgeClass}>
                      {meta.label}
                    </Badge>
                    {error ? (
                      <p className="mt-1 flex items-center gap-1 text-2xs text-danger">
                        <AlertTriangle aria-hidden className="size-3" />
                        {error}
                      </p>
                    ) : null}
                  </TableCell>
                  <TableCell numeric>
                    <ScoreCell
                      label={`${band.name} minimum score`}
                      value={band.min_score}
                      invalid={Boolean(error)}
                      disabled={disabled}
                      onChange={(next) => update(band.name, { min_score: next })}
                    />
                  </TableCell>
                  <TableCell numeric>
                    <ScoreCell
                      label={`${band.name} maximum score`}
                      value={band.max_score}
                      invalid={Boolean(error)}
                      disabled={disabled}
                      onChange={(next) => update(band.name, { max_score: next })}
                    />
                  </TableCell>
                  <TableCell numeric>
                    <ScoreCell
                      label={`${band.name} health deduction`}
                      value={band.health_deduction}
                      invalid={Boolean(error)}
                      disabled={disabled}
                      onChange={(next) => update(band.name, { health_deduction: next })}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label={`${band.name} colour token`}
                      className="h-8 text-xs"
                      value={band.colour_token}
                      disabled={disabled}
                      onChange={(event) =>
                        update(band.name, { colour_token: event.target.value })
                      }
                    />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </TableWrapper>

      {validation.problems.length > 0 ? (
        <ul className="flex flex-col gap-0.5">
          {validation.problems.map((problem) => (
            <li key={problem} className="flex items-center gap-1.5 text-2xs text-danger">
              <AlertTriangle aria-hidden className="size-3" />
              {problem}
            </li>
          ))}
        </ul>
      ) : (
        <p className="flex items-center gap-1.5 text-2xs text-success">
          <Check aria-hidden className="size-3" />
          Bands tile 0–100 with no gaps or overlaps.
        </p>
      )}

      <p className="text-2xs text-faint-foreground">
        Health score = clamp(100 − Σ deductions, 0, 100), capped once per rule so ten low-severity
        items cannot sink a sound portfolio.
      </p>
    </div>
  );
}
