"use client";

import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * CSS-positioned tooltip — no popper, no portal. Good enough for the short
 * labels this app needs (threshold source, fingerprint, deduction reasons) and
 * it works on focus as well as hover.
 */
export interface TooltipProps {
  content: React.ReactNode;
  side?: "top" | "bottom" | "left" | "right";
  className?: string;
  contentClassName?: string;
  children: React.ReactNode;
  /** Wrap in a span with this width when the trigger is inline. */
  asChild?: boolean;
}

const SIDE_CLASS: Record<NonNullable<TooltipProps["side"]>, string> = {
  top: "bottom-full left-1/2 -translate-x-1/2 mb-1.5",
  bottom: "top-full left-1/2 -translate-x-1/2 mt-1.5",
  left: "right-full top-1/2 -translate-y-1/2 mr-1.5",
  right: "left-full top-1/2 -translate-y-1/2 ml-1.5",
};

export function Tooltip({
  content,
  side = "top",
  className,
  contentClassName,
  children,
}: TooltipProps) {
  const id = React.useId();
  return (
    <span className={cn("group/tooltip relative inline-flex", className)}>
      <span aria-describedby={id} className="inline-flex" tabIndex={0}>
        {children}
      </span>
      <span
        role="tooltip"
        id={id}
        className={cn(
          "pointer-events-none absolute z-50 hidden w-max max-w-xs rounded-md border border-border bg-surface px-2 py-1 text-2xs leading-snug text-foreground shadow-overlay group-focus-within/tooltip:block group-hover/tooltip:block",
          SIDE_CLASS[side],
          contentClassName,
        )}
      >
        {content}
      </span>
    </span>
  );
}

/** A dotted-underline hint word that reveals an explanation on hover/focus. */
export function InfoHint({
  label,
  children,
}: {
  label: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <Tooltip content={children}>
      <span className="cursor-help border-b border-dotted border-border-strong text-muted-foreground">
        {label}
      </span>
    </Tooltip>
  );
}
