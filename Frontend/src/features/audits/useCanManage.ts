import { useQuery } from "@tanstack/react-query";
import { getWebsite, listMembers } from "../../lib/api";
import { useAuthStore } from "../../stores/auth";

/**
 * Whether the signed-in user may start / cancel audits for a
 * website (Owner, Admin, Analyst — not Viewer).
 *
 * Neither the auth store nor the org store exposes the user's role
 * for the current organisation (the auth store only holds the
 * User, which has no role field), so the role is derived from the
 * organisation's member list: GET /websites/{id} gives the
 * organisation id, GET /organizations/{org_id}/members gives the
 * roles, and the current user is matched by user id.
 *
 * Returns `null` while the role is unknown (still loading, or the
 * member lookup failed / the user is not in the list). Callers
 * treat `null` as "show the action and let the API enforce it"
 * (the backend returns 403 for Viewers), so a failed lookup never
 * hides an action the user is allowed to do.
 */
export function useCanManageWebsite(
  websiteId: string | null | undefined,
): boolean | null {
  const user = useAuthStore((s) => s.user);

  const websiteQuery = useQuery({
    queryKey: ["website", websiteId],
    queryFn: () => getWebsite(websiteId as string),
    enabled: Boolean(websiteId),
  });

  const orgId = websiteQuery.data?.organization_id;

  const membersQuery = useQuery({
    queryKey: ["members", orgId],
    queryFn: () => listMembers(orgId as string),
    enabled: Boolean(orgId),
  });

  if (!user) return false;
  if (membersQuery.isError) return null;
  const member = membersQuery.data?.find((m) => m.user_id === user.id);
  if (!member) return null;
  return member.role !== "Viewer";
}
