import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  cancelAudit,
  fetchEvidenceFile,
  getAudit,
  listAuditEvidence,
  listAuditFindings,
  listAuditPages,
} from "../../lib/api";
import { formatDateTime, formatDurationBetween } from "../../lib/utils";
import { TERMINAL_AUDIT_STATUSES, type AuditEvidence } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { Pagination } from "../data/Pagination";
import { AuditPageStatusBadge, AuditStatusBadge } from "./AuditStatusBadge";
import { useCanManageWebsite } from "./useCanManage";

/**
 * /audits/$auditId — Audit detail (Phase 5).
 *
 * Status + progress (polls GET /audits/{id} every 2 s while the
 * audit is queued/running, stops on a terminal status), config
 * summary, cancel button, and the paginated page / finding /
 * evidence lists. Everything is real API data — no invented
 * scores or charts. Dark Pattern findings are Phase 6 and do not
 * appear here.
 */

/** Screenshot evidence, rendered from the authenticated file
 * endpoint. The bytes are fetched through axios (so the HttpOnly
 * cookie / Bearer token is sent) and shown via an object URL —
 * a plain <img src> would not carry cross-origin credentials. */
function EvidenceImage({
  auditId,
  evidence,
}: {
  auditId: string;
  evidence: AuditEvidence;
}) {
  const { t } = useTranslation();
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  const fileQuery = useQuery({
    queryKey: ["audit-evidence-file", auditId, evidence.id],
    queryFn: () => fetchEvidenceFile(auditId, evidence.id),
    staleTime: Infinity,
    retry: false,
  });

  useEffect(() => {
    if (!fileQuery.data) return;
    const url = URL.createObjectURL(fileQuery.data);
    setObjectUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [fileQuery.data]);

  if (fileQuery.isPending) {
    return (
      <p className="text-sm text-muted-foreground">
        {t("audit.evidenceLoading")}
      </p>
    );
  }
  if (fileQuery.isError || !objectUrl) {
    return (
      <Alert variant="destructive">
        <AlertDescription>
          {t("audit.evidenceFileLoadError")}
        </AlertDescription>
      </Alert>
    );
  }
  return (
    <img
      src={objectUrl}
      alt={t("audit.evidenceImageAlt")}
      className="max-h-96 w-auto max-w-full rounded-md border border-border"
    />
  );
}

/** Open / download a non-image evidence file (HTML snapshot). */
function EvidenceFileActions({
  auditId,
  evidence,
}: {
  auditId: string;
  evidence: AuditEvidence;
}) {
  const { t } = useTranslation();
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  const openFile = async (download: boolean) => {
    setError(false);
    setBusy(true);
    try {
      const blob = await fetchEvidenceFile(auditId, evidence.id);
      const url = URL.createObjectURL(blob);
      if (download) {
        const anchor = document.createElement("a");
        anchor.href = url;
        // File name from the stored path (e.g. screenshot.png);
        // the backend returns `stored_path`, not a file name.
        const fileName =
          evidence.stored_path.split("/").pop() ||
          `evidence-${evidence.id}.html`;
        anchor.download = fileName;
        document.body.appendChild(anchor);
        anchor.click();
        anchor.remove();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else {
        window.open(url, "_blank", "noopener,noreferrer");
        setTimeout(() => URL.revokeObjectURL(url), 60_000);
      }
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => void openFile(false)}
        >
          {t("audit.evidenceOpen")}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => void openFile(true)}
        >
          {t("audit.evidenceDownload")}
        </Button>
      </div>
      {error ? (
        <Alert variant="destructive">
          <AlertDescription>
            {t("audit.evidenceFileLoadError")}
          </AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}

export function AuditDetailPage() {
  const { t, i18n } = useTranslation();
  const { auditId } = useParams({ from: "/audits/$auditId" });
  const queryClient = useQueryClient();
  const [pagesSkip, setPagesSkip] = useState(0);
  const [findingsSkip, setFindingsSkip] = useState(0);
  const [evidenceSkip, setEvidenceSkip] = useState(0);
  const pageSize = 20;

  const auditQuery = useQuery({
    queryKey: ["audit", auditId],
    queryFn: () => getAudit(auditId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && !TERMINAL_AUDIT_STATUSES.includes(status)
        ? 2000
        : false;
    },
  });

  const audit = auditQuery.data;
  const canManage = useCanManageWebsite(audit?.website_id);
  const isActive =
    audit &&
    (audit.status === "queued" || audit.status === "running");

  const pagesQuery = useQuery({
    queryKey: ["audit-pages", auditId, pagesSkip],
    queryFn: () => listAuditPages(auditId, { skip: pagesSkip, limit: pageSize }),
    enabled: Boolean(audit),
  });

  const findingsQuery = useQuery({
    queryKey: ["audit-findings", auditId, findingsSkip],
    queryFn: () =>
      listAuditFindings(auditId, { skip: findingsSkip, limit: pageSize }),
    enabled: Boolean(audit),
  });

  const evidenceQuery = useQuery({
    queryKey: ["audit-evidence", auditId, evidenceSkip],
    queryFn: () =>
      listAuditEvidence(auditId, { skip: evidenceSkip, limit: pageSize }),
    enabled: Boolean(audit),
  });

  const cancelMutation = useMutation({
    mutationFn: () => cancelAudit(auditId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["audit", auditId] });
      await queryClient.invalidateQueries({ queryKey: ["audits"] });
    },
  });

  const pages = pagesQuery.data?.items ?? [];
  const pagesTotal = pagesQuery.data?.total ?? 0;
  const findings = findingsQuery.data?.items ?? [];
  const findingsTotal = findingsQuery.data?.total ?? 0;
  const evidenceItems = evidenceQuery.data?.items ?? [];
  const evidenceTotal = evidenceQuery.data?.total ?? 0;

  // The backend returns only `page_id` on findings/evidence, so
  // resolve page URLs from the (paginated) pages list loaded here.
  const pageUrlById = new Map(pages.map((page) => [page.id, page.url]));

  const startedAt = audit?.started_at ?? audit?.created_at;
  const duration = audit
    ? formatDurationBetween(startedAt, audit.finished_at)
    : "";

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("audit.detailTitle")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("audit.detailSubtitle", { id: auditId })}
        </p>
        {audit ? (
          <p className="mt-2 text-sm">
            <Link
              to="/websites/$websiteId/audits"
              params={{ websiteId: audit.website_id }}
              className="text-primary underline"
            >
              {t("audit.backToAudits")}
            </Link>
          </p>
        ) : null}
      </div>

      {auditQuery.isPending ? (
        <p className="text-sm text-muted-foreground">{t("common.loading")}</p>
      ) : auditQuery.isError || !audit ? (
        <Alert variant="destructive">
          <AlertDescription>{t("audit.detailLoadError")}</AlertDescription>
        </Alert>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <AuditStatusBadge status={audit.status} />
            {isActive ? (
              <span className="text-sm text-muted-foreground">
                {t("audit.progressPercent", {
                  percent: audit.progress ?? 0,
                })}
              </span>
            ) : null}
          </div>

          {audit.error_message && audit.status === "failed" ? (
            <Alert variant="destructive">
              <AlertDescription>{audit.error_message}</AlertDescription>
            </Alert>
          ) : null}

          {/* Status + progress */}
          <Card>
            <CardHeader>
              <CardTitle>{t("audit.progressTitle")}</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4">
              <div
                className="h-2 w-full overflow-hidden rounded-full bg-muted"
                role="progressbar"
                aria-valuenow={audit.progress ?? 0}
                aria-valuemin={0}
                aria-valuemax={100}
              >
                <div
                  className="h-full bg-primary transition-all"
                  style={{ width: `${audit.progress ?? 0}%` }}
                />
              </div>
              <dl className="grid gap-2 text-sm">
                <div className="flex flex-wrap gap-2">
                  <dt className="text-muted-foreground">
                    {t("audit.pagesCollectedLabel")}
                  </dt>
                  <dd>{audit.pages_collected ?? 0}</dd>
                  <dt className="text-muted-foreground">
                    {t("audit.pagesFailedLabel")}
                  </dt>
                  <dd>{audit.pages_failed ?? 0}</dd>
                </div>
                <div className="flex flex-wrap gap-2">
                  <dt className="text-muted-foreground">
                    {t("audit.startedAt")}
                  </dt>
                  <dd>
                    {startedAt
                      ? formatDateTime(startedAt, i18n.language)
                      : "—"}
                  </dd>
                </div>
                <div className="flex flex-wrap gap-2">
                  <dt className="text-muted-foreground">
                    {t("audit.finishedAt")}
                  </dt>
                  <dd>
                    {audit.finished_at
                      ? formatDateTime(audit.finished_at, i18n.language)
                      : t("audit.notFinished")}
                  </dd>
                </div>
                <div className="flex flex-wrap gap-2">
                  <dt className="text-muted-foreground">
                    {t("audit.duration")}
                  </dt>
                  <dd>{duration || "—"}</dd>
                </div>
              </dl>

              {isActive && canManage !== false ? (
                <div className="grid gap-2">
                  {cancelMutation.isError ? (
                    <Alert variant="destructive">
                      <AlertDescription>
                        {apiErrorMessage(cancelMutation.error)}
                      </AlertDescription>
                    </Alert>
                  ) : null}
                  <div>
                    <Button
                      type="button"
                      variant="destructive"
                      disabled={cancelMutation.isPending}
                      onClick={() => {
                        if (window.confirm(t("audit.cancelConfirm"))) {
                          cancelMutation.mutate();
                        }
                      }}
                    >
                      {cancelMutation.isPending
                        ? t("audit.cancelling")
                        : t("audit.cancel")}
                    </Button>
                  </div>
                </div>
              ) : null}
            </CardContent>
          </Card>

          {/* Config summary */}
          <Card>
            <CardHeader>
              <CardTitle>{t("audit.configTitle")}</CardTitle>
            </CardHeader>
            <CardContent>
              {audit.config ? (
                <dl className="grid gap-2 text-sm">
                  <div className="flex flex-wrap gap-2">
                    <dt className="text-muted-foreground">
                      {t("audit.scopeStartUrl")}
                    </dt>
                    <dd className="break-all">
                      {audit.config.start_url ?? "—"}
                    </dd>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <dt className="text-muted-foreground">
                      {t("audit.scopeMaxPages")}
                    </dt>
                    <dd>{audit.config.max_pages}</dd>
                    <dt className="text-muted-foreground">
                      {t("audit.scopeDepth")}
                    </dt>
                    <dd>{audit.config.max_depth}</dd>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <dt className="text-muted-foreground">
                      {t("audit.scopePageTypes")}
                    </dt>
                    <dd>
                      {audit.config.allowed_page_types &&
                      audit.config.allowed_page_types.length > 0
                        ? audit.config.allowed_page_types.join(", ")
                        : t("audit.scopePageTypesHtmlOnly")}
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="text-sm text-muted-foreground">
                  {t("audit.configNotAvailable")}
                </p>
              )}
            </CardContent>
          </Card>

          {/* Pages */}
          <Card>
            <CardHeader>
              <CardTitle>{t("audit.pagesTitle")}</CardTitle>
              <CardDescription>{t("audit.pagesDescription")}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              {pagesQuery.isPending ? (
                <p className="text-sm text-muted-foreground">
                  {t("common.loading")}
                </p>
              ) : pagesQuery.isError ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    {t("audit.pagesLoadError")}
                  </AlertDescription>
                </Alert>
              ) : pages.length === 0 ? (
                <div className="grid gap-2">
                  <p className="text-sm font-medium">
                    {t("audit.pagesEmpty")}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    {t("audit.pagesEmptyHint")}
                  </p>
                </div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead>
                        <tr className="border-b border-border text-left text-muted-foreground">
                          <th className="py-2 pr-2 font-medium">
                            {t("audit.pageUrl")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("audit.pageTitle")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("audit.pageHttpStatus")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("audit.pageLoadTime")}
                          </th>
                          <th className="py-2 pr-2 font-medium">
                            {t("audit.pageStatus")}
                          </th>
                          <th className="py-2 font-medium">
                            {t("audit.pageError")}
                          </th>
                        </tr>
                      </thead>
                      <tbody>
                        {pages.map((page) => (
                          <tr
                            key={page.id}
                            className="border-b border-border align-top last:border-0"
                          >
                            <td className="max-w-75 py-2 pr-2 break-all">
                              <a
                                href={page.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="text-primary underline"
                              >
                                {page.url}
                              </a>
                            </td>
                            <td className="max-w-55 py-2 pr-2 break-words">
                              {page.title ?? "—"}
                            </td>
                            <td className="py-2 pr-2">
                              {page.status_code ?? "—"}
                            </td>
                            <td className="py-2 pr-2 whitespace-nowrap">
                              {page.load_ms != null
                                ? t("audit.pageLoadTimeMs", {
                                    ms: page.load_ms,
                                  })
                                : "—"}
                            </td>
                            <td className="py-2 pr-2">
                              <AuditPageStatusBadge status={page.status} />
                            </td>
                            <td className="max-w-55 py-2 break-words text-xs">
                              {page.error ?? "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination
                    skip={pagesSkip}
                    limit={pageSize}
                    total={pagesTotal}
                    onPageChange={setPagesSkip}
                  />
                </>
              )}
            </CardContent>
          </Card>

          {/* Findings */}
          <Card>
            <CardHeader>
              <CardTitle>{t("audit.findingsTitle")}</CardTitle>
              <CardDescription>
                {t("audit.findingsDescription")}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              {findingsQuery.isPending ? (
                <p className="text-sm text-muted-foreground">
                  {t("common.loading")}
                </p>
              ) : findingsQuery.isError ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    {t("audit.findingsLoadError")}
                  </AlertDescription>
                </Alert>
              ) : findings.length === 0 ? (
                <div className="grid gap-2">
                  <p className="text-sm font-medium">
                    {t("audit.findingsEmpty")}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    {t("audit.findingsEmptyHint")}
                  </p>
                </div>
              ) : (
                <>
                  <ul className="grid gap-4">
                    {findings.map((finding) => {
                      const findingPageUrl = finding.page_id
                        ? pageUrlById.get(finding.page_id)
                        : undefined;
                      return (
                      <li
                        key={finding.id}
                        className="grid gap-1 rounded-md border border-border p-3 text-sm"
                      >
                        <p>
                          <span className="font-mono text-xs">
                            {finding.check_code}
                          </span>
                        </p>
                        <p>{finding.message}</p>
                        {findingPageUrl ? (
                          <p className="text-xs text-muted-foreground">
                            {t("audit.findingPage")}:{" "}
                            <a
                              href={findingPageUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="break-all text-primary underline"
                            >
                              {findingPageUrl}
                            </a>
                          </p>
                        ) : null}
                        {finding.evidence_id ? (
                          <p className="text-xs">
                            <a
                              href={`#evidence-${finding.evidence_id}`}
                              className="text-primary underline"
                            >
                              {t("audit.findingEvidence")}
                            </a>
                          </p>
                        ) : (
                          <p className="text-xs text-muted-foreground">
                            {t("audit.findingNoEvidence")}
                          </p>
                        )}
                      </li>
                      );
                    })}
                  </ul>
                  <Pagination
                    skip={findingsSkip}
                    limit={pageSize}
                    total={findingsTotal}
                    onPageChange={setFindingsSkip}
                  />
                </>
              )}
            </CardContent>
          </Card>

          {/* Evidence */}
          <Card>
            <CardHeader>
              <CardTitle>{t("audit.evidenceTitle")}</CardTitle>
              <CardDescription>
                {t("audit.evidenceDescription")}
              </CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              {evidenceQuery.isPending ? (
                <p className="text-sm text-muted-foreground">
                  {t("common.loading")}
                </p>
              ) : evidenceQuery.isError ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    {t("audit.evidenceLoadError")}
                  </AlertDescription>
                </Alert>
              ) : evidenceItems.length === 0 ? (
                <div className="grid gap-2">
                  <p className="text-sm font-medium">
                    {t("audit.evidenceEmpty")}
                  </p>
                  <p className="text-sm text-muted-foreground">
                    {t("audit.evidenceEmptyHint")}
                  </p>
                </div>
              ) : (
                <>
                  <ul className="grid gap-4">
                    {evidenceItems.map((item) => {
                      const evidencePageUrl = item.page_id
                        ? pageUrlById.get(item.page_id)
                        : undefined;
                      const fileName =
                        item.stored_path.split("/").pop() || item.id;
                      return (
                      <li
                        key={item.id}
                        id={`evidence-${item.id}`}
                        className="grid gap-2 rounded-md border border-border p-3 text-sm"
                      >
                        <p className="font-medium">
                          {item.kind === "screenshot"
                            ? t("audit.evidenceType.screenshot")
                            : item.kind === "html_snapshot"
                              ? t("audit.evidenceType.htmlSnapshot")
                              : t("audit.evidenceType.unknown")}
                          <span className="ml-2 font-mono text-xs font-normal text-muted-foreground">
                            {fileName}
                          </span>
                        </p>
                        {evidencePageUrl ? (
                          <p className="text-xs text-muted-foreground">
                            {t("audit.evidencePage")}:{" "}
                            <a
                              href={evidencePageUrl}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="break-all text-primary underline"
                            >
                              {evidencePageUrl}
                            </a>
                          </p>
                        ) : null}
                        {item.selector ? (
                          <p className="text-xs">
                            {t("audit.evidenceSelector")}:{" "}
                            <code className="break-all rounded bg-muted px-1 py-0.5">
                              {item.selector}
                            </code>
                          </p>
                        ) : null}
                        {item.excerpt_text ? (
                          <p className="text-xs text-muted-foreground">
                            {t("audit.evidenceExcerpt")}:{" "}
                            <span className="break-words text-foreground">
                              {item.excerpt_text}
                            </span>
                          </p>
                        ) : null}
                        {item.kind === "screenshot" ? (
                          <EvidenceImage auditId={auditId} evidence={item} />
                        ) : (
                          <EvidenceFileActions
                            auditId={auditId}
                            evidence={item}
                          />
                        )}
                      </li>
                      );
                    })}
                  </ul>
                  <Pagination
                    skip={evidenceSkip}
                    limit={pageSize}
                    total={evidenceTotal}
                    onPageChange={setEvidenceSkip}
                  />
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </div>
  );
}
