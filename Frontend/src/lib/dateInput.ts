import type { Lang } from '@/lib/i18n'

/** Pure parse/format logic for the localized date field (batch 26.82).
 * The wire value stays ISO (`yyyy-mm-dd`, or `yyyy-mm-ddTHH:mm` with
 * time) exactly as the native input produced; only the visible text
 * is localized: VI dd/mm/yyyy, EN mm/dd/yyyy, 24h time in both. */

export function isLeapYear(year: number): boolean {
  return year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
}

export function daysInMonth(year: number, month: number): number {
  return [31, isLeapYear(year) ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][
    month - 1
  ]
}

export function isValidYmd(year: number, month: number, day: number): boolean {
  return (
    Number.isInteger(year) &&
    year >= 1 &&
    year <= 9999 &&
    month >= 1 &&
    month <= 12 &&
    day >= 1 &&
    day <= daysInMonth(year, month)
  )
}

const pad = (n: number) => String(n).padStart(2, '0')

/** ISO value -> localized display text. Empty/invalid ISO -> ''. */
export function isoToDisplay(
  iso: string,
  lang: Lang,
  withTime = false,
): string {
  if (!iso) return ''
  const m = iso.match(
    /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/,
  )
  if (!m) return ''
  const [, y, mo, d, hh, mm] = m
  const date =
    lang === 'vi' ? `${d}/${mo}/${y}` : `${mo}/${d}/${y}`
  if (withTime && hh !== undefined) return `${date} ${hh}:${mm}`
  return date
}

/** Localized display text -> ISO value.
 * Returns '' for empty input, the ISO string for a real calendar
 * date, and null for anything invalid (31/02, 29/02 non-leap, …).
 * Also accepts a pasted ISO date. */
export function displayToIso(
  text: string,
  lang: Lang,
  withTime = false,
): string | null {
  const trimmed = text.trim()
  if (!trimmed) return ''
  const isoMatch = trimmed.match(
    /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2}))?$/,
  )
  if (isoMatch) {
    const [, y, mo, d, hh, mm] = isoMatch
    return buildIso(+y, +mo, +d, hh, mm, withTime)
  }
  const m = trimmed.match(
    /^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:\s+(\d{1,2}):(\d{2}))?$/,
  )
  if (!m) return null
  const [, a, b, y, hh, mm] = m
  const day = lang === 'vi' ? +a : +b
  const month = lang === 'vi' ? +b : +a
  return buildIso(+y, month, day, hh, mm, withTime)
}

function buildIso(
  year: number,
  month: number,
  day: number,
  hh: string | undefined,
  mm: string | undefined,
  withTime: boolean,
): string | null {
  if (!isValidYmd(year, month, day)) return null
  const date = `${String(year).padStart(4, '0')}-${pad(month)}-${pad(day)}`
  if (!withTime) return date
  const hour = hh === undefined ? 0 : +hh
  const minute = mm === undefined ? 0 : +mm
  if (hour > 23 || minute > 59) return null
  return `${date}T${pad(hour)}:${pad(minute)}`
}

/** Progressive mask while typing: digits only, separators inserted
 * automatically (dd/mm/yyyy, plus " HH:mm" when withTime). */
export function maskDateInput(raw: string, withTime = false): string {
  const digits = raw.replace(/\D/g, '').slice(0, withTime ? 12 : 8)
  let out = digits.slice(0, 2)
  if (digits.length > 2) out += `/${digits.slice(2, 4)}`
  if (digits.length > 4) out += `/${digits.slice(4, 8)}`
  if (withTime && digits.length > 8) out += ` ${digits.slice(8, 10)}`
  if (withTime && digits.length > 10) out += `:${digits.slice(10, 12)}`
  return out
}

export function datePlaceholder(lang: Lang, withTime = false): string {
  const date = lang === 'vi' ? 'dd/mm/yyyy' : 'mm/dd/yyyy'
  return withTime ? `${date} HH:mm` : date
}
