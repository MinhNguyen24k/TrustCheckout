import type { Lang } from '@/lib/i18n'

/** Human-readable duration (batch 26.36): days/hours/minutes instead
 *  of raw minute counts like "10031m 0s". At most two units shown. */
export function fmtDuration(seconds: number | null, lang: Lang): string {
  if (seconds === null || !Number.isFinite(seconds)) return '—'
  const total = Math.round(Math.abs(seconds))
  const units =
    lang === 'vi'
      ? { day: 'ngày', hour: 'giờ', minute: 'phút', second: 'giây' }
      : { day: 'd', hour: 'h', minute: 'min', second: 's' }
  if (total < 60) return `${total} ${units.second}`
  const days = Math.floor(total / 86400)
  const hours = Math.floor((total % 86400) / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const secs = total % 60
  if (days > 0) {
    return hours > 0 ? `${days} ${units.day} ${hours} ${units.hour}` : `${days} ${units.day}`
  }
  if (hours > 0) {
    return minutes > 0
      ? `${hours} ${units.hour} ${minutes} ${units.minute}`
      : `${hours} ${units.hour}`
  }
  return secs > 0 ? `${minutes} ${units.minute} ${secs} ${units.second}` : `${minutes} ${units.minute}`
}
