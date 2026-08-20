"use client";

import * as React from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { Portal, useEscapeKey, useLockBodyScroll } from "./dialog";

/**
 * Slide-over panel. The explainability drawer ("Why this fired") and the
 * what-if panel both use this.
 */
export interface SheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  side?: "right" | "left";
  /** Tailwind width class for the panel. */
  widthClassName?: string;
  children: React.ReactNode;
  labelledBy?: string;
}

export function Sheet({
  open,
  onOpenChange,
  side = "right",
  widthClassName = "w-full max-w-xl",
  children,
  labelledBy,
}: SheetProps) {
  const close = React.useCallback(() => onOpenChange(false), [onOpenChange]);
  const panelRef = React.useRef<HTMLDivElement>(null);

  useLockBodyScroll(open);
  useEscapeKey(open, close);

  React.useEffect(() => {
    if (open) panelRef.current?.focus();
  }, [open]);

  if (!open) return null;

  return (
    <Portal>
      <div className="fixed inset-0 z-50">
        <div
          aria-hidden
          onClick={close}
          className="animate-overlay-in absolute inset-0 bg-black/45 backdrop-blur-[2px]"
        />
        <div
          ref={panelRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby={labelledBy}
          tabIndex={-1}
          className={cn(
            "animate-sheet-in absolute inset-y-0 flex flex-col border-border bg-surface shadow-overlay outline-none",
            side === "right" ? "right-0 border-l" : "left-0 border-r",
            widthClassName,
          )}
        >
          {children}
        </div>
      </div>
    </Portal>
  );
}

export function SheetHeader({
  className,
  children,
  onClose,
  ...props
}: React.HTMLAttributes<HTMLDivElement> & { onClose?: () => void }) {
  return (
    <div
      className={cn(
        "flex items-start gap-3 border-b border-border px-5 py-4",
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

export function SheetTitle({
  className,
  ...props
}: React.HTMLAttributes<HTMLHeadingElement>) {
  return <h2 className={cn("text-sm font-semibold", className)} {...props} />;
}

export function SheetDescription({
  className,
  ...props
}: React.HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-xs text-muted-foreground", className)} {...props} />;
}

export function SheetBody({ className, ...props }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn("scrollbar-slim flex-1 overflow-y-auto px-5 py-4", className)}
      {...props}
    />
  );
}

export function SheetFooter({
  className,
  ...props
}: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={cn(
        "flex items-center justify-end gap-2 border-t border-border px-5 py-3",
        className,
      )}
      {...props}
    />
  );
}
