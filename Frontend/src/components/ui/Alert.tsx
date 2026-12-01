import type { HTMLAttributes } from "react";
import { cn } from "../../lib/utils";

/**
 * Minimal Shadcn-style Alert (Phase 2 placeholder).
 * Theme-aware via the tokens in src/index.css. To be replaced by
 * the Shadcn Admin migration.
 */

type AlertVariant = "default" | "destructive";

export interface AlertProps extends HTMLAttributes<HTMLDivElement> {
  variant?: AlertVariant;
}

const variantClasses: Record<AlertVariant, string> = {
  default: "border-border bg-background text-foreground",
  destructive:
    "border-destructive/50 bg-destructive/10 text-destructive dark:border-destructive",
};

export function Alert({ className, variant = "default", ...props }: AlertProps) {
  return (
    <div
      role="alert"
      className={cn(
        "relative w-full rounded-lg border px-4 py-3 text-sm [&>svg]:absolute [&>svg]:left-4 [&>svg]:top-4",
        variantClasses[variant],
        className,
      )}
      {...props}
    />
  );
}

export function AlertTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3 className={cn("mb-1 font-medium leading-none", className)} {...props} />
  );
}

export function AlertDescription({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("text-sm leading-relaxed", className)} {...props} />;
}
