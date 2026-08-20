"use client";

/**
 * Before/after for one audit row.
 *
 * README section 17: every config write lands in `audit_logs` with both sides
 * of the change. The governance value is only realised if the console can show
 * *what* moved, not just that something did — so this flattens both JSON blobs
 * to dotted paths and lists only the paths that differ.
 */
import * as React from "react";
import { ArrowRight, Minus, Plus, Pencil } from "lucide-react";
import { cn } from "@/lib/utils";
import { humanise } from "@/lib/format";
import { EmptyState } from "@/components/common/states";

type Json = unknown;

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** `{"params": {"max_sector_pct": 30}}` → `{"params.max_sector_pct": 30}`. */
function flatten(value: Json, prefix = "", out: Record<string, Json> = {}) {
  if (isPlainObject(value)) {
    const entries = Object.entries(value);
    if (entries.length === 0) {
      out[prefix || "(empty)"] = "{}";
      return out;
    }
    for (const [key, child] of entries) {
      flatten(child, prefix ? `${prefix}.${key}` : key, out);
    }
    return out;
  }
  out[prefix || "(value)"] = value;
  return out;
}

export function renderScalar(value: Json): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "true" : "false";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") return value === "" ? '""' : value;
  if (Array.isArray(value)) return `[${value.length} items]`;
  return JSON.stringify(value);
}

export type DiffKind = "added" | "removed" | "changed";

export interface DiffEntry {
  path: string;
  kind: DiffKind;
  before: Json;
  after: Json;
}

export function diffJson(
  before: Record<string, unknown> | null | undefined,
  after: Record<string, unknown> | null | undefined,
): DiffEntry[] {
  const flatBefore = flatten(before ?? {});
  const flatAfter = flatten(after ?? {});
  const paths = [...new Set([...Object.keys(flatBefore), ...Object.keys(flatAfter)])].sort();

  const entries: DiffEntry[] = [];
  for (const path of paths) {
    const hasBefore = Object.prototype.hasOwnProperty.call(flatBefore, path);
    const hasAfter = Object.prototype.hasOwnProperty.call(flatAfter, path);
    const b = flatBefore[path];
    const a = flatAfter[path];
    if (hasBefore && hasAfter) {
      if (renderScalar(b) === renderScalar(a)) continue;
      entries.push({ path, kind: "changed", before: b, after: a });
    } else if (hasAfter) {
      entries.push({ path, kind: "added", before: undefined, after: a });
    } else {
      entries.push({ path, kind: "removed", before: b, after: undefined });
    }
  }
  return entries;
}

const KIND_META: Record<DiffKind, { label: string; className: string; Icon: typeof Plus }> = {
  added: { label: "added", className: "text-opportunity", Icon: Plus },
  removed: { label: "removed", className: "text-severity-high", Icon: Minus },
  changed: { label: "changed", className: "text-primary", Icon: Pencil },
};

export interface AuditDiffProps {
  before?: Record<string, unknown> | null;
  after?: Record<string, unknown> | null;
  /** Cap the rows shown inline; the rest collapse behind a count. */
  limit?: number;
  className?: string;
}

export function AuditDiff({ before, after, limit, className }: AuditDiffProps) {
  const entries = React.useMemo(() => diffJson(before, after), [before, after]);

  if (entries.length === 0) {
    return (
      <EmptyState
        variant="bare"
        title="No field-level change recorded"
        description="The audit row carries no differing values — the write was a no-op, or the entity stores its detail elsewhere."
        className={cn("py-6", className)}
      />
    );
  }

  const shown = limit ? entries.slice(0, limit) : entries;

  return (
    <div className={cn("flex flex-col gap-1", className)}>
      {shown.map((entry) => {
        const meta = KIND_META[entry.kind];
        const Icon = meta.Icon;
        return (
          <div
            key={entry.path}
            className="grid grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)] items-start gap-2 rounded-md border border-border bg-surface-2/40 px-2.5 py-1.5"
          >
            <div className="flex min-w-0 items-center gap-1.5">
              <Icon aria-hidden className={cn("size-3 shrink-0", meta.className)} />
              <span className="truncate font-mono text-2xs text-muted-foreground" title={entry.path}>
                {entry.path}
              </span>
            </div>
            <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-xs">
              {entry.kind !== "added" ? (
                <span className="truncate text-faint-foreground line-through tabular-nums">
                  {renderScalar(entry.before)}
                </span>
              ) : null}
              {entry.kind === "changed" ? (
                <ArrowRight aria-hidden className="size-3 shrink-0 text-faint-foreground" />
              ) : null}
              {entry.kind !== "removed" ? (
                <span className="truncate font-medium tabular-nums">
                  {renderScalar(entry.after)}
                </span>
              ) : null}
            </div>
          </div>
        );
      })}
      {limit && entries.length > limit ? (
        <p className="text-2xs text-faint-foreground">
          +{entries.length - limit} more field{entries.length - limit === 1 ? "" : "s"} changed
        </p>
      ) : null}
    </div>
  );
}

/** One-line summary for a dense table cell: "3 fields · max_sector_pct 30 → 40". */
export function AuditDiffSummary({
  before,
  after,
  className,
}: {
  before?: Record<string, unknown> | null;
  after?: Record<string, unknown> | null;
  className?: string;
}) {
  const entries = React.useMemo(() => diffJson(before, after), [before, after]);
  if (entries.length === 0) {
    return <span className={cn("text-2xs text-faint-foreground", className)}>no field change</span>;
  }
  const first = entries[0];
  const leaf = first.path.split(".").pop() ?? first.path;
  return (
    <span className={cn("text-2xs text-muted-foreground", className)}>
      <span className="font-medium text-foreground">{humanise(leaf)}</span>{" "}
      {first.kind === "changed" ? (
        <>
          <span className="line-through">{renderScalar(first.before)}</span> →{" "}
          <span className="font-medium text-foreground">{renderScalar(first.after)}</span>
        </>
      ) : (
        <>
          {first.kind} {renderScalar(first.kind === "removed" ? first.before : first.after)}
        </>
      )}
      {entries.length > 1 ? ` · +${entries.length - 1} more` : ""}
    </span>
  );
}
