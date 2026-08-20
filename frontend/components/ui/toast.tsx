"use client";

import * as React from "react";
import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Minimal toast system: a module-level store read with `useSyncExternalStore`,
 * so `toast.success(...)` can be called from anywhere (mutation callbacks,
 * event handlers) without threading a context down.
 *
 * Mount `<Toaster />` once — it lives in `components/providers.tsx`.
 */

export type ToastTone = "info" | "success" | "warning" | "danger";

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  tone: ToastTone;
  durationMs: number;
}

type Listener = () => void;

let toasts: ToastItem[] = [];
const listeners = new Set<Listener>();

function emit() {
  for (const listener of listeners) listener();
}

function subscribe(listener: Listener) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot() {
  return toasts;
}

const EMPTY: ToastItem[] = [];
function getServerSnapshot() {
  return EMPTY;
}

export function dismissToast(id: string) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

let counter = 0;

function push(
  tone: ToastTone,
  title: string,
  options: { description?: string; durationMs?: number } = {},
) {
  counter += 1;
  const item: ToastItem = {
    id: `toast-${counter}`,
    title,
    description: options.description,
    tone,
    durationMs: options.durationMs ?? 4500,
  };
  toasts = [...toasts, item].slice(-4);
  emit();
  return item.id;
}

export const toast = {
  info: (title: string, options?: { description?: string; durationMs?: number }) =>
    push("info", title, options),
  success: (title: string, options?: { description?: string; durationMs?: number }) =>
    push("success", title, options),
  warning: (title: string, options?: { description?: string; durationMs?: number }) =>
    push("warning", title, options),
  error: (title: string, options?: { description?: string; durationMs?: number }) =>
    push("danger", title, options),
  dismiss: dismissToast,
};

/** Read the live toast list (used by `<Toaster />`, exported for tests). */
export function useToast() {
  const items = React.useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  return { toasts: items, toast, dismiss: dismissToast };
}

const TONE_STYLES: Record<ToastTone, { wrapper: string; icon: React.ElementType; tone: string }> =
  {
    info: { wrapper: "border-info/30", icon: Info, tone: "text-info" },
    success: { wrapper: "border-success/30", icon: CheckCircle2, tone: "text-success" },
    warning: { wrapper: "border-warning/30", icon: AlertTriangle, tone: "text-warning" },
    danger: { wrapper: "border-danger/30", icon: XCircle, tone: "text-danger" },
  };

function ToastRow({ item }: { item: ToastItem }) {
  const { wrapper, icon: Icon, tone } = TONE_STYLES[item.tone];

  React.useEffect(() => {
    if (item.durationMs <= 0) return;
    const timer = window.setTimeout(() => dismissToast(item.id), item.durationMs);
    return () => window.clearTimeout(timer);
  }, [item.id, item.durationMs]);

  return (
    <div
      role="status"
      className={cn(
        "animate-fade-in pointer-events-auto flex w-80 gap-2.5 rounded-card border bg-surface px-3.5 py-3 shadow-overlay",
        wrapper,
      )}
    >
      <Icon className={cn("mt-0.5 size-4 shrink-0", tone)} />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium">{item.title}</p>
        {item.description ? (
          <p className="mt-0.5 text-xs text-muted-foreground">{item.description}</p>
        ) : null}
      </div>
      <button
        type="button"
        aria-label="Dismiss"
        onClick={() => dismissToast(item.id)}
        className="-mt-0.5 -mr-1 h-fit rounded-md p-1 text-faint-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
      >
        <X className="size-3.5" />
      </button>
    </div>
  );
}

export function Toaster() {
  const { toasts: items } = useToast();
  if (!items.length) return null;
  return (
    <div className="pointer-events-none fixed right-4 bottom-4 z-[60] flex flex-col gap-2">
      {items.map((item) => (
        <ToastRow key={item.id} item={item} />
      ))}
    </div>
  );
}
