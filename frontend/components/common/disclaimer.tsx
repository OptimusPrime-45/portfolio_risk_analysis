import * as React from "react";
import { ShieldAlert } from "lucide-react";
import { cn } from "@/lib/utils";
import { DISCLAIMER } from "@/types/enums";

/**
 * The standing product-framing guardrail (README section 17). Every insight
 * surface — card, list, drawer, PDF preview — must carry it. The text is the
 * verbatim mirror of `DISCLAIMER` in `backend/app/core/constants.py`.
 */
export interface DisclaimerProps extends React.HTMLAttributes<HTMLElement> {
  /** `inline` for a card footer, `block` for a page-level banner. */
  variant?: "inline" | "block" | "muted";
  text?: string;
  icon?: boolean;
}

export function Disclaimer({
  variant = "inline",
  text = DISCLAIMER,
  icon = true,
  className,
  ...props
}: DisclaimerProps) {
  if (variant === "block") {
    return (
      <aside
        className={cn(
          "flex items-start gap-2 rounded-card border border-border bg-surface-2 px-3 py-2 text-xs text-muted-foreground",
          className,
        )}
        {...props}
      >
        {icon ? <ShieldAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" /> : null}
        <span>{text}</span>
      </aside>
    );
  }

  return (
    <p
      className={cn(
        "flex items-start gap-1.5 text-2xs leading-snug",
        variant === "muted" ? "text-faint-foreground" : "text-muted-foreground",
        className,
      )}
      {...props}
    >
      {icon ? <ShieldAlert aria-hidden className="mt-px size-3 shrink-0" /> : null}
      <span>{text}</span>
    </p>
  );
}

export { DISCLAIMER };
