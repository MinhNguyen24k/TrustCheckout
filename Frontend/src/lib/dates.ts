import { useQuery } from '@tanstack/react-query'
import { settingsApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import type { Lang } from '@/lib/i18n'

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

function currentLang(lang?: Lang): Lang {
  if (lang) return lang
  try {
    return localStorage.getItem('tc-lang') === 'en' ? 'en' : 'vi'
  } catch {
    return 'vi'
  }
}

/** Format an ISO date for display (batch 26.80): VI is always
 *  dd/MM/yyyy, HH:mm:ss (24h) and EN is MM/dd/yyyy, h:mm:ss AM/PM,
 *  regardless of the browser/OS locale — previously the browser
 *  default leaked US format into the Vietnamese UI. Pass the org's
 *  IANA timezone to render in that zone; without one the browser's
 *  timezone is used. Display only; API payloads are untouched. */
export function formatDateTime(
  value: string | null | undefined,
  timeZone?: string | null,
  lang?: Lang,
): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const locale = currentLang(lang) === 'vi' ? 'vi-VN' : 'en-US'
  const options: Intl.DateTimeFormatOptions = {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hourCycle: currentLang(lang) === 'vi' ? 'h23' : 'h12',
    ...(timeZone ? { timeZone } : {}),
  }
  const render = (opts: Intl.DateTimeFormatOptions): string => {
    const parts = new Intl.DateTimeFormat(locale, opts).formatToParts(date)
    const get = (type: string) => parts.find((x) => x.type === type)?.value ?? ''
    const day = get('day')
    const month = get('month')
    const year = get('year')
    const time = `${get('hour')}:${get('minute')}:${get('second')}`
    if (currentLang(lang) === 'vi') return `${day}/${month}/${year}, ${time}`
    const period = get('dayPeriod')
    return `${month}/${day}/${year}, ${time}${period ? ` ${period}` : ''}`
  }
  try {
    return render(options)
  } catch {
    try {
      return render({ ...options, timeZone: undefined })
    } catch {
      return value
    }
  }
}
