/**
 * Display helpers for plan cards (landing + billing).
 *
 * Two display problems they fix:
 * - The seeded plan `features` used to restate limits the card
 *   already renders ("1 website", "4 audits/month", "Unlimited
 *   audits (fair use)"). Since batch 26.28 the card renders only
 *   max organizations + browser scans/month (one website per
 *   organization for every plan, audits unlimited), so those old
 *   count-like entries would be wrong, not just duplicated.
 *   Older databases still carry them, so they are filtered out
 *   here instead of relying on the stored data.
 * - Stored plan descriptions are English. The Vietnamese
 *   translations live here, keyed by plan code, so existing
 *   databases show Vietnamese without a data migration. Unknown
 *   codes fall back to the stored description, so an admin-added
 *   plan never renders blank. English keeps the stored text.
 */

const VI_DESCRIPTIONS: Record<string, string> = {
  free: 'Gói Free — dùng miễn phí.',
  starter: 'Cho shop nhỏ mới bắt đầu với phân tích độ tin cậy.',
  growth: 'Cho store đang phát triển, cần audit và phân tích liên tục.',
  // Batch 26.68: no "(điều khoản mẫu)" — Alan removed the sample label.
  enterprise: 'Cho doanh nghiệp lớn với nhu cầu riêng.',
}

/** Localised description: Vietnamese from the map, otherwise the stored text. */
export function planDescription(code: string, lang: 'vi' | 'en', fallback: string): string {
  if (lang === 'vi') return VI_DESCRIPTIONS[code] ?? fallback
  return fallback
}

const COUNT_WEBSITES = /^\d+\s+websites?$/i
const COUNT_AUDITS = /^\d+\s+audits?\s*\/\s*month$/i
const UNLIMITED_AUDITS = /^unlimited audits/i

/** True when a stored feature string only restates a limit the card already shows. */
export function isCountFeature(feature: string): boolean {
  const f = feature.trim()
  return COUNT_WEBSITES.test(f) || COUNT_AUDITS.test(f) || UNLIMITED_AUDITS.test(f)
}

/**
 * Localised feature bullet (batch 26.68). Stored feature strings
 * are English and render as-is in both languages — except the
 * Enterprise support line, which Alan asked to store in
 * Vietnamese ("Hỗ trợ ưu tiên"), so English cards map it back to
 * "Priority support". Unknown strings pass through unchanged.
 */
export function planFeatureLabel(feature: string, lang: 'vi' | 'en'): string {
  if (lang === 'en' && feature.trim() === 'Hỗ trợ ưu tiên') return 'Priority support'
  return feature
}
