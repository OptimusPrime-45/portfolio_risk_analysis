import * as React from "react";
import { AlertCircle, Inbox, PlugZap, ShieldX, SearchX } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { ApiError, friendlyErrorMessage } from "@/lib/api/error";

/**
 * The three states every screen must handle when the backend is slow, empty or
 * not running yet. Screens should never render raw `error.message`.
 */

export interface EmptyStateProps {
  title: string;
  description?: React.ReactNode;
  icon?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
  /** `card` draws its own border; `bare` sits inside an existing card. */
  variant?: "card" | "bare";
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  className,
  variant = "card",
}: EmptyStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-6 py-12 text-center",
        variant === "card" && "rounded-card border border-dashed border-border bg-surface",
        className,
      )}
    >
      <span className="text-faint-foreground">
        {icon ?? <Inbox aria-hidden className="size-6" />}
      </span>
      <p className="text-sm font-medium">{title}</p>
      {description ? (
        <p className="max-w-sm text-xs text-muted-foreground">{description}</p>
      ) : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export interface ErrorStateProps {
  error?: unknown;
  title?: string;
  description?: React.ReactNode;
  onRetry?: () => void;
  retryLabel?: string;
  className?: string;
  variant?: "card" | "bare";
}

function iconFor(error: unknown) {
  if (error instanceof ApiError) {
    if (error.isOffline) return <PlugZap aria-hidden className="size-6" />;
    if (error.isForbidden || error.isUnauthorized)
      return <ShieldX aria-hidden className="size-6" />;
    if (error.isNotFound) return <SearchX aria-hidden className="size-6" />;
  }
  return <AlertCircle aria-hidden className="size-6" />;
}

function titleFor(error: unknown) {
  if (error instanceof ApiError) {
    if (error.isOffline) return "Analysis service unreachable";
    if (error.isUnauthorized) return "Session expired";
    if (error.isForbidden) return "Not permitted";
    if (error.isNotFound) return "Not found";
  }
  return "Something went wrong";
}

export function ErrorState({
  error,
  title,
  description,
  onRetry,
  retryLabel = "Try again",
  className,
  variant = "card",
}: ErrorStateProps) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-2 px-6 py-12 text-center",
        variant === "card" && "rounded-card border border-border bg-surface",
        className,
      )}
    >
      <span className="text-danger">{iconFor(error)}</span>
      <p className="text-sm font-medium">{title ?? titleFor(error)}</p>
      <p className="max-w-sm text-xs text-muted-foreground">
        {description ?? friendlyErrorMessage(error)}
      </p>
      {onRetry ? (
        <Button size="sm" variant="secondary" className="mt-2" onClick={onRetry}>
          {retryLabel}
        </Button>
      ) : null}
    </div>
  );
}

/** Inline banner version for when a section fails but the page still works. */
export function InlineError({
  error,
  className,
}: {
  error: unknown;
  className?: string;
}) {
  return (
    <p
      role="alert"
      className={cn("text-xs text-danger", className)}
    >
      {friendlyErrorMessage(error)}
    </p>
  );
}
