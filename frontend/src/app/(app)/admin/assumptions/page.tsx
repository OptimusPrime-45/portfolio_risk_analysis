"use client";

/**
 * Capital-market assumptions: edit, version, re-run, compare.
 *
 * This screen is the product's defensibility argument made operable. Every goal
 * probability in the system resolves to the active set here, editing always
 * creates a NEW version rather than overwriting, and the re-run shows exactly
 * how much of each client's number depended on the assumption rather than on
 * their portfolio.
 */

import { useCallback, useEffect, useState } from "react";

import { BookImpact, type BookSnapshot } from "@/components/book-impact";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/ui";
import { ApiError, api } from "@/lib/api-client";
import { cn } from "@/lib/cn";
import { formatDate } from "@/lib/format";
import { useAuth } from "@/lib/auth-context";
import { useApi } from "@/lib/use-api";
import type { AssumptionSet, AuditLogEntry } from "@/lib/types";

interface EntryDraft {
  asset_class: string;
  expected_return_pct: string;
  volatility_pct: string;
}

type Phase = "idle" | "saving" | "rerunning" | "done";

export default function AssumptionsPage() {
  const { user } = useAuth();

  const active = useApi(() => api.activeAssumptionSet());
  const history = useApi(() => api.assumptionSets());
  const audit = useApi(() => api.assumptionAuditLog());

  const [entries, setEntries] = useState<EntryDraft[]>([]);
  const [concentrationK, setConcentrationK] = useState("0.5");
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);
  const [before, setBefore] = useState<BookSnapshot | null>(null);
  const [after, setAfter] = useState<BookSnapshot | null>(null);

  // Seed the editable draft from whichever set is active.
  useEffect(() => {
    if (!active.data) return;
    setEntries(
      active.data.entries.map((entry) => ({
        asset_class: entry.asset_class,
        expected_return_pct: String(entry.expected_return_pct),
        volatility_pct: String(entry.volatility_pct),
      })),
    );
    setConcentrationK(String(active.data.concentration_k));
  }, [active.data]);

  const updateEntry = useCallback(
    (assetClass: string, field: keyof EntryDraft, value: string) => {
      setEntries((current) =>
        current.map((entry) =>
          entry.asset_class === assetClass ? { ...entry, [field]: value } : entry,
        ),
      );
    },
    [],
  );

  /**
   * Save a new version, then re-run the book and diff it.
   *
   * The "before" snapshot is taken BEFORE the batch fires, so the comparison is
   * against what the advisor was actually looking at a moment ago.
   */
  async function handleSaveAndRerun() {
    if (!active.data) return;
    setError(null);

    try {
      setPhase("saving");

      const beforeQueue = await api.triageQueue();
      setBefore({ takenAt: new Date().toISOString(), items: allItems(beforeQueue) });

      await api.saveAssumptionSet({
        name: active.data.name,
        description: active.data.description,
        concentration_k: concentrationK,
        // Round-tripped unchanged. Omitting them would silently drop the
        // correlation matrix from the new version.
        correlations: active.data.correlations_json,
        entries,
      });

      setPhase("rerunning");
      const batch = await api.runBatchAnalysis("firm");

      const afterQueue = await api.triageQueue();
      setAfter({ takenAt: new Date().toISOString(), items: allItems(afterQueue) });

      if (batch.failed_count > 0) {
        setError(
          `Re-run completed with ${batch.failed_count} failure${batch.failed_count === 1 ? "" : "s"}. The comparison below covers the clients that succeeded.`,
        );
      }

      setPhase("done");
      active.reload();
      history.reload();
      audit.reload();
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : "Unexpected error.");
      setPhase("idle");
    }
  }

  if (active.loading) return <LoadingState label="Loading assumptions…" />;

  // A fresh database has no assumption set yet. That is an empty state with a
  // next step, not a failure - showing red here makes a clean install look
  // broken, which is precisely the wrong first impression during a demo.
  if (active.status === 404) {
    return (
      <EmptyState
        title="No assumptions have been set"
        description="Goal probability cannot be computed until an assumption set exists. Seed the demo data (python -m seeds.seed_all) to create version 1."
        action={
          <Button variant="secondary" onClick={active.reload}>
            Check again
          </Button>
        }
      />
    );
  }

  if (active.error) return <ErrorState message={active.error} onRetry={active.reload} />;
  if (!active.data) return null;

  const busy = phase === "saving" || phase === "rerunning";

  return (
    <div className="space-y-5">
      <header>
        <h1 className="text-xl font-semibold text-slate-900">
          Capital-market assumptions
        </h1>
        <p className="mt-1 text-sm text-slate-500">
          Every goal probability in the system resolves to the active set. Saving
          creates a new version — nothing is overwritten.
        </p>
      </header>

      <div className="grid gap-5 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader
            title={`${active.data.name} · v${active.data.version}`}
            subtitle={`In force since ${formatDate(active.data.effective_from)}`}
            action={<Badge tone="positive">Active</Badge>}
          />

          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs uppercase tracking-wide text-slate-500">
                <th className="px-5 py-2 font-medium">Asset class</th>
                <th className="px-5 py-2 text-right font-medium">Expected return %</th>
                <th className="px-5 py-2 text-right font-medium">Volatility %</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {entries.map((entry) => {
                const original = active.data!.entries.find(
                  (item) => item.asset_class === entry.asset_class,
                );
                const changed =
                  original !== undefined &&
                  (String(original.expected_return_pct) !== entry.expected_return_pct ||
                    String(original.volatility_pct) !== entry.volatility_pct);

                return (
                  <tr key={entry.asset_class} className={cn(changed && "bg-amber-50")}>
                    <td className="px-5 py-2.5 capitalize text-slate-900">
                      {entry.asset_class}
                      {changed ? (
                        <span className="ml-2 text-xs text-amber-700">edited</span>
                      ) : null}
                    </td>
                    <td className="px-5 py-2 text-right">
                      <NumberInput
                        value={entry.expected_return_pct}
                        disabled={busy}
                        onChange={(value) =>
                          updateEntry(entry.asset_class, "expected_return_pct", value)
                        }
                      />
                    </td>
                    <td className="px-5 py-2 text-right">
                      <NumberInput
                        value={entry.volatility_pct}
                        disabled={busy}
                        onChange={(value) =>
                          updateEntry(entry.asset_class, "volatility_pct", value)
                        }
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <div className="flex flex-wrap items-end justify-between gap-4 border-t border-slate-200 px-5 py-4">
            <div>
              <label
                htmlFor="k"
                className="block text-xs font-medium uppercase tracking-wide text-slate-500"
              >
                Concentration premium (k)
              </label>
              <NumberInput
                id="k"
                value={concentrationK}
                disabled={busy}
                onChange={setConcentrationK}
                className="mt-1"
              />
              <p className="mt-1 max-w-xs text-xs text-slate-500">
                How much a concentration breach adds to portfolio volatility. A
                compliant portfolio is unaffected at any value.
              </p>
            </div>

            <Button onClick={handleSaveAndRerun} loading={busy}>
              {phase === "saving"
                ? "Saving version…"
                : phase === "rerunning"
                  ? "Re-running the book…"
                  : "Save new version & re-run book"}
            </Button>
          </div>

          {error ? (
            <p role="alert" className="border-t border-slate-200 px-5 py-3 text-sm text-red-700">
              {error}
            </p>
          ) : null}
        </Card>

        <VersionHistory
          history={history.data?.items ?? []}
          loading={history.loading}
          audit={audit.data?.items ?? []}
          currentUserId={user?.id ?? null}
        />
      </div>

      {before && after ? (
        <Card>
          <CardHeader
            title="Impact on the book"
            subtitle={`Compared against the queue as it stood at ${new Date(before.takenAt).toLocaleTimeString()}`}
          />
          <div className="p-5">
            <BookImpact before={before} after={after} />
          </div>
        </Card>
      ) : null}
    </div>
  );
}

function allItems(queue: { ranked: BookSnapshot["items"]; unranked: BookSnapshot["items"] }) {
  return [...queue.ranked, ...queue.unranked];
}

function NumberInput({
  value,
  onChange,
  disabled,
  id,
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
  id?: string;
  className?: string;
}) {
  return (
    <input
      id={id}
      type="number"
      step="0.1"
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      className={cn(
        "numeric w-24 rounded-md border border-slate-300 px-2 py-1 text-right text-sm outline-none focus:border-slate-900 disabled:bg-slate-50",
        className,
      )}
    />
  );
}

/**
 * Version history with attribution.
 *
 * The audit trail carries before_json / after_json, so the change is shown as
 * actual values ("equity 11.0 → 8.0") rather than just a timestamp. The actor
 * is a user id, not a name - the API does not join the user table - so it reads
 * "by you" when it matches the signed-in admin and "by another admin"
 * otherwise. Inventing a display name would be worse than saying less.
 */
function VersionHistory({
  history,
  loading,
  audit,
  currentUserId,
}: {
  history: AssumptionSet[];
  loading: boolean;
  audit: AuditLogEntry[];
  currentUserId: string | null;
}) {
  const auditBySet = new Map(audit.map((entry) => [entry.entity_id, entry]));

  return (
    <Card>
      <CardHeader title="Version history" subtitle="Nothing is ever overwritten" />
      {loading ? (
        <LoadingState label="Loading history…" />
      ) : (
        <ul className="divide-y divide-slate-100">
          {history.map((set) => {
            const entry = auditBySet.get(set.id);
            const changes = describeChange(entry);
            return (
              <li key={set.id} className="px-5 py-3">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-sm font-medium text-slate-900">v{set.version}</p>
                  {set.is_active ? <Badge tone="positive">Active</Badge> : null}
                </div>
                <p className="mt-0.5 text-xs text-slate-500">
                  {formatDate(set.effective_from)}
                  {entry
                    ? ` · by ${entry.actor_user_id === currentUserId ? "you" : "another admin"}`
                    : ""}
                </p>
                {changes.length > 0 ? (
                  <ul className="mt-1.5 space-y-0.5">
                    {changes.map((change) => (
                      <li key={change} className="numeric text-xs text-slate-600">
                        {change}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

/** Turn an audit entry's before/after payload into readable value changes. */
function describeChange(entry: AuditLogEntry | undefined): string[] {
  if (!entry?.before_json || !entry.after_json) return [];

  const before = (entry.before_json as { entries?: Record<string, { expected_return_pct?: string }> })
    .entries;
  const after = (entry.after_json as { entries?: Record<string, { expected_return_pct?: string }> })
    .entries;
  if (!before || !after) return [];

  const changes: string[] = [];
  for (const [assetClass, afterValues] of Object.entries(after)) {
    const beforeValue = before[assetClass]?.expected_return_pct;
    const afterValue = afterValues?.expected_return_pct;
    if (beforeValue !== undefined && afterValue !== undefined && beforeValue !== afterValue) {
      changes.push(`${assetClass} return ${beforeValue}% → ${afterValue}%`);
    }
  }
  return changes;
}
