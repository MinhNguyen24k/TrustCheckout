import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { listOrganizations } from "../../lib/api";
import { useOrgStore } from "../../stores/org";
import { formatDate } from "../../lib/utils";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { MembersList } from "./MembersList";
import { OrganizationCreateForm } from "./OrganizationCreateForm";

/**
 * /organizations — the user's real organisations (GET
 * /api/v1/organizations) plus member management for the current one.
 * No demo data: an empty list is an honest empty state.
 */
export function OrganizationList() {
  const { t, i18n } = useTranslation();
  const currentOrgId = useOrgStore((s) => s.currentOrgId);
  const setCurrentOrgId = useOrgStore((s) => s.setCurrentOrgId);
  const [showCreateForm, setShowCreateForm] = useState(false);

  const organizationsQuery = useQuery({
    queryKey: ["organizations"],
    queryFn: () => listOrganizations(),
  });

  const organizations = organizationsQuery.data?.items ?? [];

  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-2xl font-bold">{t("organizations.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          {t("organizations.subtitle")}
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>{t("organizations.listTitle")}</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          {organizationsQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("organizations.loading")}
            </p>
          ) : organizationsQuery.isError ? (
            <Alert variant="destructive">
              <AlertDescription>
                {t("organizations.loadError")}
              </AlertDescription>
            </Alert>
          ) : organizations.length === 0 ? (
            <div className="grid gap-2">
              <p className="text-sm font-medium">
                {t("organizations.empty")}
              </p>
              <p className="text-sm text-muted-foreground">
                {t("organizations.emptyHint")}
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-border">
              {organizations.map((org) => {
                const isCurrent = org.id === currentOrgId;
                return (
                  <li
                    key={org.id}
                    className="flex flex-wrap items-center gap-3 py-3"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium">{org.name}</p>
                      <p className="text-xs text-muted-foreground">
                        {t("organizations.createdAt", {
                          date: formatDate(org.created_at, i18n.language),
                        })}
                      </p>
                    </div>
                    {isCurrent ? (
                      <span className="rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">
                        {t("organizations.current")}
                      </span>
                    ) : (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => setCurrentOrgId(org.id)}
                      >
                        {t("organizations.select")}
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
                {t("organizations.createTitle")}
              </h3>
              <OrganizationCreateForm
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
                {t("organizations.showCreateForm")}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {currentOrgId ? (
        <MembersList orgId={currentOrgId} />
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("organizations.noOrganizationSelected")}
        </p>
      )}
    </div>
  );
}
