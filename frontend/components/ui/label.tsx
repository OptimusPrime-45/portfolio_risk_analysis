import * as React from "react";
import { cn } from "@/lib/utils";

export interface LabelProps extends React.LabelHTMLAttributes<HTMLLabelElement> {
  required?: boolean;
  hint?: React.ReactNode;
}

export const Label = React.forwardRef<HTMLLabelElement, LabelProps>(
  ({ className, required, hint, children, ...props }, ref) => (
    <label
      ref={ref}
      className={cn(
        "flex items-center gap-1.5 text-xs font-medium text-muted-foreground",
        className,
      )}
      {...props}
    >
      {children}
      {required ? (
        <span aria-hidden className="text-danger">
          *
        </span>
      ) : null}
      {hint ? <span className="font-normal text-faint-foreground">{hint}</span> : null}
    </label>
  ),
);
Label.displayName = "Label";

/** Label + control + optional error, the shape every admin form repeats. */
export function Field({
  label,
  htmlFor,
  required,
  hint,
  error,
  description,
  className,
  children,
}: {
  label: React.ReactNode;
  htmlFor?: string;
  required?: boolean;
  hint?: React.ReactNode;
  error?: React.ReactNode;
  description?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <Label htmlFor={htmlFor} required={required} hint={hint}>
        {label}
      </Label>
      {children}
      {description && !error ? (
        <p className="text-2xs text-faint-foreground">{description}</p>
      ) : null}
      {error ? (
        <p role="alert" className="text-2xs text-danger">
          {error}
        </p>
      ) : null}
    </div>
  );
}
