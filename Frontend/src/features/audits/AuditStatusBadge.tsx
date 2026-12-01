import { useTranslation } from "react-i18next";
import { cn } from "../../lib/utils";
import type { AuditPageStatus, AuditStatus } from "../../types";

/**
 * Status badges for Phase 5 audits and crawled pages.
 * Theme-aware: explicit light/dark colours, same pattern as
 * WebsiteStatusBadge and the Phase 4 StatusBadges.
 */

const AUDIT_STATUS_KEY: Record<AuditStatus, string> = {
  queued: "audit.status.queued",
  running: "audit.status.running",
  completed: "audit.status.completed",
  partially_succeeded: "audit.status.partiallySucceeded",
  failed: "audit.status.failed",
  cancelled: "audit.status.cancelled",
};

const AUDIT_STATUS_CLASSES: Record<AuditStatus, string> = {
  queued: "bg-muted text-muted-foreground",
  running: "bg-accent text-accent-foreground",
  completed: "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
  partially_succeeded:
    "bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-300",
  failed: "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
  cancelled: "bg-muted text-muted-foreground",
};

export function AuditStatusBadge({ status }: { status: AuditStatus }) {
  const { t } = useTranslation();
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md px-2 py-1 text-xs font-medium",
        AUDIT_STATUS_CLASSES[status],
      )}
    >
      {t(AUDIT_STATUS_KEY[status])}
    </span>
  );
}

const PAGE_STATUS_KEY: Record<AuditPageStatus, string> = {
  collected: "audit.pageCollectionStatus.collected",
  failed: "audit.pageCollectionStatus.failed",
  pending: "audit.pageCollectionStatus.pending",
};

const PAGE_STATUS_CLASSES: Record<AuditPageStatus, string> = {
  collected:
    "bg-emerald-100 text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300",
  failed: "bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-300",
  pending: "bg-muted text-muted-foreground",
};

export function AuditPageStatusBadge({
  status,
}: {
  status: AuditPageStatus;
}) {
  const { t } = useTranslation();
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md px-2 py-1 text-xs font-medium",
        PAGE_STATUS_CLASSES[status],
      )}
    >
      {t(PAGE_STATUS_KEY[status])}
    </span>
  );
}
