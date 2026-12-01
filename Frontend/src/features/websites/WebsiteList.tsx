import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { getWebsite, listOrganizations, listWebsites } from "../../lib/api";
import { useOrgStore } from "../../stores/org";
import { formatDate } from "../../lib/utils";
import type { WebsiteStatus } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { WebsiteCreateForm } from "./WebsiteCreateForm";
import { WebsiteEditForm } from "./WebsiteEditForm";
import { WebsiteStatusBadge } from "./WebsiteStatusBadge";
import { ArchiveButton, RestoreButton } from "./WebsiteActions";
import { WebsiteVerificationPanel } from "./WebsiteVerificationPanel";

const STATUS_FILTERS: Array<"" | WebsiteStatus> = [
  "",
  "pending_verification",
  "verified",
  "verification_failed",
  "archived",
];

/**
 * /websites — websites of the current organisation
 * (GET /api/v1/organizations/{org_id}/websites?status=).
 * Selecting a website shows its detail below: edit form,
 * archive/restore and the verification panel.
 */
export function WebsiteList() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const currentOrgId = useOrgStore((s) => s.currentOrgId);
  const currentWebsiteId = useOrgStore((s) => s.currentWebsiteId);
  const setCurrentWebsiteId = useOrgStore((s) => s.setCurrentWebsiteId);
  const [statusFilter, setStatusFilter] = useState<"" | WebsiteStatus>("");
  const [showCreateForm, setShowCreateForm] = useState(false);

  const organizationsQuery = useQuery({
    queryKey: ["organizations"],
    queryFn: () => listOrganizations(),
  });

  const websitesQuery = useQuery({
    queryKey: ["websites", currentOrgId, statusFilter],
    queryFn: () =>
      listWebsites(currentOrgId as string, {
        status: statusFilter || undefined,
      }),
    enabled: Boolean(currentOrgId),
  });

  const websiteQuery = useQuery({
    queryKey: ["website", currentWebsiteId],
    queryFn: () => getWebsite(currentWebsiteId as string),
    enabled: Boolean(currentWebsiteId),
  });

  const organizations = organizationsQuery.data?.items ?? [];
  const websites = websitesQuery.data?.items ?? [];
  const website = websiteQuery.data;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("websites.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("websites.subtitle")}
        </p>
      </div>

      {organizations.length === 0 && !organizationsQuery.isPending ? (
        <Card>
          <CardContent className="grid gap-3 pt-6">
            <p className="text-sm font-medium">
              {t("websites.noOrganization")}
            </p>
            <div>
              <Button
                type="button"
                variant="outline"
                onClick={() => navigate({ to: "/organizations" })}
              >
                {t("websites.goToOrganizations")}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {currentOrgId ? (
        <Card>
          <CardHeader>
            <CardTitle>{t("websites.listTitle")}</CardTitle>
            <CardDescription>
              <label className="mt-2 flex items-center gap-2 text-sm">
                {t("websites.statusFilter")}
                <select
                  value={statusFilter}
                  onChange={(event) =>
                    setStatusFilter(event.target.value as "" | WebsiteStatus)
                  }
                  aria-label={t("websites.statusFilter")}
                  className="h-9 rounded-md border border-input bg-background px-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring"
                >
                  {STATUS_FILTERS.map((status) => (
                    <option key={status || "all"} value={status}>
                      {status === ""
                        ? t("websites.statusFilterAll")
                        : status === "pending_verification"
                          ? t("websites.statusPending")
                          : status === "verified"
                            ? t("websites.statusVerified")
                            : status === "verification_failed"
                              ? t("websites.statusFailed")
                              : t("websites.statusArchived")}
                    </option>
                  ))}
                </select>
              </label>
            </CardDescription>
          </CardHeader>
          <CardContent className="grid gap-4">
            {websitesQuery.isPending ? (
              <p className="text-sm text-muted-foreground">
                {t("websites.loading")}
              </p>
            ) : websitesQuery.isError ? (
              <Alert variant="destructive">
                <AlertDescription>{t("websites.loadError")}</AlertDescription>
              </Alert>
            ) : websites.length === 0 ? (
              <div className="grid gap-2">
                <p className="text-sm font-medium">{t("websites.empty")}</p>
                <p className="text-sm text-muted-foreground">
                  {t("websites.emptyHint")}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-border">
                {websites.map((item) => {
                  const isCurrent = item.id === currentWebsiteId;
                  return (
                    <li
                      key={item.id}
                      className="flex flex-wrap items-center gap-3 py-3"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">
                          {item.name}
                        </p>
                        <p className="truncate text-sm text-muted-foreground">
                          {item.url}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {t("websites.createdAt", {
                            date: formatDate(item.created_at, i18n.language),
                          })}
                        </p>
                      </div>
                      <WebsiteStatusBadge status={item.status} />
                      {isCurrent ? (
                        <span className="rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">
                          {t("websites.selected")}
                        </span>
                      ) : (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => setCurrentWebsiteId(item.id)}
                        >
                          {t("websites.select")}
                        </Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}

            {showCreateForm ? (
              <div className="border-t border-border pt-4">
                <h3 className="mb-4 text-sm font-medium">
                  {t("websites.createTitle")}
                </h3>
                <WebsiteCreateForm
                  orgId={currentOrgId}
                  onCreated={() => setShowCreateForm(false)}
                />
              </div>
            ) : (
              <div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setShowCreateForm(true)}
                >
                  {t("websites.showCreateForm")}
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      ) : null}

      {currentWebsiteId ? (
        <Card>
          <CardHeader>
            <CardTitle>{t("websites.details")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-6">
            {websiteQuery.isPending ? (
              <p className="text-sm text-muted-foreground">
                {t("common.loading")}
              </p>
            ) : websiteQuery.isError || !website ? (
              <Alert variant="destructive">
                <AlertDescription>
                  {t("websites.detailLoadError")}
                </AlertDescription>
              </Alert>
            ) : (
              <>
                <dl className="grid gap-2 text-sm">
                  <div className="flex flex-wrap gap-2">
                    <dt className="text-muted-foreground">{t("websites.url")}</dt>
                    <dd className="break-all">{website.url}</dd>
                  </div>
                  {website.domain ? (
                    <div className="flex flex-wrap gap-2">
                      <dt className="text-muted-foreground">
                        {t("websites.domain")}
                      </dt>
                      <dd>{website.domain}</dd>
                    </div>
                  ) : null}
                  <div className="flex flex-wrap items-center gap-2">
                    <dt className="text-muted-foreground">
                      {t("verification.status")}
                    </dt>
                    <dd>
                      <WebsiteStatusBadge status={website.status} />
                    </dd>
                  </div>
                </dl>

                <div className="border-t border-border pt-6">
                  <h3 className="mb-4 text-sm font-medium">
                    {t("websites.editTitle")}
                  </h3>
                  <WebsiteEditForm website={website} />
                </div>

                <div className="flex flex-wrap gap-2 border-t border-border pt-6">
                  {website.status === "archived" ? (
                    <RestoreButton websiteId={website.id} />
                  ) : (
                    <ArchiveButton websiteId={website.id} />
                  )}
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() =>
                      navigate({
                        to: "/websites/$websiteId/data",
                        params: { websiteId: website.id },
                      })
                    }
                  >
                    {t("websites.goToData")}
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() =>
                      navigate({
                        to: "/websites/$websiteId/audits",
                        params: { websiteId: website.id },
                      })
                    }
                  >
                    {t("websites.goToAudits")}
                  </Button>
                </div>

                {website.status !== "archived" ? (
                  <div className="border-t border-border pt-6">
                    <WebsiteVerificationPanel websiteId={website.id} />
                  </div>
                ) : null}
              </>
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
