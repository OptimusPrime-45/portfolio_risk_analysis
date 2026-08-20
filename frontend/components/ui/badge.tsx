import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1 rounded-full border font-medium whitespace-nowrap",
  {
    variants: {
      variant: {
        neutral: "bg-surface-2 text-muted-foreground border-border",
        outline: "bg-transparent text-muted-foreground border-border-strong",
        primary: "bg-primary-soft text-primary border-primary/25",
        success: "bg-success-soft text-success border-success/25",
        warning: "bg-warning-soft text-warning border-warning/25",
        danger: "bg-danger-soft text-danger border-danger/25",
        info: "bg-info-soft text-info border-info/25",
        /** Pass `className={severityMeta(s).badgeClass}` for severity pills. */
        severity: "",
      },
      size: {
        sm: "px-1.5 py-0.5 text-2xs",
        md: "px-2 py-0.5 text-xs",
      },
    },
    defaultVariants: { variant: "neutral", size: "md" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeVariants> {
  /** Small leading dot, useful for status and severity. */
  dot?: boolean;
  dotClassName?: string;
}

export function Badge({
  className,
  variant,
  size,
  dot,
  dotClassName,
  children,
  ...props
}: BadgeProps) {
  return (
    <span className={cn(badgeVariants({ variant, size }), className)} {...props}>
      {dot ? (
        <span
          aria-hidden
          className={cn("size-1.5 rounded-full bg-current", dotClassName)}
        />
      ) : null}
      {children}
    </span>
  );
}

export { badgeVariants };
