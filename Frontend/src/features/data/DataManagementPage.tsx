import { useRef, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  getWebsite,
  listDatasets,
  listImports,
  uploadImport,
} from "../../lib/api";
import { formatDateTime } from "../../lib/utils";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { Input } from "../../components/ui/Input";
import { Label } from "../../components/ui/Label";
import { DatasetStatusBadge, ImportJobStatusBadge } from "./StatusBadges";
import { Pagination } from "./Pagination";

/**
 * /websites/$websiteId/data — Data Management (Phase 4).
 *
 * Upload card (CSV only, 10 MB client-side limit, real API error
 * on failure) + the website's datasets + its import jobs, all from
 * real API data. No fake numbers: empty states when there is
 * nothing yet. Upload success navigates to the import wizard for
 * the new job.
 */

const MAX_FILE_BYTES = 10 * 1024 * 1024;

function UploadCard({ websiteId }: { websiteId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [clientError, setClientError] = useState<string | null>(null);

  const uploadMutation = useMutation({
    mutationFn: (file: File) => uploadImport(websiteId, file),
    onSuccess: (job) => {
      void navigate({
        to: "/websites/$websiteId/data/import/$jobId",
        params: { websiteId, jobId: job.id },
      });
    },
  });

  const handleFileChange = (file: File | undefined) => {
    setClientError(null);
    if (!file) {
      setSelectedFile(null);
      return;
    }
    const name = file.name.toLowerCase();
    if (!name.endsWith(".csv")) {
      setSelectedFile(null);
      setClientError(t("data.fileTypeError"));
      return;
    }
    if (file.size > MAX_FILE_BYTES) {
      setSelectedFile(null);
      setClientError(t("data.fileTooLarge", { maxMb: 10 }));
      return;
    }
    setSelectedFile(file);
  };

  const handleUpload = () => {
    if (!selectedFile) {
      setClientError(t("data.fileRequired"));
      return;
    }
    uploadMutation.mutate(selectedFile);
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("data.uploadTitle")}</CardTitle>
        <CardDescription>{t("data.uploadDescription")}</CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        <div className="grid gap-1.5">
          <Label htmlFor="import-file">{t("data.uploadChooseFile")}</Label>
          <Input
            id="import-file"
            ref={fileInputRef}
            type="file"
            accept=".csv,text/csv"
            onChange={(event) =>
              handleFileChange(event.target.files?.[0])
            }
          />
          <p className="text-xs text-muted-foreground">
            {t("data.maxSizeNote", { maxMb: 10 })}
          </p>
        </div>
        {selectedFile ? (
          <p className="text-sm">
            {t("data.uploadSelectedFile", {
              name: selectedFile.name,
              size: (selectedFile.size / 1024).toFixed(1),
            })}
          </p>
        ) : null}
        {clientError ? (
          <Alert variant="destructive">
            <AlertDescription>{clientError}</AlertDescription>
          </Alert>
        ) : null}
        {uploadMutation.isError ? (
          <Alert variant="destructive">
            <AlertDescription>
              {apiErrorMessage(uploadMutation.error)}
            </AlertDescription>
          </Alert>
        ) : null}
        <div>
          <Button
            type="button"
            disabled={!selectedFile || uploadMutation.isPending}
            onClick={handleUpload}
          >
            {uploadMutation.isPending
              ? t("data.uploading")
              : t("data.uploadButton")}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export function DataManagementPage() {
  const { t, i18n } = useTranslation();
  const { websiteId } = useParams({
    from: "/websites/$websiteId/data",
  });
  const [datasetsSkip, setDatasetsSkip] = useState(0);
  const [jobsSkip, setJobsSkip] = useState(0);
  const pageSize = 20;

  const websiteQuery = useQuery({
    queryKey: ["website", websiteId],
    queryFn: () => getWebsite(websiteId),
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets", websiteId, datasetsSkip],
    queryFn: () =>
      listDatasets(websiteId, { skip: datasetsSkip, limit: pageSize }),
  });

  const importsQuery = useQuery({
    queryKey: ["imports", websiteId, jobsSkip],
    queryFn: () =>
      listImports(websiteId, { skip: jobsSkip, limit: pageSize }),
  });

  const website = websiteQuery.data;
  const datasets = datasetsQuery.data?.items ?? [];
  const datasetsTotal = datasetsQuery.data?.total ?? 0;
  const jobs = importsQuery.data?.items ?? [];
  const jobsTotal = importsQuery.data?.total ?? 0;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("data.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {website
            ? t("data.subtitleForWebsite", { name: website.name })
            : t("data.subtitle")}
        </p>
        <p className="mt-2 text-sm">
          <Link to="/websites" className="text-primary underline">
            {t("data.backToWebsites")}
          </Link>
        </p>
      </div>

      {websiteQuery.isError ? (
        <Alert variant="destructive">
          <AlertDescription>{t("data.loadError")}</AlertDescription>
        </Alert>
      ) : null}

      <UploadCard websiteId={websiteId} />

      {/* Datasets */}
      <Card>
        <CardHeader>
          <CardTitle>{t("data.datasetsTitle")}</CardTitle>
          <CardDescription>{t("data.datasetsDescription")}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {datasetsQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("common.loading")}
            </p>
          ) : datasetsQuery.isError ? (
            <Alert variant="destructive">
              <AlertDescription>{t("data.loadError")}</AlertDescription>
            </Alert>
          ) : datasets.length === 0 ? (
            <div className="grid gap-2">
              <p className="text-sm font-medium">{t("data.datasetsEmpty")}</p>
              <p className="text-sm text-muted-foreground">
                {t("data.datasetsEmptyHint")}
              </p>
            </div>
          ) : (
            <>
              <ul className="divide-y divide-border">
                {datasets.map((dataset) => (
                  <li
                    key={dataset.id}
                    className="flex flex-wrap items-center gap-3 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">
                        {dataset.name}
                      </p>
                      <p className="truncate text-sm text-muted-foreground">
                        {t("data.sourceFile", {
                          filename: dataset.source_filename ?? "—",
                        })}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {t("data.datasetRowSummary", {
                          rows: dataset.row_count,
                          valid: dataset.valid_rows,
                          invalid: dataset.invalid_rows,
                        })}
                        {" · "}
                        {formatDateTime(dataset.created_at, i18n.language)}
                      </p>
                    </div>
                    <DatasetStatusBadge status={dataset.status} />
                    <Link
                      to="/datasets/$datasetId"
                      params={{ datasetId: dataset.id }}
                      className="text-sm font-medium text-primary underline"
                    >
                      {t("data.viewDetails")}
                    </Link>
                  </li>
                ))}
              </ul>
              <Pagination
                skip={datasetsSkip}
                limit={pageSize}
                total={datasetsTotal}
                onPageChange={setDatasetsSkip}
              />
            </>
          )}
        </CardContent>
      </Card>

      {/* Import jobs */}
      <Card>
        <CardHeader>
          <CardTitle>{t("data.jobsTitle")}</CardTitle>
          <CardDescription>{t("data.jobsDescription")}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {importsQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("common.loading")}
            </p>
          ) : importsQuery.isError ? (
            <Alert variant="destructive">
              <AlertDescription>{t("data.loadError")}</AlertDescription>
            </Alert>
          ) : jobs.length === 0 ? (
            <div className="grid gap-2">
              <p className="text-sm font-medium">{t("data.jobsEmpty")}</p>
              <p className="text-sm text-muted-foreground">
                {t("data.jobsEmptyHint")}
              </p>
            </div>
          ) : (
            <>
              <ul className="divide-y divide-border">
                {jobs.map((job) => (
                  <li
                    key={job.id}
                    className="flex flex-wrap items-center gap-3 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">
                        {job.filename}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {formatDateTime(job.created_at, i18n.language)}
                        {job.progress != null &&
                        (job.status === "running" ||
                          job.status === "validating")
                          ? ` · ${t("data.jobProgress", { percent: job.progress })}`
                          : ""}
                      </p>
                      {job.error_message ? (
                        <p className="mt-1 truncate text-xs text-destructive">
                          {job.error_message}
                        </p>
                      ) : null}
                    </div>
                    <ImportJobStatusBadge status={job.status} />
                    <Link
                      to="/websites/$websiteId/data/import/$jobId"
                      params={{ websiteId, jobId: job.id }}
                      className="text-sm font-medium text-primary underline"
                    >
                      {t("data.openWizard")}
                    </Link>
                  </li>
                ))}
              </ul>
              <Pagination
                skip={jobsSkip}
                limit={pageSize}
                total={jobsTotal}
                onPageChange={setJobsSkip}
              />
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
