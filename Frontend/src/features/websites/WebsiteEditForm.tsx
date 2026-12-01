import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { zodResolver } from "../../lib/form";
import { apiErrorMessage, updateWebsite } from "../../lib/api";
import type { Website } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";

/**
 * PATCH /api/v1/websites/{website_id} — name, business_category,
 * description only. The URL cannot be changed in Phase 2.
 */
export function WebsiteEditForm({ website }: { website: Website }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();

  const editSchema = z.object({
    name: z
      .string()
      .min(1, t("validation.nameRequired"))
      .max(100, t("validation.nameMax")),
    business_category: z
      .string()
      .max(100, t("validation.categoryMax"))
      .optional(),
    description: z
      .string()
      .max(500, t("validation.descriptionMax"))
      .optional(),
  });

  type EditValues = z.infer<typeof editSchema>;

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<EditValues>({
    resolver: zodResolver<EditValues>(editSchema),
    defaultValues: {
      name: website.name,
      business_category: website.business_category ?? "",
      description: website.description ?? "",
    },
  });

  // The form edits the selected website; re-fill when it changes.
  useEffect(() => {
    reset({
      name: website.name,
      business_category: website.business_category ?? "",
      description: website.description ?? "",
    });
  }, [website, reset]);

  const mutation = useMutation({
    mutationFn: (values: EditValues) =>
      updateWebsite(website.id, {
        name: values.name,
        business_category: values.business_category || undefined,
        description: values.description || undefined,
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["websites"] });
      await queryClient.invalidateQueries({
        queryKey: ["website", website.id],
      });
    },
  });

  const onSubmit = (values: EditValues) => {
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
          <AlertDescription>{t("websites.editSuccess")}</AlertDescription>
        </Alert>
      ) : null}
      <Field
        id="edit-website-name"
        label={t("websites.name")}
        error={errors.name?.message}
      >
        <Input id="edit-website-name" {...register("name")} />
      </Field>
      <Field
        id="edit-website-category"
        label={t("websites.category")}
        error={errors.business_category?.message}
      >
        <Input
          id="edit-website-category"
          placeholder={t("websites.categoryPlaceholder")}
          {...register("business_category")}
        />
      </Field>
      <Field
        id="edit-website-description"
        label={t("websites.description")}
        error={errors.description?.message}
      >
        <Input
          id="edit-website-description"
          placeholder={t("websites.descriptionPlaceholder")}
          {...register("description")}
        />
      </Field>
      <p className="text-xs text-muted-foreground">{t("websites.editNote")}</p>
      <Button type="submit" disabled={isSubmitting || mutation.isPending}>
        {isSubmitting || mutation.isPending
          ? t("websites.editSubmitting")
          : t("websites.editSubmit")}
      </Button>
    </form>
  );
}
