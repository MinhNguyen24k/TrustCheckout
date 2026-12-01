import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  archiveDataset,
  getDataset,
  listDatasetEvents,
  restoreDataset,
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
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";
import { DatasetStatusBadge } from "./StatusBadges";
import { Pagination } from "./Pagination";
import { QualitySummary } from "./QualitySummary";

/**
 * /datasets/$datasetId — Dataset detail (Phase 4).
 *
 * Quality summary + sample events from the detail endpoint, the
 * full events table (paginated, filterable by case_id / activity)
 * and archive/restore. All data is real API data; filters are sent
 * to the backend, not applied to a fake local list.
 */

export function DatasetDetailPage() {
  const { t, i18n } = useTranslation();
  const { datasetId } = useParams({ from: "/datasets/$datasetId" });
  const queryClient = useQueryClient();
  const [eventsSkip, setEventsSkip] = useState(0);
  const [caseFilter, setCaseFilter] = useState("");
  const [activityFilter, setActivityFilter] = useState("");
  const [appliedCase, setAppliedCase] = useState("");
  const [appliedActivity, setAppliedActivity] = useState("");
  const pageSize = 20;

  const datasetQuery = useQuery({
    queryKey: ["dataset", datasetId],
    queryFn: () => getDataset(datasetId),
  });

  const eventsQuery = useQuery({
    queryKey: ["dataset-events", datasetId, eventsSkip, appliedCase, appliedActivity],
    queryFn: () =>
      listDatasetEvents(datasetId, {
        skip: eventsSkip,
        limit: pageSize,
        case_id: appliedCase || undefined,
        activity: appliedActivity || undefined,
      }),
  });

  const dataset = datasetQuery.data;
  const events = eventsQuery.data?.items ?? [];
  const eventsTotal = eventsQuery.data?.total ?? 0;
  const sampleEvents = dataset?.events_sample ?? [];

  const archiveMutation = useMutation({
    mutationFn: () => archiveDataset(datasetId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["dataset", datasetId] });
      await queryClient.invalidateQueries({ queryKey: ["datasets"] });
    },
  });

  const restoreMutation = useMutation({
    mutationFn: () => restoreDataset(datasetId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["dataset", datasetId] });
      await queryClient.invalidateQueries({ queryKey: ["datasets"] });
    },
  });

  const applyFilters = () => {
    setAppliedCase(caseFilter.trim());
    setAppliedActivity(activityFilter.trim());
    setEventsSkip(0);
  };

  const clearFilters = () => {
    setCaseFilter("");
    setActivityFilter("");
    setAppliedCase("");
    setAppliedActivity("");
    setEventsSkip(0);
  };

  const actionError = archiveMutation.isError
    ? archiveMutation.error
    : restoreMutation.isError
      ? restoreMutation.error
      : null;
  const actionPending = archiveMutation.isPending || restoreMutation.isPending;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">
          {dataset ? dataset.name : t("data.datasetTitle")}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {dataset
            ? t("data.sourceFile", {
                filename: dataset.source_filename ?? "—",
              })
            : t("data.datasetSubtitle")}
        </p>
      </div>

      {datasetQuery.isPending ? (
        <p className="text-sm text-muted-foreground">{t("common.loading")}</p>
      ) : datasetQuery.isError || !dataset ? (
        <Alert variant="destructive">
          <AlertDescription>{t("data.datasetLoadError")}</AlertDescription>
        </Alert>
      ) : (
        <>
          <Card>
            <CardHeader>
              <CardTitle>{t("data.datasetSummaryTitle")}</CardTitle>
              <CardDescription>
                {t("data.datasetRowSummary", {
                  rows: dataset.row_count,
                  valid: dataset.valid_rows,
                  invalid: dataset.invalid_rows,
                })}
                {" · "}
                {formatDateTime(dataset.created_at, i18n.language)}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <DatasetStatusBadge status={dataset.status} />
              </div>
              <QualitySummary quality={dataset.quality_report} />
              {sampleEvents.length > 0 ? (
                <div className="grid gap-2 border-t border-border pt-4">
                  <h3 className="text-sm font-medium">
                    {t("data.sampleEventsTitle")}
                  </h3>
                  <ul className="grid gap-1 text-sm text-muted-foreground">
                    {sampleEvents.slice(0, 5).map((event, index) => (
                      <li key={event.event_id ?? index} className="truncate">
                        {event.case_id} — {event.activity} —{" "}
                        {formatDateTime(event.timestamp, i18n.language)}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {actionError ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    {apiErrorMessage(actionError)}
                  </AlertDescription>
                </Alert>
              ) : null}
              {archiveMutation.isSuccess || restoreMutation.isSuccess ? (
                <Alert>
                  <AlertDescription>
                    {archiveMutation.isSuccess
                      ? t("data.archiveSuccess")
                      : t("data.restoreSuccess")}
                  </AlertDescription>
                </Alert>
              ) : null}
              <div className="flex flex-wrap gap-2">
                {dataset.status === "archived" ? (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={actionPending}
                    onClick={() => {
                      if (window.confirm(t("data.restoreConfirm"))) {
                        restoreMutation.mutate();
                      }
                    }}
                  >
                    {actionPending ? t("common.loading") : t("common.restore")}
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={actionPending}
                    onClick={() => {
                      if (window.confirm(t("data.archiveConfirm"))) {
                        archiveMutation.mutate();
                      }
                    }}
                  >
                    {actionPending ? t("common.loading") : t("common.archive")}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>{t("data.eventsTitle")}</CardTitle>
              <CardDescription>{t("data.eventsDescription")}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div className="grid gap-3 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
                <Field id="filter-case" label={t("data.filterCaseId")}>
                  <Input
                    id="filter-case"
                    value={caseFilter}
                    onChange={(event) => setCaseFilter(event.target.value)}
                    placeholder={t("data.filterCaseIdPlaceholder")}
                  />
                </Field>
                <Field id="filter-activity" label={t("data.filterActivity")}>
                  <Input
                    id="filter-activity"
                    value={activityFilter}
                    onChange={(event) => setActivityFilter(event.target.value)}
                    placeholder={t("data.filterActivityPlaceholder")}
                  />
                </Field>
                <div className="flex gap-2">
                  <Button type="button" onClick={applyFilters}>
                    {t("data.filterApply")}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={clearFilters}
                  >
                    {t("data.filterClear")}
                  </Button>
                </div>
              </div>

              {eventsQuery.isPending ? (
                <p className="text-sm text-muted-foreground">
                  {t("common.loading")}
                </p>
              ) : eventsQuery.isError ? (
                <Alert variant="destructive">
                  <AlertDescription>{t("data.eventsLoadError")}</AlertDescription>
                </Alert>
              ) : events.length === 0 ? (
                <p className="text-sm text-muted-foreground">
                  {t("data.eventsEmpty")}
                </p>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border text-left text-muted-foreground">
                          <th className="py-2 pr-2 font-medium">
                            {t("data.eventCaseId")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("data.eventActivity")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("data.eventTimestamp")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("data.eventPageUrl")}
                          </th>
                          <th className="py-2 font-medium">
                            {t("data.eventResource")}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {events.map((event, index) => (
                          <tr
                            key={event.event_id ?? `${event.case_id}-${index}`}
                            className="border-b border-border align-top last:border-0"
                          >
                            <td className="py-2 pr-2 break-all">
                              {event.case_id}
                            </td>
                            <td className="py-2 pr-2 break-all">
                              {event.activity}
                            </td>
                            <td className="py-2 pr-2 whitespace-nowrap">
                              {formatDateTime(event.timestamp, i18n.language)}
                            </td>
                            <td className="py-2 pr-2 break-all">
                              {event.page_url ?? "—"}
                            </td>
                            <td className="py-2 break-all">
                              {event.resource ?? "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination
                    skip={eventsSkip}
                    limit={pageSize}
                    total={eventsTotal}
                    onPageChange={setEventsSkip}
                  />
                </>
              )}
            </CardContent>
          </Card>

          <p className="text-sm">
            <Link
              to="/websites"
              className="text-primary underline"
            >
              {t("data.backToWebsites")}
            </Link>
          </p>
        </>
      )}
    </div>
  );
}
