import { useForm } from "react-hook-form";
import { z } from "zod";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { zodResolver } from "../../lib/form";
import { apiErrorMessage, createOrganization } from "../../lib/api";
import { useOrgStore } from "../../stores/org";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import { Field } from "../../components/ui/Field";
import { Input } from "../../components/ui/Input";

/**
 * POST /api/v1/organizations {name}. The creator becomes Owner.
 * On success the new organisation becomes the current one.
 */
export function OrganizationCreateForm({
  onCreated,
}: {
  onCreated?: () => void;
}) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const setCurrentOrgId = useOrgStore((s) => s.setCurrentOrgId);

  const createSchema = z.object({
    name: z
      .string()
      .min(1, t("validation.nameRequired"))
      .max(100, t("validation.nameMax")),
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
    mutationFn: (values: CreateValues) => createOrganization(values),
    onSuccess: async (organization) => {
      await queryClient.invalidateQueries({ queryKey: ["organizations"] });
      setCurrentOrgId(organization.id);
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
            {t("organizations.createSuccess", {
              name: mutation.data.name,
            })}
          </AlertDescription>
        </Alert>
      ) : null}
      <Field
        id="org-name"
        label={t("organizations.createName")}
        error={errors.name?.message}
      >
        <Input
          id="org-name"
          autoComplete="organization"
          placeholder={t("organizations.createNamePlaceholder")}
          {...register("name")}
        />
      </Field>
      <Button type="submit" disabled={isSubmitting || mutation.isPending}>
        {isSubmitting || mutation.isPending
          ? t("organizations.createSubmitting")
          : t("organizations.createSubmit")}
      </Button>
    </form>
  );
}
