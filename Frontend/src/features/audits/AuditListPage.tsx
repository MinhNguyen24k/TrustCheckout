import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { getWebsite, listAudits } from "../../lib/api";
import { formatDateTime, formatDurationBetween } from "../../lib/utils";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { Pagination } from "../data/Pagination";
import { AuditStatusBadge } from "./AuditStatusBadge";
import { StartAuditForm } from "./StartAuditForm";
import { useCanManageWebsite } from "./useCanManage";

/**
 * /websites/$websiteId/audits — Audit history for a website
 * (Phase 5).
 *
 * Table of audits (started, status, progress, pages
 * collected/failed, duration) with the Start Audit form on top.
 * All rows come from GET /websites/{website_id}/audits; no polling
 * here — the detail page polls while an audit is running.
 */
export function AuditListPage() {
  const { t, i18n } = useTranslation();
  const { websiteId } = useParams({ from: "/websites/$websiteId/audits" });
  const [skip, setSkip] = useState(0);
  const pageSize = 20;

  const websiteQuery = useQuery({
    queryKey: ["website", websiteId],
    queryFn: () => getWebsite(websiteId),
  });

  const auditsQuery = useQuery({
    queryKey: ["audits", websiteId, skip],
    queryFn: () => listAudits(websiteId, { skip, limit: pageSize }),
  });

  const canManage = useCanManageWebsite(websiteId);
  const website = websiteQuery.data;
  const audits = auditsQuery.data?.items ?? [];
  const auditsTotal = auditsQuery.data?.total ?? 0;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("audit.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {website
            ? t("audit.subtitle", { name: website.name })
            : t("audit.subtitleNoWebsite")}
        </p>
        <p className="mt-2 text-sm">
          <Link to="/websites" className="text-primary underline">
            {t("audit.backToWebsites")}
          </Link>
        </p>
      </div>

      {websiteQuery.isError ? (
        <Alert variant="destructive">
          <AlertDescription>{t("audit.loadError")}</AlertDescription>
        </Alert>
      ) : null}

      {website ? (
        canManage === false ? (
          <Alert>
            <AlertDescription>{t("audit.viewerNote")}</AlertDescription>
          </Alert>
        ) : (
          <StartAuditForm website={website} />
        )
      ) : null}

      <Card>
        <CardHeader>
          <CardTitle>{t("audit.historyTitle")}</CardTitle>
          <CardDescription>{t("audit.historyDescription")}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {auditsQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("common.loading")}
            </p>
          ) : auditsQuery.isError ? (
            <Alert variant="destructive">
              <AlertDescription>{t("audit.loadError")}</AlertDescription>
            </Alert>
          ) : audits.length === 0 ? (
            <div className="grid gap-2">
              <p className="text-sm font-medium">{t("audit.listEmpty")}</p>
              <p className="text-sm text-muted-foreground">
                {t("audit.listEmptyHint")}
              </p>
            </div>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b border-border text-left text-muted-foreground">
                      <th className="py-2 pr-2 font-medium">
                        {t("audit.tableStarted")}
                      </th>
                      <th className="py-2 pr-2 font-medium">
                        {t("audit.tableStatus")}
                      </th>
                      <th className="py-2 pr-2 font-medium">
                        {t("audit.tableProgress")}
                      </th>
                      <th className="py-2 pr-2 font-medium">
                        {t("audit.tablePages")}
                      </th>
                      <th className="py-2 pr-2 font-medium">
                        {t("audit.tableDuration")}
                      </th>
                      <th className="py-2 font-medium">
                        <span className="sr-only">
                          {t("data.viewDetails")}
                        </span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {audits.map((audit) => {
                      const startedAt =
                        audit.started_at ?? audit.created_at;
                      const duration = formatDurationBetween(
                        startedAt,
                        audit.finished_at,
                      );
                      return (
                        <tr
                          key={audit.id}
                          className="border-b border-border align-top last:border-0"
                        >
                          <td className="py-2 pr-2 whitespace-nowrap">
                            {formatDateTime(startedAt, i18n.language)}
                          </td>
                          <td className="py-2 pr-2">
                            <AuditStatusBadge status={audit.status} />
                          </td>
                          <td className="py-2 pr-2">
                            {audit.progress != null
                              ? t("audit.progressPercent", {
                                  percent: audit.progress,
                                })
                              : "—"}
                          </td>
                          <td className="py-2 pr-2">
                            {t("audit.pagesSummary", {
                              collected: audit.pages_collected ?? 0,
                              failed: audit.pages_failed ?? 0,
                            })}
                          </td>
                          <td className="py-2 pr-2 whitespace-nowrap">
                            {duration || "—"}
                          </td>
                          <td className="py-2">
                            <Link
                              to="/audits/$auditId"
                              params={{ auditId: audit.id }}
                              className="font-medium text-primary underline"
                            >
                              {t("data.viewDetails")}
                            </Link>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <Pagination
                skip={skip}
                limit={pageSize}
                total={auditsTotal}
                onPageChange={setSkip}
              />
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
