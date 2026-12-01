import { useTranslation } from "react-i18next";
import { Button } from "../../components/ui/Button";

/**
 * Minimal prev/next pagination for Phase 4 lists (skip/limit API).
 * Shows "1–20 / 57" style page info; buttons disable at the ends.
 * No page-number links — the lists are short and newest-first.
 */

export function Pagination({
  skip,
  limit,
  total,
  onPageChange,
}: {
  skip: number;
  limit: number;
  total: number;
  onPageChange: (nextSkip: number) => void;
}) {
  const { t } = useTranslation();
  if (total === 0) return null;
  const from = skip + 1;
  const to = Math.min(skip + limit, total);
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p className="text-xs text-muted-foreground">
        {t("data.pageInfo", { from, to, total })}
      </p>
      <div className="ml-auto flex gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={skip === 0}
          onClick={() => onPageChange(Math.max(0, skip - limit))}
        >
          {t("data.paginationPrev")}
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={skip + limit >= total}
          onClick={() => onPageChange(skip + limit)}
        >
          {t("data.paginationNext")}
        </Button>
      </div>
    </div>
  );
}
