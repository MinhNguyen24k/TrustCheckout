import { useForm } from "react-hook-form";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { zodResolver } from "../../lib/form";
import { apiErrorMessage, createWebsite } from "../../lib/api";
import { useOrgStore } from "../../stores/org";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";

/**
 * POST /api/v1/organizations/{org_id}/websites.
 * The URL must be http/https; the backend normalises it and rejects
 * duplicates (409). Empty optional fields are sent as undefined.
 */
export function WebsiteCreateForm({
  orgId,
  onCreated,
}: {
  orgId: string;
  onCreated?: () => void;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const setCurrentWebsiteId = useOrgStore((s) => s.setCurrentWebsiteId);

  const createSchema = z.object({
    name: z
      .string()
      .min(1, t("validation.nameRequired"))
      .max(100, t("validation.nameMax")),
    url: z
      .string()
      .url(t("validation.urlInvalid"))
      .refine(
        (value) =>
          value.startsWith("http://") || value.startsWith("https://"),
        t("validation.urlHttp"),
      ),
    business_category: z
      .string()
      .max(100, t("validation.categoryMax"))
      .optional(),
    description: z
      .string()
      .max(500, t("validation.descriptionMax"))
      .optional(),
  });

  type CreateValues = z.infer<typeof createSchema>;

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<CreateValues>({
    resolver: zodResolver<CreateValues>(createSchema),
  });

  const mutation = useMutation({
    mutationFn: (values: CreateValues) =>
      createWebsite(orgId, {
        name: values.name,
        url: values.url,
        business_category: values.business_category || undefined,
        description: values.description || undefined,
      }),
    onSuccess: async (website) => {
      await queryClient.invalidateQueries({
        queryKey: ["websites", orgId],
      });
      setCurrentWebsiteId(website.id);
      reset();
      onCreated?.();
    },
  });

  const onSubmit = (values: CreateValues) => {
    mutation.mutate(values);
  };

  return (
    <form onSubmit={handleSubmit(onSubmit)} className="grid gap-4" noValidate>
      {mutation.isError ? (
        <Alert variant="destructive">
          <AlertDescription>
            {apiErrorMessage(mutation.error)}
          </AlertDescription>
        </Alert>
      ) : null}
      {mutation.isSuccess ? (
        <Alert>
          <AlertDescription>
            {t("websites.createSuccess", { name: mutation.data.name })}
          </AlertDescription>
        </Alert>
      ) : null}
      <Field
        id="website-name"
        label={t("websites.name")}
        error={errors.name?.message}
      >
        <Input
          id="website-name"
          placeholder={t("websites.namePlaceholder")}
          {...register("name")}
        />
      </Field>
      <Field
        id="website-url"
        label={t("websites.url")}
        error={errors.url?.message}
      >
        <Input
          id="website-url"
          type="url"
          inputMode="url"
          placeholder="https://example.com"
          {...register("url")}
        />
      </Field>
      <Field
        id="website-category"
        label={t("websites.category")}
        error={errors.business_category?.message}
      >
        <Input
          id="website-category"
          placeholder={t("websites.categoryPlaceholder")}
          {...register("business_category")}
        />
      </Field>
      <Field
        id="website-description"
        label={t("websites.description")}
        error={errors.description?.message}
      >
        <Input
          id="website-description"
          placeholder={t("websites.descriptionPlaceholder")}
          {...register("description")}
        />
      </Field>
      <Button type="submit" disabled={isSubmitting || mutation.isPending}>
        {isSubmitting || mutation.isPending
          ? t("websites.createSubmitting")
          : t("websites.createSubmit")}
      </Button>
    </form>
  );
}
