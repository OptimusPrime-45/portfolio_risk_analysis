"use client";

import * as React from "react";
import { BellOff, Check, MessageSquare, RotateCcw, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Textarea } from "@/components/ui/input";
import { Field } from "@/components/ui/label";
import {
  Dialog,
  DialogBody,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { useInsightAction } from "@/hooks/use-insights";
import { useSession } from "@/hooks/use-session";
import { ACTION_TYPE, INSIGHT_STATUS } from "@/types/enums";
import type { ActionType } from "@/types/enums";
import type { Insight } from "@/types/insight";

/**
 * The README section 6.1 STEP 10 action loop: acknowledge / snooze(until) /
 * dismiss(reason) / mark_discussed / reopen.
 *
 * Nothing here executes a trade or moves money — these buttons record what the
 * advisor decided about a *conversation*, which is the only thing the product
 * claims to do (README section 17).
 */

function defaultSnoozeDate(days = 30): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
}

export function InsightActions({
  insight,
  size = "sm",
  className,
}: {
  insight: Insight;
  size?: "sm" | "md";
  className?: string;
}) {
  const { canActOnInsights } = useSession();
  const action = useInsightAction(insight.id);
  const [dialog, setDialog] = React.useState<null | "snooze" | "dismiss">(null);
  const [note, setNote] = React.useState("");
  const [snoozeUntil, setSnoozeUntil] = React.useState(defaultSnoozeDate);
  const titleId = React.useId();

  if (!canActOnInsights) {
    return (
      <p className={cn("text-2xs text-faint-foreground", className)}>
        Acknowledging, snoozing and dismissing are advisor actions.
      </p>
    );
  }

  const isClosed =
    insight.status === INSIGHT_STATUS.DISMISSED ||
    insight.status === INSIGHT_STATUS.SNOOZED ||
    insight.status === INSIGHT_STATUS.RESOLVED;

  function run(actionType: ActionType, extra?: { note?: string; snooze_until?: string }) {
    action.mutate(
      { action_type: actionType, note: extra?.note || null, snooze_until: extra?.snooze_until ?? null },
      { onSuccess: () => closeDialog() },
    );
  }

  function closeDialog() {
    setDialog(null);
    setNote("");
  }

  return (
    <>
      <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
        {isClosed ? (
          <Button
            size={size}
            variant="secondary"
            loading={action.isPending}
            onClick={() => run(ACTION_TYPE.REOPEN)}
          >
            <RotateCcw aria-hidden />
            Reopen
          </Button>
        ) : (
          <>
            <Button
              size={size}
              variant="secondary"
              loading={action.isPending}
              onClick={() => run(ACTION_TYPE.MARK_DISCUSSED)}
            >
              <MessageSquare aria-hidden />
              Mark discussed
            </Button>
            <Button
              size={size}
              variant="ghost"
              disabled={action.isPending}
              onClick={() => run(ACTION_TYPE.ACKNOWLEDGE)}
            >
              <Check aria-hidden />
              Acknowledge
            </Button>
            <Button
              size={size}
              variant="ghost"
              disabled={action.isPending}
              onClick={() => setDialog("snooze")}
            >
              <BellOff aria-hidden />
              Snooze
            </Button>
            <Button
              size={size}
              variant="ghost"
              disabled={action.isPending}
              onClick={() => setDialog("dismiss")}
            >
              <XCircle aria-hidden />
              Dismiss
            </Button>
          </>
        )}
      </div>

      <Dialog
        open={dialog !== null}
        onOpenChange={(open) => (open ? undefined : closeDialog())}
        labelledBy={titleId}
      >
        <DialogHeader onClose={closeDialog}>
          <DialogTitle id={titleId}>
            {dialog === "snooze" ? "Snooze this insight" : "Dismiss this insight"}
          </DialogTitle>
          <DialogDescription>
            {dialog === "snooze"
              ? "It leaves the action queue until the date you pick, then returns if it is still breaching."
              : "It leaves the queue for this client. The finding is retained on the run for audit."}
          </DialogDescription>
        </DialogHeader>
        <DialogBody className="flex flex-col gap-3">
          <p className="rounded-card border border-border bg-surface-2 px-3 py-2 text-xs">
            {insight.title}
          </p>
          {dialog === "snooze" ? (
            <Field label="Snooze until" htmlFor="snooze-until">
              <Input
                id="snooze-until"
                type="date"
                value={snoozeUntil}
                min={new Date().toISOString().slice(0, 10)}
                onChange={(event) => setSnoozeUntil(event.target.value)}
              />
            </Field>
          ) : null}
          <Field
            label={dialog === "dismiss" ? "Reason" : "Note"}
            htmlFor="action-note"
            description="Recorded on the audit trail alongside your name."
          >
            <Textarea
              id="action-note"
              rows={3}
              value={note}
              placeholder={
                dialog === "dismiss"
                  ? "Why is this not relevant for this client?"
                  : "Optional context for your future self."
              }
              onChange={(event) => setNote(event.target.value)}
            />
          </Field>
        </DialogBody>
        <DialogFooter>
          <Button variant="ghost" onClick={closeDialog}>
            Cancel
          </Button>
          <Button
            loading={action.isPending}
            onClick={() =>
              dialog === "snooze"
                ? run(ACTION_TYPE.SNOOZE, {
                    note,
                    snooze_until: new Date(`${snoozeUntil}T00:00:00`).toISOString(),
                  })
                : run(ACTION_TYPE.DISMISS, { note })
            }
          >
            {dialog === "snooze" ? "Snooze" : "Dismiss"}
          </Button>
        </DialogFooter>
      </Dialog>
    </>
  );
}
