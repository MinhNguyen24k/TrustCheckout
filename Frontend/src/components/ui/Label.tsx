import type { LabelHTMLAttributes } from "react";
import { cn } from "../../lib/utils";

/**
 * Minimal Shadcn-style Label (Phase 2 placeholder).
 * To be replaced by the Shadcn Admin migration.
 */

export function Label({ className, ...props }: LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cn(
        "text-sm font-medium leading-none text-foreground peer-disabled:cursor-not-allowed peer-disabled:opacity-70",
        className,
      )}
      {...props}
    />
  );
}
