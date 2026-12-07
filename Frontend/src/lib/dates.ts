import { useQuery } from '@tanstack/react-query'
import { settingsApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'

/** The current org's IANA timezone, for date display (batch #14).
 * Reads the same cached settings query the Settings page uses, so
 * it costs no extra request when that page already loaded it.
 * Returns undefined when no org is selected or no settings were
 * ever saved — callers then fall back to the browser's timezone.
 * The backend stores UTC everywhere; only display converts. */
export function useOrgTimezone(): string | undefined {
  const { org } = useOrg()
  const { data } = useQuery({
    queryKey: ['settings', org?.id],
    queryFn: () => settingsApi.get(org!.id),
    enabled: !!org,
  })
  return data?.timezone || undefined
}

/** Format an ISO date in the given IANA timezone (or the browser's
 * when none is given). Invalid timezones fall back to the browser's
 * instead of throwing. */
export function formatDateTime(
  value: string | null | undefined,
  timeZone?: string | null,
): string {
  if (!value) return '—'
  try {
    return new Date(value).toLocaleString(undefined, timeZone ? { timeZone } : undefined)
  } catch {
    return value
  }
}
