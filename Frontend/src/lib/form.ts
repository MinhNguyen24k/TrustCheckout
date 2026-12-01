import type { FieldErrors, FieldValues, Resolver } from "react-hook-form";
import type { z } from "zod";

/**
 * Minimal zod -> react-hook-form resolver.
 *
 * The official `@hookform/resolvers` package is intentionally NOT
 * added in Phase 2 (no new dependencies; `npm install` was not run
 * here). This covers flat form objects, which is all Phase 2 forms
 * are. Swap it for the official `zodResolver` when that package is
 * installed — the call sites (`zodResolver<Values>(schema)`) already
 * match its signature.
 */
export function zodResolver<TFieldValues extends FieldValues>(
  schema: z.ZodType<TFieldValues, z.ZodTypeDef, unknown>,
): Resolver<TFieldValues> {
  const resolver: Resolver<TFieldValues> = async (values) => {
    const result = await schema.safeParseAsync(values);
    if (result.success) {
      return { values: result.data, errors: {} };
    }
    const errors: Record<string, { type: string; message?: string }> = {};
    for (const issue of result.error.issues) {
      const key = issue.path.length > 0 ? String(issue.path[0]) : "root";
      if (!(key in errors)) {
        errors[key] = { type: issue.code, message: issue.message };
      }
    }
    return {
      values: {},
      errors: errors as unknown as FieldErrors<TFieldValues>,
    };
  };
  return resolver;
}
