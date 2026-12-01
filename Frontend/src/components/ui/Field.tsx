import type { ReactNode } from "react";
import { Label } from "./Label";

/**
 * Form field wrapper: label + control + error/hint text.
 * Keeps the label/error pattern identical across all Phase 2 forms.
 * (Extra beyond the five named ui components; disclosed in
 * docs/phase2-frontend-notes.md.)
 */

interface FieldProps {
  id: string;
  label: string;
  error?: string;
  hint?: string;
  children: ReactNode;
}

export function Field({ id, label, error, hint, children }: FieldProps) {
  return (
    <div className="grid gap-1.5">
      <Label htmlFor={id}>{label}</Label>
      {children}
      {error ? (
        <p className="text-xs text-destructive">{error}</p>
      ) : hint ? (
        <p className="text-xs text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  );
}
