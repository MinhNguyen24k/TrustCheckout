import { useTranslation } from "react-i18next";
import type { ImportQuality } from "../../types";

/**
 * Quality report summary (Phase 4): real counts from the backend
 * validation — total / valid / invalid rows, missing values per
 * field, duplicate event ids and out-of-order events. Renders
 * nothing invented: a null quality shows the "not available yet"
 * note instead of zeros.
 */

const CANONICAL_LABEL_KEYS: Record<string, string> = {
  event_id: "data.canonical.event_id",
  case_id: "data.canonical.case_id",
  activity: "data.canonical.activity",
  timestamp: "data.canonical.timestamp",
  page_url: "data.canonical.page_url",
  resource: "data.canonical.resource",
  attributes: "data.canonical.attributes",
};

export function QualitySummary({
  quality,
}: {
  quality: ImportQuality | null | undefined;
}) {
  const { t } = useTranslation();
  if (!quality) {
    return (
      <p className="text-sm text-muted-foreground">
        {t("data.qualityNotAvailable")}
      </p>
    );
  }
  const missingEntries = Object.entries(quality.missing_by_field ?? {});
  return (
    <div className="grid gap-4">
      <dl className="grid grid-cols-3 gap-3">
        <div className="rounded-lg border border-border bg-muted/50 p-3">
          <dt className="text-xs text-muted-foreground">
            {t("data.qualityTotalRows")}
          </dt>
          <dd className="mt-1 text-2xl font-bold">{quality.total_rows}</dd>
        </div>
        <div className="rounded-lg border border-border bg-muted/50 p-3">
          <dt className="text-xs text-muted-foreground">
            {t("data.qualityValidRows")}
          </dt>
          <dd className="mt-1 text-2xl font-bold">{quality.valid_rows}</dd>
        </div>
        <div className="rounded-lg border border-border bg-muted/50 p-3">
          <dt className="text-xs text-muted-foreground">
            {t("data.qualityInvalidRows")}
          </dt>
          <dd className="mt-1 text-2xl font-bold">{quality.invalid_rows}</dd>
        </div>
      </dl>
      <dl className="grid gap-1 text-sm">
        <div className="flex gap-2">
          <dt className="text-muted-foreground">
            {t("data.qualityDuplicates")}:
          </dt>
          <dd>{quality.duplicate_event_ids}</dd>
        </div>
        <div className="flex gap-2">
          <dt className="text-muted-foreground">
            {t("data.qualityOutOfOrder")}:
          </dt>
          <dd>{quality.out_of_order_events}</dd>
        </div>
      </dl>
      {missingEntries.length > 0 ? (
        <div>
          <h4 className="text-sm font-medium">
            {t("data.qualityMissingByField")}
          </h4>
          <ul className="mt-1 grid gap-1 text-sm text-muted-foreground">
            {missingEntries.map(([field, count]) => (
              <li key={field}>
                {t(CANONICAL_LABEL_KEYS[field] ?? "data.canonical.unknown", {
                  defaultValue: field,
                })}
                {": "}
                {t("data.qualityMissingCount", { count })}
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("data.qualityNoMissing")}
        </p>
      )}
    </div>
  );
}
