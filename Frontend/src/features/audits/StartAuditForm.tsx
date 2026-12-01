import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useTranslation } from "react-i18next";
import { apiErrorMessage, startAudit } from "../../lib/api";
import { zodResolver } from "../../lib/form";
import type { StartAuditRequest, Website } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";
import { Label } from "../../components/ui/Label";

const PAGE_TYPE_OPTIONS: Array<{
  key: "html" | "css" | "js" | "images" | "pdf";
  checked: boolean;
  enabled: boolean;
}> = [
  { key: "html", checked: true, enabled: true },
  { key: "css", checked: false, enabled: false },
  { key: "js", checked: false, enabled: false },
  { key: "images", checked: false, enabled: false },
  { key: "pdf", checked: false, enabled: false },
];

function domainOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return "";
  }
}

const MAX_PAGES_LIMIT = 100;
const MAX_DEPTH_LIMIT = 3;

/**
 * Start a new audit for a website (Phase 5).
 *
 * Two steps, both on this card — the same inline pattern as the
 * Phase 2 website create form (no modal component exists in the
 * UI kit):
 *
 * 1. Form: start URL (default = website URL), max pages (default
 *    20, max 100), crawl depth (default 2, max 3), page types.
 *    Phase 5 collects HTML pages only — the other page types are
 *    shown disabled with an explanatory note, never silently
 *    available.
 * 2. Scope confirmation (the human-in-the-loop step): a summary
 *    of the target domain, start URL, max pages and depth that the
 *    user must explicitly confirm before anything is submitted.
 *
 * On success the queued audit opens on its detail page.
 */
export function StartAuditForm({ website }: { website: Website }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [step, setStep] = useState<"form" | "confirm">("form");
  const [pendingValues, setPendingValues] =
    useState<StartAuditRequest | null>(null);

  const domain = website.domain ?? domainOf(website.url);

  const schema = z.object({
    start_url: z
      .string()
      .trim()
      .min(1, t("validation.urlInvalid"))
      .refine(
        (value) => {
          try {
            const parsed = new URL(value);
            return parsed.protocol === "http:" || parsed.protocol === "https:";
          } catch {
            return false;
          }
        },
        { message: t("validation.urlHttp") },
      )
      .refine(
        (value) => {
          if (!domain) return true;
          try {
            return new URL(value).hostname === domain;
          } catch {
            return false;
          }
        },
        { message: t("audit.startUrlDomainMismatch", { domain }) },
      ),
    max_pages: z.coerce
      .number()
      .int()
      .min(1, t("audit.maxPagesRange"))
      .max(MAX_PAGES_LIMIT, t("audit.maxPagesRange")),
    max_depth: z.coerce
      .number()
      .int()
      .min(0, t("audit.maxDepthRange"))
      .max(MAX_DEPTH_LIMIT, t("audit.maxDepthRange")),
  });

  type StartAuditValues = z.infer<typeof schema>;

  const form = useForm<StartAuditValues>({
    resolver: zodResolver<StartAuditValues>(schema),
    defaultValues: {
      start_url: website.url,
      max_pages: 20,
      max_depth: 2,
    },
  });

  const startMutation = useMutation({
    mutationFn: (values: StartAuditRequest) =>
      startAudit(website.id, values),
    onSuccess: async (response) => {
      const auditId = response.audit_id ?? response.job_id;
      await queryClient.invalidateQueries({
        queryKey: ["audits", website.id],
      });
      void navigate({
        to: "/audits/$auditId",
        params: { auditId },
      });
    },
  });

  const handleSubmitForm = (values: StartAuditValues) => {
    setPendingValues({
      start_url: values.start_url,
      max_pages: values.max_pages,
      max_depth: values.max_depth,
    });
    setStep("confirm");
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("audit.startTitle")}</CardTitle>
        <CardDescription>{t("audit.startDescription")}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {step === "form" ? (
          <form
            onSubmit={form.handleSubmit(handleSubmitForm)}
            className="grid gap-4"
            noValidate
          >
            <Field
              id="audit-start-url"
              label={t("audit.startUrl")}
              error={form.formState.errors.start_url?.message}
              hint={t("audit.startUrlHint")}
            >
              <Input
                id="audit-start-url"
                type="url"
                placeholder={website.url}
                {...form.register("start_url")}
              />
            </Field>

            <div className="grid gap-4 sm:grid-cols-2">
              <Field
                id="audit-max-pages"
                label={t("audit.maxPages")}
                error={form.formState.errors.max_pages?.message}
                hint={t("audit.maxPagesHint")}
              >
                <Input
                  id="audit-max-pages"
                  type="number"
                  min={1}
                  max={MAX_PAGES_LIMIT}
                  step={1}
                  {...form.register("max_pages")}
                />
              </Field>
              <Field
                id="audit-max-depth"
                label={t("audit.maxDepth")}
                error={form.formState.errors.max_depth?.message}
                hint={t("audit.maxDepthHint")}
              >
                <Input
                  id="audit-max-depth"
                  type="number"
                  min={0}
                  max={MAX_DEPTH_LIMIT}
                  step={1}
                  {...form.register("max_depth")}
                />
              </Field>
            </div>

            <div className="grid gap-2">
              <Label>{t("audit.pageTypes")}</Label>
              <div className="grid gap-2 rounded-md border border-border p-3">
                {PAGE_TYPE_OPTIONS.map((option) => (
                  <label
                    key={option.key}
                    className="flex items-center gap-2 text-sm"
                  >
                    <input
                      type="checkbox"
                      checked={option.checked}
                      disabled
                      aria-label={t(`audit.pageTypeOptions.${option.key}`)}
                      className="h-4 w-4 accent-primary disabled:opacity-60"
                    />
                    <span
                      className={
                        option.enabled
                          ? "text-foreground"
                          : "text-muted-foreground"
                      }
                    >
                      {t(`audit.pageTypeOptions.${option.key}`)}
                    </span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                {t("audit.pageTypesNote")}
              </p>
            </div>

            <div>
              <Button type="submit">{t("audit.reviewButton")}</Button>
            </div>
          </form>
        ) : (
          <>
            <p className="text-sm text-muted-foreground">
              {t("audit.scopeDescription")}
            </p>
            <dl className="grid gap-2 rounded-md border border-border p-4 text-sm">
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">
                  {t("audit.scopeDomain")}
                </dt>
                <dd className="break-all font-medium">{domain || "—"}</dd>
              </div>
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">
                  {t("audit.scopeStartUrl")}
                </dt>
                <dd className="break-all font-medium">
                  {pendingValues?.start_url ?? "—"}
                </dd>
              </div>
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">
                  {t("audit.scopeMaxPages")}
                </dt>
                <dd className="font-medium">{pendingValues?.max_pages}</dd>
              </div>
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">
                  {t("audit.scopeDepth")}
                </dt>
                <dd className="font-medium">{pendingValues?.max_depth}</dd>
              </div>
              <div className="flex flex-wrap gap-2">
                <dt className="text-muted-foreground">
                  {t("audit.scopePageTypes")}
                </dt>
                <dd className="font-medium">
                  {t("audit.scopePageTypesHtmlOnly")}
                </dd>
              </div>
            </dl>

            {startMutation.isError ? (
              <Alert variant="destructive">
                <AlertDescription>
                  {apiErrorMessage(startMutation.error)}
                </AlertDescription>
              </Alert>
            ) : null}

            <div className="flex flex-wrap gap-2">
              <Button
                type="button"
                disabled={startMutation.isPending || !pendingValues}
                onClick={() => {
                  if (pendingValues)
                    startMutation.mutate({
                      ...pendingValues,
                      // The form promises HTML-only collection; record
                      // it in the frozen config snapshot.
                      allowed_page_types: ["html"],
                    });
                }}
              >
                {startMutation.isPending
                  ? t("audit.confirmingStart")
                  : t("audit.confirmStart")}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={startMutation.isPending}
                onClick={() => setStep("form")}
              >
                {t("audit.backToForm")}
              </Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
