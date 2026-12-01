import { useTranslation } from "react-i18next";
import { cn } from "../../lib/utils";
import type { WebsiteStatus } from "../../types";

/**
 * Status badge for a website. Colours are explicit in both themes
 * (emerald / amber / red / zinc with dark: variants) so the badge
 * stays readable in light and dark mode.
 */
const statusClasses: Record<WebsiteStatus, string> = {
  verified:
    "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
  pending_verification:
    "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300",
  verification_failed:
    "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
  archived: "bg-muted text-muted-foreground",
};

export function WebsiteStatusBadge({ status }: { status: WebsiteStatus }) {
  const { t } = useTranslation();
  const labelKey: Record<WebsiteStatus, string> = {
    verified: "websites.statusVerified",
    pending_verification: "websites.statusPending",
    verification_failed: "websites.statusFailed",
    archived: "websites.statusArchived",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-2 py-1 text-xs font-medium",
        statusClasses[status],
      )}
    >
      {t(labelKey[status])}
    </span>
  );
}
