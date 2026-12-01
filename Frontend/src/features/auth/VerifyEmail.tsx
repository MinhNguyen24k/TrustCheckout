import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { zodResolver } from "../../lib/form";
import {
  apiErrorMessage,
  resendVerification,
  verifyEmail,
} from "../../lib/api";
import { Alert, AlertDescription, AlertTitle } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";

/**
 * GET /api/v1/auth/verify-email?token=… (token read from the URL).
 * Shows success / failure honestly from the API response, plus a
 * resend form (POST /api/v1/auth/resend-verification) when the
 * token is missing, expired or invalid.
 */
export function VerifyEmail() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const token = new URLSearchParams(window.location.search).get("token");

  const verificationQuery = useQuery({
    queryKey: ["verify-email", token],
    queryFn: () => verifyEmail(token as string),
    enabled: Boolean(token),
    retry: false,
    staleTime: Infinity,
  });

  const resendSchema = z.object({
    email: z.string().email(t("validation.emailInvalid")),
  });

  type ResendValues = z.infer<typeof resendSchema>;

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<ResendValues>({
    resolver: zodResolver<ResendValues>(resendSchema),
  });

  const [resendError, setResendError] = useState<string | null>(null);
  const resendMutation = useMutation({
    mutationFn: (email: string) => resendVerification(email),
    onError: (error) => setResendError(apiErrorMessage(error)),
    onSuccess: () => setResendError(null),
  });

  const onResend = (values: ResendValues) => {
    resendMutation.mutate(values.email);
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>{t("auth.verify.title")}</CardTitle>
          <CardDescription>
            {token
              ? t("auth.verify.verifying")
              : t("auth.verify.noTokenTitle")}
          </CardDescription>
        </CardHeader>
        <CardContent className="grid gap-4">
          {!token ? (
            <Alert variant="destructive">
              <AlertDescription>
                {t("auth.verify.noTokenMessage")}
              </AlertDescription>
            </Alert>
          ) : verificationQuery.isPending ? (
            <p className="text-sm text-muted-foreground">
              {t("auth.verify.verifying")}
            </p>
          ) : verificationQuery.isError ? (
            <Alert variant="destructive">
              <AlertTitle>{t("auth.verify.failureTitle")}</AlertTitle>
              <AlertDescription>
                {t("auth.verify.failureMessage")}
              </AlertDescription>
            </Alert>
          ) : verificationQuery.data ? (
            <>
              <Alert>
                <AlertTitle>{t("auth.verify.successTitle")}</AlertTitle>
                <AlertDescription>
                  {t("auth.verify.successMessage", {
                    email: verificationQuery.data.email,
                  })}
                </AlertDescription>
              </Alert>
              <Button
                type="button"
                className="w-full"
                onClick={() => navigate({ to: "/login" })}
              >
                {t("auth.verify.goToLogin")}
              </Button>
            </>
          ) : null}

          {(!token || verificationQuery.isError) && (
            <form
              onSubmit={handleSubmit(onResend)}
              className="grid gap-4 border-t border-border pt-4"
              noValidate
            >
              <h3 className="text-sm font-medium">
                {t("auth.verify.resendTitle")}
              </h3>
              {resendError ? (
                <Alert variant="destructive">
                  <AlertDescription>{resendError}</AlertDescription>
                </Alert>
              ) : null}
              {resendMutation.isSuccess ? (
                <Alert>
                  <AlertDescription>
                    {t("auth.verify.resendSuccess")}
                  </AlertDescription>
                </Alert>
              ) : null}
              <Field
                id="resend-email"
                label={t("auth.verify.resendEmail")}
                error={errors.email?.message}
              >
                <Input
                  id="resend-email"
                  type="email"
                  autoComplete="email"
                  placeholder={t("auth.verify.resendEmailPlaceholder")}
                  {...register("email")}
                />
              </Field>
              <Button
                type="submit"
                disabled={isSubmitting || resendMutation.isPending}
                className="w-full"
              >
                {isSubmitting || resendMutation.isPending
                  ? t("auth.verify.resendSubmitting")
                  : t("auth.verify.resendSubmit")}
              </Button>
            </form>
          )}

          <p className="text-center text-sm text-muted-foreground">
            <Link to="/login" className="font-medium text-foreground underline">
              {t("auth.verify.backToLogin")}
            </Link>
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
