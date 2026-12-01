import { forwardRef, type InputHTMLAttributes } from "react";
import { cn } from "../../lib/utils";

/**
 * Minimal Shadcn-style Input (Phase 2 placeholder).
 * Theme-aware via the tokens in src/index.css. To be replaced by
 * the Shadcn Admin migration.
 */

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {}

export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { className, type = "text", ...props },
  ref,
) {
  return (
    <input
      ref={ref}
      type={type}
      className={cn(
        "flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm text-foreground ring-offset-background placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-not-allowed disabled:opacity-50",
        className,
      )}
      {...props}
    />
  );
});
