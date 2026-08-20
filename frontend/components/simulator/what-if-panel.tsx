"use client";

import * as React from "react";
import { Play, Plus, RotateCcw, Trash2 } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Alert } from "@/components/ui/alert";
import { Money } from "@/components/common/money";
import { formatCompactRupees, toNum } from "@/lib/format";
import type { Holding } from "@/types/portfolio";
import type { SimulationChange } from "@/types/simulation";

/**
 * The what-if controls (README section 12.6).
 *
 * This models a *conversation*, not an order. Nothing here reaches a broker,
 * nothing is written to the portfolio, and the wording stays in the same
 * register as the suggested actions on an insight card (README section 17).
 * The backend runs the same pure engine over a mutated context, so the numbers
 * that come back are the real engine's, not a client-side approximation.
 */

type DraftChange = SimulationChange & { uid: string };

let uidCounter = 0;
function nextUid() {
  uidCounter += 1;
  return `change-${uidCounter}`;
}

function emptyChange(): DraftChange {
  return { uid: nextUid(), action: "sell", instrument_id: null, amount: 0 };
}

/** Drops the local `uid` and normalises the amount before it leaves the panel. */
function toRequestChange(change: DraftChange): SimulationChange {
  return {
    action: change.action,
    instrument_id: change.instrument_id ?? null,
    instrument_name: change.instrument_name ?? null,
    amount: toNum(change.amount),
    target_instrument_id: change.target_instrument_id ?? null,
  };
}

const ACTION_OPTIONS = [
  { value: "sell", label: "Trim" },
  { value: "buy", label: "Add" },
  { value: "switch", label: "Switch" },
];

export function WhatIfPanel({
  holdings,
  onRun,
  isRunning,
  className,
}: {
  holdings: Holding[];
  onRun: (changes: SimulationChange[]) => void;
  isRunning?: boolean;
  className?: string;
}) {
  const [changes, setChanges] = React.useState<DraftChange[]>(() => [emptyChange()]);

  const holdingOptions = React.useMemo(
    () =>
      holdings
        .slice()
        .sort((a, b) => toNum(b.current_value) - toNum(a.current_value))
        .map((holding) => ({
          value: holding.instrument.id,
          label: `${holding.instrument.name} · ${formatCompactRupees(holding.current_value)}`,
        })),
    [holdings],
  );

  const valueByInstrument = React.useMemo(() => {
    const map = new Map<string, number>();
    for (const holding of holdings) {
      map.set(holding.instrument.id, toNum(holding.current_value));
    }
    return map;
  }, [holdings]);

  function update(uid: string, patch: Partial<DraftChange>) {
    setChanges((current) =>
      current.map((change) => (change.uid === uid ? { ...change, ...patch } : change)),
    );
  }

  function remove(uid: string) {
    setChanges((current) =>
      current.length === 1 ? [emptyChange()] : current.filter((change) => change.uid !== uid),
    );
  }

  const usable = changes.filter(
    (change) => toNum(change.amount) > 0 && (change.action === "buy" || change.instrument_id),
  );

  const netCash = changes.reduce((sum, change) => {
    const amount = toNum(change.amount);
    if (change.action === "sell") return sum + amount;
    if (change.action === "buy") return sum - amount;
    return sum;
  }, 0);

  return (
    <Card className={cn("overflow-hidden", className)}>
      <CardHeader>
        <CardTitle>What-if</CardTitle>
        <CardDescription>
          Model a rebalancing conversation. Nothing is placed, ordered or saved to the
          client&apos;s portfolio — the engine simply re-runs over a mutated copy of this
          snapshot.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {holdingOptions.length === 0 ? (
          <Alert variant="neutral" title="No holdings to model">
            This snapshot has no valued holdings, so there is nothing to trim or switch.
          </Alert>
        ) : null}

        {changes.map((change) => {
          const held = change.instrument_id
            ? valueByInstrument.get(change.instrument_id)
            : undefined;
          const overSell =
            change.action === "sell" && held !== undefined && toNum(change.amount) > held;
          return (
            <div
              key={change.uid}
              className="grid gap-2 rounded-card border border-border bg-surface-2 p-3 sm:grid-cols-[7rem_1fr_9rem_auto]"
            >
              <Field label="Action" htmlFor={`${change.uid}-action`}>
                <Select
                  id={`${change.uid}-action`}
                  selectSize="sm"
                  value={change.action}
                  options={ACTION_OPTIONS}
                  onChange={(event) =>
                    update(change.uid, {
                      action: event.target.value as SimulationChange["action"],
                    })
                  }
                />
              </Field>

              <Field
                label={change.action === "buy" ? "Deploy into" : "Holding"}
                htmlFor={`${change.uid}-instrument`}
              >
                <Select
                  id={`${change.uid}-instrument`}
                  selectSize="sm"
                  value={change.instrument_id ?? ""}
                  placeholder={
                    change.action === "buy"
                      ? "Existing holding (optional)"
                      : "Choose a holding"
                  }
                  options={holdingOptions}
                  onChange={(event) =>
                    update(change.uid, { instrument_id: event.target.value || null })
                  }
                />
              </Field>

              <Field
                label="Amount"
                htmlFor={`${change.uid}-amount`}
                error={overSell ? "More than the holding is worth" : undefined}
              >
                <Input
                  id={`${change.uid}-amount`}
                  type="number"
                  min={0}
                  step={10000}
                  inputMode="numeric"
                  className="h-8 text-xs"
                  value={change.amount || ""}
                  onChange={(event) =>
                    update(change.uid, { amount: Number(event.target.value) || 0 })
                  }
                />
              </Field>

              <div className="flex items-end">
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label="Remove this change"
                  onClick={() => remove(change.uid)}
                >
                  <Trash2 aria-hidden />
                </Button>
              </div>

              {change.action === "switch" ? (
                <Field
                  label="Switch into"
                  htmlFor={`${change.uid}-target`}
                  className="sm:col-span-4"
                >
                  <Select
                    id={`${change.uid}-target`}
                    selectSize="sm"
                    value={change.target_instrument_id ?? ""}
                    placeholder="Choose a destination holding"
                    options={holdingOptions}
                    onChange={(event) =>
                      update(change.uid, {
                        target_instrument_id: event.target.value || null,
                      })
                    }
                  />
                </Field>
              ) : null}
            </div>
          );
        })}

        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => setChanges((current) => [...current, emptyChange()])}
          >
            <Plus aria-hidden />
            Add change
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setChanges([emptyChange()])}
            disabled={isRunning}
          >
            <RotateCcw aria-hidden />
            Clear
          </Button>
          {netCash !== 0 ? (
            <span className="text-2xs text-muted-foreground">
              {netCash > 0 ? "Frees up " : "Deploys "}
              <Money value={Math.abs(netCash)} className="text-foreground" />
            </span>
          ) : null}
          <Button
            size="sm"
            className="ml-auto"
            loading={isRunning}
            disabled={usable.length === 0}
            onClick={() =>
              onRun(usable.map(toRequestChange))
            }
          >
            <Play aria-hidden />
            Run what-if
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
