// VI/EN display labels for dark-pattern finding enums (batch #17,
// taxonomy extended to Mathur 2019's 7 types in batch #25).
//
// The API and report snapshots keep the machine values (scarcity,
// medium, unreviewed, …); these maps only change what the UI shows.
// Unknown values fall back to the raw value, never to an empty label.
//
// `hidden_costs` / `preselection` are deprecated categories: no new
// finding uses them, but old findings keep their stored category, so
// they stay readable and are marked as legacy in the UI.

import type { Lang } from './i18n'

export const CATEGORY_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    sneaking: 'Lén lút',
    urgency: 'Gấp gáp',
    scarcity: 'Khan hiếm',
    misdirection: 'Đánh lạc hướng',
    social_proof: 'Bằng chứng xã hội',
    forced_action: 'Ép buộc hành động',
    obstruction: 'Cản trở',
    hidden_costs: 'Chi phí ẩn',
    preselection: 'Chọn trước',
  },
  en: {
    sneaking: 'Sneaking',
    urgency: 'Urgency',
    scarcity: 'Scarcity',
    misdirection: 'Misdirection',
    social_proof: 'Social proof',
    forced_action: 'Forced action',
    obstruction: 'Obstruction',
    hidden_costs: 'Hidden costs',
    preselection: 'Preselection',
  },
}

/** Categories no longer produced by the detector (batch #25). */
export const DEPRECATED_CATEGORIES = new Set(['hidden_costs', 'preselection'])

const DEPRECATED_SUFFIX: Record<Lang, string> = {
  vi: ' (cũ)',
  en: ' (legacy)',
}

/** IMT maxims (Witte et al. 2025): the four information-quality
 *  principles a finding may violate. Labels only — the frontend
 *  never derives maxims from a category; it only renders the
 *  `maxims` array when the API returns it (batch #25). */
export const MAXIM_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    quality: 'Chất lượng',
    quantity: 'Số lượng',
    relevance: 'Liên quan',
    clarity: 'Rõ ràng',
  },
  en: {
    quality: 'Quality',
    quantity: 'Quantity',
    relevance: 'Relevance',
    clarity: 'Clarity',
  },
}

export const SEVERITY_LABELS: Record<Lang, Record<string, string>> = {
  vi: { low: 'Thấp', medium: 'Trung bình', high: 'Cao' },
  en: { low: 'Low', medium: 'Medium', high: 'High' },
}

export const STATUS_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    unreviewed: 'Chưa xem xét',
    confirmed: 'Đã xác nhận',
    dismissed: 'Đã bác bỏ',
    false_positive: 'Báo sai',
  },
  en: {
    unreviewed: 'Unreviewed',
    confirmed: 'Confirmed',
    dismissed: 'Dismissed',
    false_positive: 'False positive',
  },
}

export function categoryLabel(value: string | null | undefined, lang: Lang): string {
  if (!value) return '—'
  const label = CATEGORY_LABELS[lang][value] ?? value
  return DEPRECATED_CATEGORIES.has(value) ? `${label}${DEPRECATED_SUFFIX[lang]}` : label
}

export function maximLabel(value: string | null | undefined, lang: Lang): string {
  if (!value) return '—'
  return MAXIM_LABELS[lang][value] ?? value
}

/** Localise a finding's `maxims` array; unknown values pass through
 *  raw, an empty/missing array yields an empty list (the caller hides
 *  the row entirely — no maxims are ever invented). */
export function maximLabels(
  values: string[] | null | undefined,
  lang: Lang,
): string[] {
  if (!values) return []
  return values.map((v) => maximLabel(v, lang))
}

export function severityLabel(value: string | null | undefined, lang: Lang): string {
  if (!value) return '—'
  return SEVERITY_LABELS[lang][value] ?? value
}

export function statusLabel(value: string | null | undefined, lang: Lang): string {
  if (!value) return '—'
  return STATUS_LABELS[lang][value] ?? value
}

/** Localise the keys of a `{ enumValue: count }` record, e.g. the
 *  `by_category` / `by_severity` / `by_status` summaries. */
export function localiseCounts(
  counts: Record<string, number> | null | undefined,
  label: (value: string, lang: Lang) => string,
  lang: Lang,
): Record<string, number> | null {
  if (!counts) return null
  return Object.fromEntries(
    Object.entries(counts).map(([k, v]) => [label(k, lang), v]),
  )
}
