import { useState } from "react";
import { Check, Copy } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  apiErrorCode,
  apiErrorMessage,
  checkVerification,
  getVerification,
  startVerification,
} from "../../lib/api";
import { formatDateTime } from "../../lib/utils";
import type { VerificationStatus } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { WebsiteStatusBadge } from "./WebsiteStatusBadge";

/**
 * Website ownership verification (Analyst+).
 *
 * - GET .../verification shows the current record (method, status,
 *   attempts, last_error, verified_at).
 * - POST .../verification/start returns a token + instructions: a
 *   <meta name="trustcheckout-verification"> tag on the homepage,
 *   or a /.well-known/trustcheckout-verification.txt file.
 * - POST .../verification/check asks the backend to fetch the site
 *   and confirm the token.
 *
 * The token and instructions come from the API and are shown
 * verbatim (code, not UI copy). Nothing here is faked: until the
 * backend confirms it, the status stays pending.
 */
export function WebsiteVerificationPanel({
  websiteId,
}: {
  websiteId: string;
}) {
  const { t, i18n } = useTranslation();
  const queryClient = useQueryClient();
  const [copied, setCopied] = useState(false);

  const verificationQuery = useQuery({
    queryKey: ["verification", websiteId],
    queryFn: () => getVerification(websiteId),
    retry: false,
  });

  const startMutation = useMutation({
    mutationFn: () => startVerification(websiteId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["verification", websiteId],
      });
    },
  });

  const checkMutation = useMutation({
    mutationFn: () => checkVerification(websiteId),
    onSuccess: async () => {
      await queryClient.invalidateQueries({
        queryKey: ["verification", websiteId],
      });
      await queryClient.invalidateQueries({ queryKey: ["websites"] });
      await queryClient.invalidateQueries({
        queryKey: ["website", websiteId],
      });
    },
  });

  const copyToken = async (token: string) => {
    try {
      await navigator.clipboard.writeText(token);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable (non-secure context, permission):
      // the token stays visible and selectable in the panel.
      setCopied(false);
    }
  };

  const record = verificationQuery.data;
  const started = startMutation.data;
  const check = checkMutation.data;
  const neverStarted =
    verificationQuery.isError &&
    apiErrorCode(verificationQuery.error) === "not_found";

  const statusForBadge = (status: VerificationStatus) =>
    status === "verified"
      ? "verified"
      : status === "verification_failed"
        ? "verification_failed"
        : "pending_verification";

  return (
    <div className="grid gap-4">
      <h3 className="text-sm font-medium">{t("verification.title")}</h3>

      {verificationQuery.isPending ? (
        <p className="text-sm text-muted-foreground">{t("common.loading")}</p>
      ) : verificationQuery.isError && !neverStarted ? (
        <Alert variant="destructive">
          <AlertDescription>
            {t("verification.loadError")}
          </AlertDescription>
        </Alert>
      ) : record ? (
        <dl className="grid gap-2 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <dt className="text-muted-foreground">
              {t("verification.status")}
            </dt>
            <dd>
              <WebsiteStatusBadge status={statusForBadge(record.status)} />
            </dd>
          </div>
          <div className="flex flex-wrap gap-2">
            <dt className="text-muted-foreground">
              {t("verification.method")}
            </dt>
            <dd>
              {record.method === "meta_tag"
                ? t("verification.methodMetaTag")
                : t("verification.methodWellKnown")}
            </dd>
          </div>
          <div className="flex flex-wrap gap-2">
            <dt className="text-muted-foreground">
              {t("verification.attempts")}
            </dt>
            <dd>
              {t("verification.attemptsCount", { count: record.attempts })}
            </dd>
          </div>
          <div className="flex flex-wrap gap-2">
            <dt className="text-muted-foreground">
              {t("verification.lastError")}
            </dt>
            <dd>{record.last_error ?? t("verification.noError")}</dd>
          </div>
          <div className="flex flex-wrap gap-2">
            <dt className="text-muted-foreground">
              {t("verification.verifiedAt")}
            </dt>
            <dd>
              {record.verified_at
                ? formatDateTime(record.verified_at, i18n.language)
                : t("verification.never")}
            </dd>
          </div>
        </dl>
      ) : (
        <p className="text-sm text-muted-foreground">
          {t("verification.notStarted")}
        </p>
      )}

      {started ? (
        <div className="grid gap-3 rounded-lg border border-border bg-muted/50 p-4">
          <h4 className="text-sm font-medium">
            {t("verification.instructionsTitle")}
          </h4>
          <p className="text-sm text-muted-foreground">
            {t("verification.instructionsMeta")}
          </p>
          <pre className="overflow-x-auto rounded-md bg-background p-3 text-xs">
            {started.instructions.meta_tag}
          </pre>
          <p className="text-sm text-muted-foreground">
            {t("verification.instructionsWellKnown")}
          </p>
          <pre className="overflow-x-auto rounded-md bg-background p-3 text-xs">
            {started.instructions.well_known_url}
          </pre>
          <dl className="grid gap-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <dt className="text-muted-foreground">
                {t("verification.token")}
              </dt>
              <dd className="break-all font-mono text-xs">{started.token}</dd>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => copyToken(started.token)}
              >
                {copied ? (
                  <Check className="h-4 w-4" aria-hidden="true" />
                ) : (
                  <Copy className="h-4 w-4" aria-hidden="true" />
                )}
                {copied ? t("common.copied") : t("common.copy")}
              </Button>
            </div>
            <div className="flex flex-wrap gap-2">
              <dt className="text-muted-foreground">
                {t("verification.expiresAt")}
              </dt>
              <dd>
                {formatDateTime(started.expires_at, i18n.language)}
              </dd>
            </div>
          </dl>
        </div>
      ) : null}

      {checkMutation.isSuccess ? (
        <Alert>
          <AlertDescription>
            {check?.status === "verified"
              ? t("verification.checkSuccess")
              : t("verification.checkFailed")}
          </AlertDescription>
        </Alert>
      ) : null}
      {checkMutation.isError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {apiErrorMessage(checkMutation.error)}
          </AlertDescription>
        </Alert>
      ) : null}
      {startMutation.isError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {apiErrorMessage(startMutation.error)}
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          onClick={() => startMutation.mutate()}
          disabled={startMutation.isPending}
        >
          {startMutation.isPending
            ? t("verification.starting")
            : record
              ? t("verification.restart")
              : t("verification.start")}
        </Button>
        <Button
          type="button"
          variant="outline"
          onClick={() => checkMutation.mutate()}
          disabled={checkMutation.isPending}
        >
          {checkMutation.isPending
            ? t("verification.checking")
            : t("verification.check")}
        </Button>
      </div>
    </div>
  );
}
