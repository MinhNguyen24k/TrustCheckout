import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { listOrganizations } from "../../lib/api";
import { useOrgStore } from "../../stores/org";

/**
 * Organisation switcher for the layout header.
 * A native <select> over the user's real organisations; changing it
 * updates the current org (persisted in localStorage) and clears the
 * current website, because a website belongs to one organisation.
 */
export function OrganizationSwitcher() {
  const { t } = useTranslation();
  const currentOrgId = useOrgStore((s) => s.currentOrgId);
  const setCurrentOrgId = useOrgStore((s) => s.setCurrentOrgId);

  const { data, isPending, isError } = useQuery({
    queryKey: ["organizations"],
    queryFn: () => listOrganizations(),
  });

  if (isPending) {
    return (
      <span className="text-sm text-muted-foreground">
        {t("dashboard.loadingOrganizations")}
      </span>
    );
  }

  if (isError || !data || data.items.length === 0) {
    return (
      <span className="text-sm text-muted-foreground">
        {t("layout.noOrganization")}
      </span>
    );
  }

  return (
    <select
      value={currentOrgId ?? ""}
      onChange={(event) => setCurrentOrgId(event.target.value || null)}
      aria-label={t("layout.currentOrganization")}
      title={t("layout.currentOrganization")}
      className="h-9 max-w-55 rounded-md border border-input bg-background px-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring"
    >
      {data.items.map((org) => (
        <option key={org.id} value={org.id}>
          {org.name}
        </option>
      ))}
    </select>
  );
}
