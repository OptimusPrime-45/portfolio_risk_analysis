"use client";

import * as React from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

/**
 * Controlled modal dialog. No Radix — just a portal, an overlay, Escape to
 * close, scroll lock and initial focus. Enough for confirm/detail dialogs.
 */

export interface DialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: React.ReactNode;
  /** Clicking the overlay closes by default. */
  dismissible?: boolean;
  labelledBy?: string;
}

export function useLockBodyScroll(active: boolean) {
  React.useEffect(() => {
    if (!active) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [active]);
}

export function useEscapeKey(active: boolean, onEscape: () => void) {
  React.useEffect(() => {
    if (!active) return;
    function handler(event: KeyboardEvent) {
      if (event.key === "Escape") onEscape();
    }
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [active, onEscape]);
}

const noopSubscribe = () => () => {};

/**
 * True only after hydration. `useSyncExternalStore` gives us a server snapshot
 * of `false` and a client snapshot of `true` without a setState-in-effect.
 */
function useIsMounted() {
  return React.useSyncExternalStore(
    noopSubscribe,
    () => true,
    () => false,
  );
}

/** Portal that only renders after mount, so SSR and hydration stay in step. */
export function Portal({ children }: { children: React.ReactNode }) {
  const mounted = useIsMounted();
  if (!mounted) return null;
  return createPortal(children, document.body);
}

export function Dialog({
  open,
  onOpenChange,
  children,
  dismissible = true,
  labelledBy,
}: DialogProps) {
  const panelRef = React.useRef<HTMLDivElement>(null);
  const close = React.useCallback(() => onOpenChange(false), [onOpenChange]);

  useLockBodyScroll(open);
  useEscapeKey(open && dismissible, close);

  React.useEffect(() => {
    if (open) panelRef.current?.focus();
  }, [open]);

  if (!open) return null;

  return (
    <Portal>
      <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
        <div
          aria-hidden
          onClick={dismissible ? close : undefined}
          className="animate-overlay-in absolute inset-0 bg-black/45 backdrop-blur-[2px]"
        />
        <div
          ref={panelRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby={labelledBy}
          tabIndex={-1}
          className="animate-fade-in relative z-10 max-h-[85vh] w-full max-w-lg overflow-y-auto rounded-card border border-border bg-surface shadow-overlay outline-none"
        >
          {children}
        </div>
      </div>
    </Portal>
  );
}

export function DialogHeader({
  className,
  children,
  onClose,
  ...props
}: React.HTMLAttributes<HTMLDivElement> & { onClose?: () => void }) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 border-b border-border px-4 py-3.5",
        className,
      )}
      {...props}
    >
      <div className="flex min-w-0 flex-col gap-0.5">{children}</div>
      {onClose ? (
        <button
          type="button"
          onClick={onClose}
          aria-label="Close"
          className="ml-auto rounded-md p-1 text-muted-foreground transition-colors hover:bg-surface-2 hover:text-foreground"
        >
          <X className="size-4" />
        </button>
      ) : null}
    </div>
  );
}

export function DialogTitle({
  className,
  ...props
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h2 className={cn("text-sm font-semibold", className)} {...props} />;
}

export function DialogDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-xs text-muted-foreground", className)} {...props} />;
}

export function DialogBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("px-4 py-4 text-sm", className)} {...props} />;
}

export function DialogFooter({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "flex items-center justify-end gap-2 border-t border-border px-4 py-3",
        className,
      )}
      {...props}
    />
  );
}
