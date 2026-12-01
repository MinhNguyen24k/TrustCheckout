import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  confirmImport,
  getImportJob,
  listFieldMappings,
  listValidationErrors,
  rerunImport,
  saveFieldMapping,
  submitMapping,
} from "../../lib/api";
import { zodResolver } from "../../lib/form";
import {
  ALL_CANONICAL_FIELDS,
  REQUIRED_CANONICAL_FIELDS,
  type CanonicalField,
} from "../../types";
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
import { ImportJobStatusBadge } from "./StatusBadges";
import { Pagination } from "./Pagination";
import { QualitySummary } from "./QualitySummary";

/**
 * /websites/$websiteId/data/import/$jobId — Import wizard (Phase 4).
 *
 * Step 1 (upload) happens on the Data Management page. This page
 * covers step 2 (column mapping), step 3 (validation report),
 * step 4 (confirm) and the running job progress. The visible step
 * follows the job status from the API; while the job is running or
 * validating the page polls GET /imports/{job_id} every 2 s and
 * stops on completed/failed. Nothing here is invented: columns,
 * quality counts and validation errors all come from the API.
 */

/** Best-guess mapping from a CSV header name to a canonical field. */
function guessCanonicalField(column: string): CanonicalField | "" {
  const name = column.trim().toLowerCase().replace(/[\s-]+/g, "_");
  const aliases: Record<string, CanonicalField> = {
    event_id: "event_id",
    eventid: "event_id",
    id: "event_id",
    case_id: "case_id",
    caseid: "case_id",
    case: "case_id",
    session_id: "case_id",
    session: "case_id",
    activity: "activity",
    action: "activity",
    event: "activity",
    event_name: "activity",
    eventname: "activity",
    timestamp: "timestamp",
    time: "timestamp",
    date: "timestamp",
    datetime: "timestamp",
    created_at: "timestamp",
    page_url: "page_url",
    url: "page_url",
    page: "page_url",
    path: "page_url",
    resource: "resource",
    attributes: "attributes",
    properties: "attributes",
    metadata: "attributes",
  };
  return aliases[name] ?? "";
}

const CANONICAL_LABEL_KEYS: Record<CanonicalField, string> = {
  event_id: "data.canonical.event_id",
  case_id: "data.canonical.case_id",
  activity: "data.canonical.activity",
  timestamp: "data.canonical.timestamp",
  page_url: "data.canonical.page_url",
  resource: "data.canonical.resource",
  attributes: "data.canonical.attributes",
};

type WizardStep = "mapping" | "validation" | "progress" | "done" | "failed";

function StepIndicator({
  current,
}: {
  current: WizardStep;
}) {
  const { t } = useTranslation();
  const steps: Array<{ key: WizardStep; labelKey: string }> = [
    { key: "mapping", labelKey: "data.stepMapping" },
    { key: "validation", labelKey: "data.stepValidation" },
    { key: "progress", labelKey: "data.stepConfirm" },
    { key: "done", labelKey: "data.stepDone" },
  ];
  const currentIndex = steps.findIndex((s) => s.key === current);
  return (
    <ol className="flex flex-wrap gap-2 text-sm">
      {steps.map((step, index) => (
        <li
          key={step.key}
          className={
            index === currentIndex
              ? "font-medium text-foreground"
              : "text-muted-foreground"
          }
        >
          {index + 1}. {t(step.labelKey)}
          {index < steps.length - 1 ? <span className="ml-2">›</span> : null}
        </li>
      ))}
    </ol>
  );
}

export function ImportWizardPage() {
  const { t } = useTranslation();
  const { websiteId, jobId } = useParams({
    from: "/websites/$websiteId/data/import/$jobId",
  });
  const queryClient = useQueryClient();
  const [errorsSkip, setErrorsSkip] = useState(0);
  const [showMapping, setShowMapping] = useState(false);
  const [mapping, setMapping] = useState<Record<string, CanonicalField | "">>(
    {},
  );
  const [mappingForJob, setMappingForJob] = useState<string | null>(null);
  const [mappingErrors, setMappingErrors] = useState<string[]>([]);
  const [savedMappingId, setSavedMappingId] = useState("");

  const jobQuery = useQuery({
    queryKey: ["import-job", jobId],
    queryFn: () => getImportJob(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "running" || status === "validating" ? 2000 : false;
    },
  });

  const savedMappingsQuery = useQuery({
    queryKey: ["field-mappings", websiteId],
    queryFn: () => listFieldMappings(websiteId),
  });

  const job = jobQuery.data;
  const columns = job?.columns ?? [];

  // Initialise the mapping from the detected columns once per job.
  useEffect(() => {
    if (!job || mappingForJob === job.id) return;
    const initial: Record<string, CanonicalField | ""> = {};
    for (const column of job.columns ?? []) {
      initial[column] = guessCanonicalField(column);
    }
    setMapping(initial);
    setMappingForJob(job.id);
    setMappingErrors([]);
  }, [job, mappingForJob]);

  const step: WizardStep = useMemo(() => {
    if (!job) return "mapping";
    if (showMapping) return "mapping";
    if (job.status === "completed") return "done";
    if (job.status === "failed") return "failed";
    if (job.status === "running") return "progress";
    if (job.status === "validating" && !job.quality_report) return "progress";
    if (job.quality_report) return "validation";
    return "mapping";
  }, [job, showMapping]);

  const errorsQuery = useQuery({
    queryKey: ["validation-errors", jobId, errorsSkip],
    queryFn: () =>
      listValidationErrors(jobId, { skip: errorsSkip, limit: 20 }),
    enabled: step === "validation" && Boolean(job?.quality_report),
  });

  const invalidateJob = async () => {
    await queryClient.invalidateQueries({ queryKey: ["import-job", jobId] });
  };

  const mappingMutation = useMutation({
    mutationFn: (cleaned: Record<string, CanonicalField>) =>
      submitMapping(jobId, { mapping: cleaned }),
    onSuccess: async () => {
      setShowMapping(false);
      setMappingErrors([]);
      await invalidateJob();
    },
  });

  const confirmMutation = useMutation({
    mutationFn: () => confirmImport(jobId),
    onSuccess: invalidateJob,
  });

  const rerunMutation = useMutation({
    mutationFn: () => rerunImport(jobId),
    onSuccess: invalidateJob,
  });

  const saveMappingSchema = z.object({
    name: z
      .string()
      .min(1, t("validation.nameRequired"))
      .max(100, t("validation.nameMax")),
  });
  type SaveMappingValues = z.infer<typeof saveMappingSchema>;

  const saveForm = useForm<SaveMappingValues>({
    resolver: zodResolver<SaveMappingValues>(saveMappingSchema),
  });

  const saveMappingMutation = useMutation({
    mutationFn: (values: SaveMappingValues) => {
      const cleaned = cleanMapping(mapping);
      return saveFieldMapping(websiteId, {
        name: values.name,
        mapping: cleaned,
      });
    },
    onSuccess: async () => {
      saveForm.reset();
      await queryClient.invalidateQueries({
        queryKey: ["field-mappings", websiteId],
      });
    },
  });

  function cleanMapping(
    raw: Record<string, CanonicalField | "">,
  ): Record<string, CanonicalField> {
    const cleaned: Record<string, CanonicalField> = {};
    for (const [column, field] of Object.entries(raw)) {
      if (field !== "") cleaned[column] = field;
    }
    return cleaned;
  }

  /** Client-side mapping validation: required fields + no duplicates. */
  function validateMapping(
    raw: Record<string, CanonicalField | "">,
  ): string[] {
    const errors: string[] = [];
    const used = Object.values(raw).filter(
      (field): field is CanonicalField => field !== "",
    );
    for (const required of REQUIRED_CANONICAL_FIELDS) {
      if (!used.includes(required)) {
        errors.push(
          t("data.mappingMissingRequired", {
            field: t(CANONICAL_LABEL_KEYS[required]),
          }),
        );
      }
    }
    const seen = new Set<CanonicalField>();
    for (const field of used) {
      if (seen.has(field)) {
        errors.push(
          t("data.mappingDuplicate", {
            field: t(CANONICAL_LABEL_KEYS[field]),
          }),
        );
      }
      seen.add(field);
    }
    return errors;
  }

  const handleSubmitMapping = () => {
    const errors = validateMapping(mapping);
    setMappingErrors(errors);
    if (errors.length > 0) return;
    mappingMutation.mutate(cleanMapping(mapping));
  };

  const handleLoadSavedMapping = (id: string) => {
    setSavedMappingId(id);
    if (!id) return;
    const saved = savedMappingsQuery.data?.find((item) => item.id === id);
    if (!saved) return;
    setMapping((current) => {
      const next = { ...current };
      for (const column of columns) {
        if (saved.mapping[column]) next[column] = saved.mapping[column];
      }
      return next;
    });
  };

  const validationErrors = errorsQuery.data?.items ?? [];
  const validationTotal = errorsQuery.data?.total ?? 0;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("data.wizardTitle")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {job ? job.filename : t("data.wizardSubtitle")}
        </p>
        <p className="mt-2 text-sm">
          <Link
            to="/websites/$websiteId/data"
            params={{ websiteId }}
            className="text-primary underline"
          >
            {t("data.backToData")}
          </Link>
        </p>
      </div>

      {jobQuery.isPending ? (
        <p className="text-sm text-muted-foreground">{t("common.loading")}</p>
      ) : jobQuery.isError || !job ? (
        <Alert variant="destructive">
          <AlertDescription>{t("data.jobLoadError")}</AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <ImportJobStatusBadge status={job.status} />
            <StepIndicator current={step} />
          </div>

          {job.error_message && job.status === "failed" ? (
            <Alert variant="destructive">
              <AlertDescription>{job.error_message}</AlertDescription>
            </Alert>
          ) : null}

          {step === "mapping" ? (
            <Card>
              <CardHeader>
                <CardTitle>{t("data.mappingTitle")}</CardTitle>
                <CardDescription>
                  {t("data.mappingDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4">
                {columns.length === 0 ? (
                  <Alert variant="destructive">
                    <AlertDescription>
                      {t("data.mappingNoColumns")}
                    </AlertDescription>
                  </Alert>
                ) : (
                  <>
                    <div className="grid gap-1.5">
                      <label
                        htmlFor="saved-mapping"
                        className="text-sm font-medium"
                      >
                        {t("data.loadSavedMapping")}
                      </label>
                      <select
                        id="saved-mapping"
                        value={savedMappingId}
                        onChange={(event) =>
                          handleLoadSavedMapping(event.target.value)
                        }
                        disabled={
                          savedMappingsQuery.isPending ||
                          (savedMappingsQuery.data?.length ?? 0) === 0
                        }
                        className="h-10 w-full rounded-md border border-input bg-background px-3 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                      >
                        <option value="">
                          {(savedMappingsQuery.data?.length ?? 0) === 0
                            ? t("data.noSavedMappings")
                            : t("data.chooseSavedMapping")}
                        </option>
                        {(savedMappingsQuery.data ?? []).map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.name}
                          </option>
                        ))}
                      </select>
                    </div>

                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border text-left text-muted-foreground">
                          <th className="py-2 pr-2 font-medium">
                            {t("data.csvColumn")}
                          </th>
                          <th className="py-2 font-medium">
                            {t("data.canonicalField")}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {columns.map((column) => (
                          <tr
                            key={column}
                            className="border-b border-border last:border-0"
                          >
                            <td className="py-2 pr-2 font-mono text-xs break-all">
                              {column}
                            </td>
                            <td className="py-2">
                              <select
                                value={mapping[column] ?? ""}
                                onChange={(event) =>
                                  setMapping((current) => ({
                                    ...current,
                                    [column]: event.target.value as
                                      | CanonicalField
                                      | "",
                                  }))
                                }
                                aria-label={t("data.canonicalFieldFor", {
                                  column,
                                })}
                                className="h-9 w-full rounded-md border border-input bg-background px-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                              >
                                <option value="">
                                  {t("data.notMapped")}
                                </option>
                                {ALL_CANONICAL_FIELDS.map((field) => (
                                  <option key={field} value={field}>
                                    {t(CANONICAL_LABEL_KEYS[field])}
                                    {REQUIRED_CANONICAL_FIELDS.includes(field)
                                      ? ` (${t("data.required")})`
                                      : ""}
                                  </option>
                                ))}
                              </select>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>

                    <p className="text-xs text-muted-foreground">
                      {t("data.requiredFieldsNote")}
                    </p>

                    {mappingErrors.length > 0 ? (
                      <Alert variant="destructive">
                        <AlertDescription>
                          <ul className="grid gap-1">
                            {mappingErrors.map((error) => (
                              <li key={error}>• {error}</li>
                            ))}
                          </ul>
                        </AlertDescription>
                      </Alert>
                    ) : null}
                    {mappingMutation.isError ? (
                      <Alert variant="destructive">
                        <AlertDescription>
                          {apiErrorMessage(mappingMutation.error)}
                        </AlertDescription>
                      </Alert>
                    ) : null}

                    <form
                      onSubmit={saveForm.handleSubmit((values) =>
                        saveMappingMutation.mutate(values),
                      )}
                      className="grid gap-3 border-t border-border pt-4"
                      noValidate
                    >
                      <Field
                        id="mapping-name"
                        label={t("data.saveMappingName")}
                        error={saveForm.formState.errors.name?.message}
                        hint={t("data.saveMappingHint")}
                      >
                        <Input
                          id="mapping-name"
                          placeholder={t("data.saveMappingNamePlaceholder")}
                          {...saveForm.register("name")}
                        />
                      </Field>
                      {saveMappingMutation.isError ? (
                        <Alert variant="destructive">
                          <AlertDescription>
                            {apiErrorMessage(saveMappingMutation.error)}
                          </AlertDescription>
                        </Alert>
                      ) : null}
                      {saveMappingMutation.isSuccess ? (
                        <Alert>
                          <AlertDescription>
                            {t("data.saveMappingSuccess")}
                          </AlertDescription>
                        </Alert>
                      ) : null}
                      <div>
                        <Button
                          type="submit"
                          variant="outline"
                          disabled={saveMappingMutation.isPending}
                        >
                          {saveMappingMutation.isPending
                            ? t("data.savingMapping")
                            : t("data.saveMapping")}
                        </Button>
                      </div>
                    </form>

                    <div>
                      <Button
                        type="button"
                        disabled={mappingMutation.isPending}
                        onClick={handleSubmitMapping}
                      >
                        {mappingMutation.isPending
                          ? t("data.submittingMapping")
                          : t("data.submitMapping")}
                      </Button>
                    </div>
                  </>
                )}
              </CardContent>
            </Card>
          ) : null}

          {step === "validation" ? (
            <Card>
              <CardHeader>
                <CardTitle>{t("data.validationTitle")}</CardTitle>
                <CardDescription>
                  {t("data.validationDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-6">
                <QualitySummary quality={job.quality_report} />

                <div className="grid gap-3 border-t border-border pt-4">
                  <h3 className="text-sm font-medium">
                    {t("data.errorsTitle")}
                  </h3>
                  {errorsQuery.isPending ? (
                    <p className="text-sm text-muted-foreground">
                      {t("common.loading")}
                    </p>
                  ) : errorsQuery.isError ? (
                    <Alert variant="destructive">
                      <AlertDescription>
                        {t("data.errorsLoadError")}
                      </AlertDescription>
                    </Alert>
                  ) : validationErrors.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      {t("data.errorsEmpty")}
                    </p>
                  ) : (
                    <>
                      <div className="overflow-x-auto">
                        <table className="w-full text-sm">
                          <thead>
                            <tr className="border-b border-border text-left text-muted-foreground">
                              <th className="py-2 pr-2 font-medium">
                                {t("data.errorsRow")}
                              </th>
                              <th className="py-2 pr-2 font-medium">
                                {t("data.errorsField")}
                              </th>
                              <th className="py-2 pr-2 font-medium">
                                {t("data.errorsCode")}
                              </th>
                              <th className="py-2 font-medium">
                                {t("data.errorsMessage")}
                              </th>
                            </tr>
                          </thead>
                          <tbody>
                            {validationErrors.map((error, index) => (
                              <tr
                                key={`${error.row_number}-${error.field}-${index}`}
                                className="border-b border-border align-top last:border-0"
                              >
                                <td className="py-2 pr-2">{error.row_number}</td>
                                <td className="py-2 pr-2">
                                  {error.field ?? "—"}
                                </td>
                                <td className="py-2 pr-2 font-mono text-xs">
                                  {error.code}
                                </td>
                                <td className="py-2">{error.message}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                      <Pagination
                        skip={errorsSkip}
                        limit={20}
                        total={validationTotal}
                        onPageChange={setErrorsSkip}
                      />
                    </>
                  )}
                </div>

                {confirmMutation.isError ? (
                  <Alert variant="destructive">
                    <AlertDescription>
                      {apiErrorMessage(confirmMutation.error)}
                    </AlertDescription>
                  </Alert>
                ) : null}
                <p className="text-sm text-muted-foreground">
                  {t("data.confirmNote")}
                </p>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    disabled={confirmMutation.isPending}
                    onClick={() => confirmMutation.mutate()}
                  >
                    {confirmMutation.isPending
                      ? t("data.confirming")
                      : t("data.confirmButton")}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setShowMapping(true)}
                  >
                    {t("data.backToMapping")}
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {step === "progress" ? (
            <Card>
              <CardHeader>
                <CardTitle>
                  {job.status === "validating"
                    ? t("data.progressValidating")
                    : t("data.progressTitle")}
                </CardTitle>
                <CardDescription>
                  {t("data.progressDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4">
                <div
                  className="h-2 w-full overflow-hidden rounded-full bg-muted"
                  role="progressbar"
                  aria-valuenow={job.progress ?? 0}
                  aria-valuemin={0}
                  aria-valuemax={100}
                >
                  <div
                    className="h-full bg-primary transition-all"
                    style={{ width: `${job.progress ?? 0}%` }}
                  />
                </div>
                <p className="text-sm text-muted-foreground">
                  {t("data.jobProgress", { percent: job.progress ?? 0 })}
                </p>
                <QualitySummary quality={job.quality_report} />
              </CardContent>
            </Card>
          ) : null}

          {step === "done" ? (
            <Card>
              <CardHeader>
                <CardTitle>{t("data.doneTitle")}</CardTitle>
                <CardDescription>{t("data.doneDescription")}</CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4">
                <QualitySummary quality={job.quality_report} />
                {job.dataset_id ? (
                  <div>
                    <Link
                      to="/datasets/$datasetId"
                      params={{ datasetId: job.dataset_id }}
                      className="text-sm font-medium text-primary underline"
                    >
                      {t("data.viewResultDataset")}
                    </Link>
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground">
                    {t("data.doneNoDatasetLink")}
                  </p>
                )}
                <div>
                  <Link
                    to="/websites/$websiteId/data"
                    params={{ websiteId }}
                    className="text-sm font-medium text-primary underline"
                  >
                    {t("data.backToData")}
                  </Link>
                </div>
              </CardContent>
            </Card>
          ) : null}

          {step === "failed" ? (
            <Card>
              <CardHeader>
                <CardTitle>{t("data.failedTitle")}</CardTitle>
                <CardDescription>
                  {t("data.failedDescription")}
                </CardDescription>
              </CardHeader>
              <CardContent className="grid gap-4">
                {rerunMutation.isError ? (
                  <Alert variant="destructive">
                    <AlertDescription>
                      {apiErrorMessage(rerunMutation.error)}
                    </AlertDescription>
                  </Alert>
                ) : null}
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    disabled={rerunMutation.isPending}
                    onClick={() => rerunMutation.mutate()}
                  >
                    {rerunMutation.isPending
                      ? t("data.rerunning")
                      : t("data.rerun")}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setShowMapping(true)}
                  >
                    {t("data.backToMapping")}
                  </Button>
                </div>
              </CardContent>
            </Card>
          ) : null}
        </>
      )}
    </div>
  );
}
