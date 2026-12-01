import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import {
  getOrganizationOverview,
  getWebsiteOverview,
} from "../../lib/api";
import { formatDate, formatDateTime } from "../../lib/utils";
import { useOrgStore } from "../../stores/org";
import type { ActivityItem, NotAvailableModule } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { WebsiteStatusBadge } from "../websites/WebsiteStatusBadge";

/**
 * /overview — Business Overview (Phase 3).
 *
 * Shows ONLY real data from the overview API: the selected
 * website's verification state and collected-page count, the
 * organisation's website/member counts, and recent ActivityLog
 * rows. Future modules (audits, dark patterns, journeys, billing)
 * are listed as "not yet available" — the API returns them under
 * `not_available`, never as invented numbers. Datasets stopped
 * being "not available" in Phase 4: they have their own Data
 * Management page, so the overview filters that entry out even if
 * an older backend still returns it, and links to the data page.
 * When there is no data, the page says so.
 */

const ACTIVITY_LABEL_KEYS: Record<string, string> = {
  "organization.created": "overview.activity.organization_created",
  "website.created": "overview.activity.website_created",
  "website.updated": "overview.activity.website_updated",
  "website.archived": "overview.activity.website_archived",
  "website.restored": "overview.activity.website_restored",
  "website.verification_started":
    "overview.activity.website_verification_started",
  "website.verified": "overview.activity.website_verified",
  "website.verification_failed":
    "overview.activity.website_verification_failed",
};

function ActivityList({
  items,
  emptyKey,
}: {
  items: ActivityItem[];
  emptyKey: string;
}) {
  const { t, i18n } = useTranslation();
  if (items.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">{t(emptyKey)}</p>
    );
  }
  return (
    <ul className="divide-y divide-border">
      {items.map((item) => (
        <li key={item.id} className="flex flex-wrap items-baseline gap-2 py-2">
          <span className="text-sm font-medium">
            {t(ACTIVITY_LABEL_KEYS[item.action] ?? "overview.activity.unknown", {
              defaultValue: item.action,
            })}
          </span>
          {item.actor_email ? (
            <span className="truncate text-xs text-muted-foreground">
              {item.actor_email}
            </span>
          ) : null}
          <span className="ml-auto text-xs text-muted-foreground">
            {formatDateTime(item.created_at, i18n.language)}
          </span>
        </li>
      ))}
    </ul>
  );
}

/**
 * "Not yet available" modules. Phase 4 removed `datasets` from
 * this map: datasets are available on the Data Management page.
 * The rendered list also filters the value out defensively, in
 * case an older backend still returns it in `not_available`.
 */
const NOT_AVAILABLE_KEYS: Record<
  Exclude<NotAvailableModule, "datasets">,
  string
> = {
  audits: "overview.notAvailable.audits",
  dark_patterns: "overview.notAvailable.dark_patterns",
  journeys: "overview.notAvailable.journeys",
  billing: "overview.notAvailable.billing",
};

export function OverviewPage() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const currentOrgId = useOrgStore((s) => s.currentOrgId);
  const currentWebsiteId = useOrgStore((s) => s.currentWebsiteId);

  const orgOverviewQuery = useQuery({
    queryKey: ["overview", "organization", currentOrgId],
    queryFn: () => getOrganizationOverview(currentOrgId as string),
    enabled: Boolean(currentOrgId),
  });

  const websiteOverviewQuery = useQuery({
    queryKey: ["overview", "website", currentWebsiteId],
    queryFn: () => getWebsiteOverview(currentWebsiteId as string),
    enabled: Boolean(currentWebsiteId),
  });

  const orgOverview = orgOverviewQuery.data;
  const websiteOverview = websiteOverviewQuery.data;

  const websiteCounts = orgOverview
    ? [
        { labelKey: "dashboard.countsTotal", value: orgOverview.websites.total },
        {
          labelKey: "dashboard.countsVerified",
          value: orgOverview.websites.verified,
        },
        {
          labelKey: "dashboard.countsPending",
          value: orgOverview.websites.pending_verification,
        },
        {
          labelKey: "dashboard.countsFailed",
          value: orgOverview.websites.verification_failed,
        },
        {
          labelKey: "dashboard.countsArchived",
          value: orgOverview.websites.archived,
        },
      ]
    : [];

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("overview.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("overview.subtitle")}
        </p>
      </div>

      {(orgOverviewQuery.isError || websiteOverviewQuery.isError) && (
        <Alert variant="destructive">
          <AlertDescription>{t("overview.loadError")}</AlertDescription>
        </Alert>
      )}

      {/* Organisation counts + activity */}
      <Card>
        <CardHeader>
          <CardTitle>{t("overview.orgTitle")}</CardTitle>
          <CardDescription>
            {orgOverview?.organization_name ??
              t("dashboard.noOrganizationSelected")}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {!currentOrgId ? (
            <div className="grid gap-2">
              <p className="text-sm text-muted-foreground">
                {t("overview.noOrganization")}
              </p>
              <div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => navigate({ to: "/organizations" })}
                >
                  {t("overview.goToOrganizations")}
                </Button>
              </div>
            </div>
          ) : orgOverviewQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("overview.loading")}
            </p>
          ) : orgOverview ? (
            <>
              <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                {websiteCounts.map((item) => (
                  <div
                    key={item.labelKey}
                    className="rounded-lg border border-border bg-muted/50 p-3"
                  >
                    <dt className="text-xs text-muted-foreground">
                      {t(item.labelKey)}
                    </dt>
                    <dd className="mt-1 text-2xl font-bold">{item.value}</dd>
                  </div>
                ))}
              </dl>
              <p className="text-sm text-muted-foreground">
                {t("overview.membersCount", {
                  count: orgOverview.members_total,
                })}
              </p>
              <div>
                <h3 className="text-sm font-medium">
                  {t("overview.activityTitle")}
                </h3>
                <ActivityList
                  items={orgOverview.recent_activity}
                  emptyKey="overview.activityEmpty"
                />
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>

      {/* Website-scoped overview */}
      <Card>
        <CardHeader>
          <CardTitle>{t("overview.websiteTitle")}</CardTitle>
          <CardDescription>
            {websiteOverview?.website.name ??
              t("overview.noWebsiteSelected")}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {!currentWebsiteId ? (
            <div className="grid gap-2">
              <p className="text-sm text-muted-foreground">
                {t("overview.noWebsiteHint")}
              </p>
              <div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => navigate({ to: "/websites" })}
                >
                  {t("overview.goToWebsites")}
                </Button>
              </div>
            </div>
          ) : websiteOverviewQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("overview.loading")}
            </p>
          ) : websiteOverview ? (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">
                    {websiteOverview.website.name}
                  </p>
                  <p className="truncate text-sm text-muted-foreground">
                    {websiteOverview.website.url}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {t("websites.domain")}: {websiteOverview.website.domain}
                    {" · "}
                    {t("websites.createdAt", {
                      date: formatDate(
                        websiteOverview.website.created_at,
                        i18n.language,
                      ),
                    })}
                  </p>
                </div>
                <WebsiteStatusBadge status={websiteOverview.website.status} />
              </div>

              <div>
                <h3 className="text-sm font-medium">
                  {t("overview.verificationTitle")}
                </h3>
                {websiteOverview.verification ? (
                  <dl className="mt-2 grid gap-1 text-sm">
                    <div className="flex gap-2">
                      <dt className="text-muted-foreground">
                        {t("verification.status")}:
                      </dt>
                      <dd>
                        {t(
                          `websites.status${websiteOverview.verification.status === "verified" ? "Verified" : websiteOverview.verification.status === "verification_failed" ? "Failed" : "Pending"}`,
                        )}
                      </dd>
                    </div>
                    <div className="flex gap-2">
                      <dt className="text-muted-foreground">
                        {t("verification.method")}:
                      </dt>
                      <dd>
                        {websiteOverview.verification.method === "meta_tag"
                          ? t("verification.methodMetaTag")
                          : t("verification.methodWellKnown")}
                      </dd>
                    </div>
                    <div className="flex gap-2">
                      <dt className="text-muted-foreground">
                        {t("verification.attempts")}:
                      </dt>
                      <dd>
                        {t("verification.attemptsCount", {
                          count: websiteOverview.verification.attempts,
                        })}
                      </dd>
                    </div>
                    {websiteOverview.verification.verified_at ? (
                      <div className="flex gap-2">
                        <dt className="text-muted-foreground">
                          {t("verification.verifiedAt")}:
                        </dt>
                        <dd>
                          {formatDateTime(
                            websiteOverview.verification.verified_at,
                            i18n.language,
                          )}
                        </dd>
                      </div>
                    ) : null}
                    {websiteOverview.verification.last_error ? (
                      <div className="flex gap-2">
                        <dt className="text-muted-foreground">
                          {t("verification.lastError")}:
                        </dt>
                        <dd>{websiteOverview.verification.last_error}</dd>
                      </div>
                    ) : null}
                  </dl>
                ) : (
                  <p className="mt-1 text-sm text-muted-foreground">
                    {t("verification.notStarted")}
                  </p>
                )}
              </div>

              <div>
                <h3 className="text-sm font-medium">
                  {t("overview.pagesTitle")}
                </h3>
                {websiteOverview.pages_count === 0 ? (
                  <p className="mt-1 text-sm text-muted-foreground">
                    {t("overview.pagesEmpty")}
                  </p>
                ) : (
                  <p className="mt-1 text-sm">
                    {t("overview.pagesCount", {
                      count: websiteOverview.pages_count,
                    })}
                  </p>
                )}
              </div>

              <div>
                <h3 className="text-sm font-medium">
                  {t("overview.activityTitle")}
                </h3>
                <ActivityList
                  items={websiteOverview.recent_activity}
                  emptyKey="overview.activityEmpty"
                />
              </div>

              <div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() =>
                    navigate({
                      to: "/websites/$websiteId/data",
                      params: { websiteId: websiteOverview.website.id },
                    })
                  }
                >
                  {t("overview.goToData")}
                </Button>
              </div>
            </>
          ) : null}
        </CardContent>
      </Card>

      {/* Honest "not yet available" — never fake numbers */}
      {websiteOverview || orgOverview ? (
        <Card>
          <CardHeader>
            <CardTitle>{t("overview.comingSoonTitle")}</CardTitle>
            <CardDescription>
              {t("overview.comingSoonNote")}
            </CardDescription>
          </CardHeader>
          <CardContent>
            <ul className="grid gap-2 text-sm text-muted-foreground">
              {(
                websiteOverview?.not_available ??
                orgOverview?.not_available ??
                []
              )
                .filter(
                  (module): module is Exclude<NotAvailableModule, "datasets"> =>
                    module !== "datasets",
                )
                .map((module) => (
                  <li key={module}>• {t(NOT_AVAILABLE_KEYS[module])}</li>
                ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
