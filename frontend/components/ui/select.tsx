import * as React from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { inputClassName } from "./input";

export interface SelectOption<T extends string = string> {
  value: T;
  label: string;
  disabled?: boolean;
}

export interface SelectProps
  extends Omit<React.SelectHTMLAttributes<HTMLSelectElement>, "size"> {
  options?: readonly SelectOption[];
  placeholder?: string;
  invalid?: boolean;
  selectSize?: "sm" | "md";
}

/**
 * A native `<select>` in the app's skin. Native keeps keyboard, mobile and
 * form-submission behaviour correct for free — the admin config forms lean on
 * it heavily.
 */
export const Select = React.forwardRef<HTMLSelectElement, SelectProps>(
  (
    { className, options, placeholder, invalid, selectSize = "md", children, ...props },
    ref,
  ) => (
    <div className="relative">
      <select
        ref={ref}
        aria-invalid={invalid || undefined}
        className={cn(
          inputClassName,
          "appearance-none pr-8",
          selectSize === "sm" && "h-8 py-1 text-xs",
          className,
        )}
        {...props}
      >
        {placeholder ? (
          <option value="" disabled={props.required}>
            {placeholder}
          </option>
        ) : null}
        {options?.map((option) => (
          <option key={option.value} value={option.value} disabled={option.disabled}>
            {option.label}
          </option>
        ))}
        {children}
      </select>
      <ChevronDown
        aria-hidden
        className="pointer-events-none absolute top-1/2 right-2.5 size-3.5 -translate-y-1/2 text-faint-foreground"
      />
    </div>
  ),
);
Select.displayName = "Select";

/** Turn a readonly enum tuple into `<Select options>`. */
export function toOptions<T extends string>(
  values: readonly T[],
  labeller: (value: T) => string = (v) => v,
): SelectOption<T>[] {
  return values.map((value) => ({ value, label: labeller(value) }));
}
