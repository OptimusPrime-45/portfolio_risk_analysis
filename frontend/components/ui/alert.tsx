import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";
import { cn } from "@/lib/utils";

const alertVariants = cva("flex gap-2.5 rounded-card border px-3.5 py-3 text-sm", {
  variants: {
    variant: {
      info: "border-info/25 bg-info-soft text-foreground",
      success: "border-success/25 bg-success-soft text-foreground",
      warning: "border-warning/25 bg-warning-soft text-foreground",
      danger: "border-danger/25 bg-danger-soft text-foreground",
      neutral: "border-border bg-surface-2 text-foreground",
    },
  },
  defaultVariants: { variant: "info" },
});

const ICONS = {
  info: Info,
  success: CheckCircle2,
  warning: AlertTriangle,
  danger: XCircle,
  neutral: Info,
} as const;

const ICON_TONE = {
  info: "text-info",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  neutral: "text-muted-foreground",
} as const;

export interface AlertProps
  extends Omit<React.HTMLAttributes<HTMLDivElement>, "title">,
    VariantProps<typeof alertVariants> {
  title?: React.ReactNode;
  icon?: React.ReactNode;
  /** Right-aligned action slot (a retry button, a link). */
  action?: React.ReactNode;
}

export function Alert({
  className,
  variant = "info",
  title,
  icon,
  action,
  children,
  ...props
}: AlertProps) {
  const tone = variant ?? "info";
  const Icon = ICONS[tone];
  return (
    <div role="status" className={cn(alertVariants({ variant }), className)} {...props}>
      <span className={cn("mt-0.5 shrink-0", ICON_TONE[tone])}>
        {icon ?? <Icon className="size-4" />}
      </span>
      <div className="min-w-0 flex-1">
        {title ? <p className="text-sm font-medium">{title}</p> : null}
        {children ? (
          <div className={cn("text-xs text-muted-foreground", title && "mt-0.5")}>
            {children}
          </div>
        ) : null}
      </div>
      {action ? <div className="ml-auto shrink-0 self-center">{action}</div> : null}
    </div>
  );
}

export { alertVariants };
