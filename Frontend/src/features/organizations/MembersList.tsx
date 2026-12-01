import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import {
  apiErrorMessage,
  listMembers,
  removeMember,
  updateMember,
} from "../../lib/api";
import { useAuthStore } from "../../stores/auth";
import { formatDate } from "../../lib/utils";
import type { Role } from "../../types";
import { Alert, AlertDescription } from "../../components/ui/Alert";
import { Button } from "../../components/ui/Button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../../components/ui/Card";

const ROLES: Role[] = ["Owner", "Admin", "Analyst", "Viewer"];

/**
 * GET /api/v1/organizations/{org_id}/members.
 *
 * Role controls are shown only to Owner/Admin members (the backend
 * enforces the same rule). The Owner role can never be changed or
 * removed from here — the backend rejects it as well.
 */
export function MembersList({ orgId }: { orgId: string }) {
  const { t, i18n } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const queryClient = useQueryClient();

  const membersQuery = useQuery({
    queryKey: ["organizations", orgId, "members"],
    queryFn: () => listMembers(orgId),
  });

  const invalidate = () =>
    queryClient.invalidateQueries({
      queryKey: ["organizations", orgId, "members"],
    });

  const updateRoleMutation = useMutation({
    mutationFn: ({ userId, role }: { userId: string; role: Role }) =>
      updateMember(orgId, userId, { role }),
    onSuccess: invalidate,
  });

  const removeMutation = useMutation({
    mutationFn: (userId: string) => removeMember(orgId, userId),
    onSuccess: invalidate,
  });

  const members = membersQuery.data ?? [];
  const myRole = members.find((m) => m.user_id === user?.id)?.role;
  const canManage = myRole === "Owner" || myRole === "Admin";

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("organizations.membersTitle")}</CardTitle>
        <CardDescription>
          {canManage
            ? t("organizations.membersCanManage")
            : t("organizations.membersHint")}
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-4">
        {updateRoleMutation.isError ? (
          <Alert variant="destructive">
            <AlertDescription>
              {apiErrorMessage(updateRoleMutation.error)}
            </AlertDescription>
          </Alert>
        ) : null}
        {updateRoleMutation.isSuccess ? (
          <Alert>
            <AlertDescription>
              {t("organizations.memberRoleUpdated")}
            </AlertDescription>
          </Alert>
        ) : null}
        {removeMutation.isError ? (
          <Alert variant="destructive">
            <AlertDescription>
              {apiErrorMessage(removeMutation.error)}
            </AlertDescription>
          </Alert>
        ) : null}

        {membersQuery.isPending ? (
          <p className="text-sm text-muted-foreground">
            {t("organizations.membersLoading")}
          </p>
        ) : membersQuery.isError ? (
          <Alert variant="destructive">
            <AlertDescription>
              {t("organizations.membersLoadError")}
            </AlertDescription>
          </Alert>
        ) : members.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {t("organizations.membersEmpty")}
          </p>
        ) : (
          <ul className="divide-y divide-border">
            {members.map((member) => {
              const isOwner = member.role === "Owner";
              const isMe = member.user_id === user?.id;
              return (
                <li
                  key={member.user_id}
                  className="flex flex-wrap items-center gap-3 py-3"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">
                      {member.full_name}
                      {isMe ? ` (${t("organizations.memberYou")})` : ""}
                    </p>
                    <p className="truncate text-sm text-muted-foreground">
                      {member.email}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {t("organizations.memberJoined", {
                        date: formatDate(member.joined_at, i18n.language),
                      })}
                    </p>
                  </div>
                  {canManage ? (
                    <>
                      <label className="flex items-center gap-2 text-sm">
                        <span className="sr-only">
                          {t("organizations.memberRole")}
                        </span>
                        <select
                          value={member.role}
                          disabled={isOwner || updateRoleMutation.isPending}
                          onChange={(event) =>
                            updateRoleMutation.mutate({
                              userId: member.user_id,
                              role: event.target.value as Role,
                            })
                          }
                          aria-label={t("organizations.memberRole")}
                          className="h-9 rounded-md border border-input bg-background px-2 text-sm text-foreground focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50"
                        >
                          {ROLES.map((role) => (
                            <option key={role} value={role}>
                              {t(`organizations.role.${role}`)}
                            </option>
                          ))}
                        </select>
                      </label>
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        disabled={isOwner || removeMutation.isPending}
                        onClick={() => {
                          if (
                            window.confirm(
                              t("organizations.memberRemoveConfirm", {
                                name: member.full_name,
                              }),
                            )
                          ) {
                            removeMutation.mutate(member.user_id);
                          }
                        }}
                      >
                        {t("organizations.memberRemove")}
                      </Button>
                    </>
                  ) : (
                    <span className="rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">
                      {t(`organizations.role.${member.role}`)}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}
