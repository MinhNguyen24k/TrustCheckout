import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Link, useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";
import { zodResolver } from "../../lib/form";
import { apiErrorMessage, register as registerApi } from "../../lib/api";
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
 * POST /api/v1/auth/register.
 * On success shows a real confirmation: the email the verification
 * message was sent to, plus the dev-only verification_url when the
 * API returns one (no SMTP configured). No fake success — the panel
 * only appears after a 201.
 */
export function RegisterForm() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [registeredEmail, setRegisteredEmail] = useState<string | null>(null);
  const [verificationUrl, setVerificationUrl] = useState<string | null>(null);

  const registerSchema = z.object({
    full_name: z.string().min(1, t("validation.fullNameRequired")),
    email: z.string().email(t("validation.emailInvalid")),
    password: z.string().min(8, t("validation.passwordMin")),
  });

  type RegisterValues = z.infer<typeof registerSchema>;

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({
    resolver: zodResolver<RegisterValues>(registerSchema),
  });

  const onSubmit = async (values: RegisterValues) => {
    setSubmitError(null);
    try {
      const response = await registerApi(values);
      setRegisteredEmail(response.user.email);
      setVerificationUrl(response.verification_url ?? null);
    } catch (error) {
      setSubmitError(apiErrorMessage(error));
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4 py-8">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>{t("auth.register.title")}</CardTitle>
          <CardDescription>{t("auth.register.subtitle")}</CardDescription>
        </CardHeader>
        <CardContent>
          {registeredEmail ? (
            <div className="grid gap-4">
              <Alert>
                <AlertTitle>{t("auth.register.successTitle")}</AlertTitle>
                <AlertDescription>
                  {t("auth.register.successMessage", {
                    email: registeredEmail,
                  })}
                </AlertDescription>
              </Alert>
              {verificationUrl ? (
                <Alert>
                  <AlertTitle>
                    {t("auth.register.devVerificationTitle")}
                  </AlertTitle>
                  <AlertDescription>
                    {t("auth.register.devVerificationMessage")}{" "}
                    <a
                      href={verificationUrl}
                      className="font-medium text-foreground underline"
                    >
                      {t("auth.register.devVerificationLink")}
                    </a>
                  </AlertDescription>
                </Alert>
              ) : null}
              <Button
                type="button"
                className="w-full"
                onClick={() => navigate({ to: "/login" })}
              >
                {t("auth.register.goToLogin")}
              </Button>
            </div>
          ) : (
            <>
              <form
                onSubmit={handleSubmit(onSubmit)}
                className="grid gap-4"
                noValidate
              >
                {submitError ? (
                  <Alert variant="destructive">
                    <AlertDescription>{submitError}</AlertDescription>
                  </Alert>
                ) : null}
                <Field
                  id="full_name"
                  label={t("auth.register.fullName")}
                  error={errors.full_name?.message}
                >
                  <Input
                    id="full_name"
                    autoComplete="name"
                    placeholder={t("auth.register.fullNamePlaceholder")}
                    {...register("full_name")}
                  />
                </Field>
                <Field
                  id="email"
                  label={t("auth.register.email")}
                  error={errors.email?.message}
                >
                  <Input
                    id="email"
                    type="email"
                    autoComplete="email"
                    placeholder={t("auth.register.emailPlaceholder")}
                    {...register("email")}
                  />
                </Field>
                <Field
                  id="password"
                  label={t("auth.register.password")}
                  hint={t("auth.register.passwordHint")}
                  error={errors.password?.message}
                >
                  <Input
                    id="password"
                    type="password"
                    autoComplete="new-password"
                    {...register("password")}
                  />
                </Field>
                <Button type="submit" disabled={isSubmitting} className="w-full">
                  {isSubmitting
                    ? t("auth.register.submitting")
                    : t("auth.register.submit")}
                </Button>
              </form>
              <p className="mt-4 text-center text-sm text-muted-foreground">
                {t("auth.register.hasAccount")}{" "}
                <Link
                  to="/login"
                  className="font-medium text-foreground underline"
                >
                  {t("auth.register.signIn")}
                </Link>
              </p>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
