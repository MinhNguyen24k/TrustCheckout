import { useTranslation } from "react-i18next";
import { cn } from "../../lib/utils";
import type { DatasetStatus, ImportJobStatus } from "../../types";

/**
 * Status badges for Phase 4 import jobs and datasets.
 * Theme-aware: muted background + foreground text in both themes,
 * same pattern as WebsiteStatusBadge.
 */

const JOB_STATUS_KEY: Record<ImportJobStatus, string> = {
  uploaded: "data.jobStatus.uploaded",
  mapping: "data.jobStatus.mapping",
  validating: "data.jobStatus.validating",
  validated: "data.jobStatus.validated",
  running: "data.jobStatus.running",
  completed: "data.jobStatus.completed",
  failed: "data.jobStatus.failed",
};

const DATASET_STATUS_KEY: Record<DatasetStatus, string> = {
  draft: "data.datasetStatus.draft",
  ready: "data.datasetStatus.ready",
  archived: "data.datasetStatus.archived",
};

export function ImportJobStatusBadge({ status }: { status: ImportJobStatus }) {
  const { t } = useTranslation();
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md px-2 py-1 text-xs font-medium",
        status === "completed" &&
          "bg-primary text-primary-foreground",
        status === "failed" &&
          "bg-destructive/10 text-destructive dark:bg-destructive/20",
        (status === "running" || status === "validating") &&
          "bg-accent text-accent-foreground",
        status === "validated" &&
          "bg-primary text-primary-foreground",
        (status === "uploaded" || status === "mapping") &&
          "bg-muted text-muted-foreground",
      )}
    >
      {t(JOB_STATUS_KEY[status])}
    </span>
  );
}

export function DatasetStatusBadge({ status }: { status: DatasetStatus }) {
  const { t } = useTranslation();
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md px-2 py-1 text-xs font-medium",
        status === "ready" && "bg-primary text-primary-foreground",
        status === "archived" && "bg-muted text-muted-foreground",
        status === "draft" && "bg-accent text-accent-foreground",
      )}
    >
      {t(DATASET_STATUS_KEY[status])}
    </span>
  );
}
