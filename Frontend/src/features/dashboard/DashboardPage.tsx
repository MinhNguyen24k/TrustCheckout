import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { listOrganizations, listWebsites } from "../../lib/api";
import { useAuthStore } from "../../stores/auth";
import { useOrgStore } from "../../stores/org";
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
 * / — the dashboard. It shows ONLY real data from the API:
 * the user's organisations, the websites of the current
 * organisation, and verification status counts computed from that
 * list. No KPIs, no charts, no invented numbers — when there is no
 * data, the page says so.
 */
export function DashboardPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const currentOrgId = useOrgStore((s) => s.currentOrgId);
  const ensureOrgSelected = useOrgStore((s) => s.ensureOrgSelected);

  const organizationsQuery = useQuery({
    queryKey: ["organizations"],
    queryFn: () => listOrganizations(),
  });

  const organizations = organizationsQuery.data?.items ?? [];

  // Default to the first organisation when nothing is selected.
  useEffect(() => {
    if (organizationsQuery.data) {
      ensureOrgSelected(organizationsQuery.data.items);
    }
  }, [organizationsQuery.data, ensureOrgSelected]);

  const websitesQuery = useQuery({
    queryKey: ["websites", currentOrgId],
    queryFn: () => listWebsites(currentOrgId as string),
    enabled: Boolean(currentOrgId),
  });

  const websites = websitesQuery.data?.items ?? [];
  const countItems = [
    { labelKey: "dashboard.countsTotal", value: websites.length },
    {
      labelKey: "dashboard.countsVerified",
      value: websites.filter((w) => w.status === "verified").length,
    },
    {
      labelKey: "dashboard.countsPending",
      value: websites.filter((w) => w.status === "pending_verification")
        .length,
    },
    {
      labelKey: "dashboard.countsFailed",
      value: websites.filter((w) => w.status === "verification_failed")
        .length,
    },
    {
      labelKey: "dashboard.countsArchived",
      value: websites.filter((w) => w.status === "archived").length,
    },
  ] as const;

  const displayName = user?.full_name?.trim() ? user.full_name : null;

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("dashboard.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {displayName
            ? t("dashboard.greeting", { name: displayName })
            : t("dashboard.greetingNoName")}
        </p>
      </div>

      {user && !user.is_email_verified ? (
        <Alert>
          <AlertDescription>
            {t("dashboard.emailNotVerified")}{" "}
            <Link
              to="/verify-email"
              className="font-medium text-foreground underline"
            >
              {t("dashboard.verifyNow")}
            </Link>
          </AlertDescription>
        </Alert>
      ) : null}

      {(organizationsQuery.isError || websitesQuery.isError) && (
        <Alert variant="destructive">
          <AlertDescription>{t("dashboard.loadError")}</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader>
          <CardTitle>{t("dashboard.organizationsTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          {organizationsQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("dashboard.loadingOrganizations")}
            </p>
          ) : organizations.length === 0 ? (
            <div className="grid gap-2">
              <p className="text-sm text-muted-foreground">
                {t("dashboard.organizationsEmpty")}
              </p>
              <div>
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => navigate({ to: "/organizations" })}
                >
                  {t("dashboard.createOrganization")}
                </Button>
              </div>
            </div>
          ) : (
            <ul className="divide-y divide-border">
              {organizations.map((org) => (
                <li key={org.id} className="flex items-center gap-3 py-3">
                  <span className="min-w-0 flex-1 truncate text-sm font-medium">
                    {org.name}
                  </span>
                  {org.id === currentOrgId ? (
                    <span className="rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">
                      {t("organizations.current")}
                    </span>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <div>
            <Button
              type="button"
              variant="outline"
              onClick={() => navigate({ to: "/organizations" })}
            >
              {t("dashboard.manageOrganizations")}
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("dashboard.websitesTitle")}</CardTitle>
          <CardDescription>
            {currentOrgId
              ? organizations.find((o) => o.id === currentOrgId)?.name ?? ""
              : t("dashboard.noOrganizationSelected")}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {currentOrgId ? (
            websitesQuery.isPending ? (
              <p className="text-sm text-muted-foreground">
                {t("dashboard.loadingWebsites")}
              </p>
            ) : websites.length === 0 ? (
              <div className="grid gap-2">
                <p className="text-sm text-muted-foreground">
                  {t("dashboard.websitesEmpty")}
                </p>
                <div>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => navigate({ to: "/websites" })}
                  >
                    {t("dashboard.addWebsite")}
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
                  {countItems.map((item) => (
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
                <ul className="divide-y divide-border">
                  {websites.map((website) => (
                    <li
                      key={website.id}
                      className="flex flex-wrap items-center gap-3 py-3"
                    >
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">
                          {website.name}
                        </p>
                        <p className="truncate text-sm text-muted-foreground">
                          {website.url}
                        </p>
                      </div>
                      <WebsiteStatusBadge status={website.status} />
                    </li>
                  ))}
                </ul>
              </>
            )
          ) : (
            <p className="text-sm text-muted-foreground">
              {t("dashboard.noOrganizationSelected")}
            </p>
          )}
          <div>
            <Button
              type="button"
              variant="outline"
              onClick={() => navigate({ to: "/websites" })}
            >
              {t("dashboard.manageWebsites")}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
