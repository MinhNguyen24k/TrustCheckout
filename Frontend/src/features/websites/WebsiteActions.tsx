import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  archiveWebsite,
  restoreWebsite,
} from "../../lib/api";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";

/**
 * Archive / restore buttons for a website.
 * Archive: POST .../archive (Analyst+). Restore: POST .../restore —
 * the website returns to pending_verification and must re-verify.
 */
export function ArchiveButton({
  websiteId,
  disabled,
}: {
  websiteId: string;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: () => archiveWebsite(websiteId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["websites"] });
      await queryClient.invalidateQueries({
        queryKey: ["website", websiteId],
      });
    },
  });

  return (
    <div className="grid gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={disabled || mutation.isPending}
        onClick={() => {
          if (window.confirm(t("websites.archiveConfirm"))) {
            mutation.mutate();
          }
        }}
      >
        {mutation.isPending ? t("common.loading") : t("common.archive")}
      </Button>
      {mutation.isError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {apiErrorMessage(mutation.error)}
          </AlertDescription>
        </Alert>
      ) : null}
      {mutation.isSuccess ? (
        <Alert>
          <AlertDescription>{t("websites.archiveSuccess")}</AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}

export function RestoreButton({
  websiteId,
  disabled,
}: {
  websiteId: string;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: () => restoreWebsite(websiteId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["websites"] });
      await queryClient.invalidateQueries({
        queryKey: ["website", websiteId],
      });
    },
  });

  return (
    <div className="grid gap-2">
      <Button
        type="button"
        variant="outline"
        size="sm"
        disabled={disabled || mutation.isPending}
        onClick={() => {
          if (window.confirm(t("websites.restoreConfirm"))) {
            mutation.mutate();
          }
        }}
      >
        {mutation.isPending ? t("common.loading") : t("common.restore")}
      </Button>
      {mutation.isError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {apiErrorMessage(mutation.error)}
          </AlertDescription>
        </Alert>
      ) : null}
      {mutation.isSuccess ? (
        <Alert>
          <AlertDescription>{t("websites.restoreSuccess")}</AlertDescription>
        </Alert>
      ) : null}
    </div>
  );
}
