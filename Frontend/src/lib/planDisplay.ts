/**
 * Display helpers for plan cards (landing + billing).
 *
 * Two display problems they fix:
 * - The seeded plan `features` used to restate the website/audit
 *   limits the card already renders from `max_websites` /
 *   `max_audits_per_month` ("1 website", "4 audits/month",
 *   "Unlimited audits (fair use)"). Older databases still carry
 *   those rows, so the count-like entries are filtered out here
 *   instead of relying on the stored data. The backend seed no
 *   longer writes them (see PLANS in billing_service.py).
 * - Stored plan descriptions are English. The Vietnamese
 *   translations live here, keyed by plan code, so existing
 *   databases show Vietnamese without a data migration. Unknown
 *   codes fall back to the stored description, so an admin-added
 *   plan never renders blank. English keeps the stored text.
 */

const VI_DESCRIPTIONS: Record<string, string> = {
  free: 'Dùng thử TrustCheckout miễn phí.',
  starter: 'Cho shop nhỏ mới bắt đầu với phân tích độ tin cậy.',
  growth: 'Cho store đang phát triển, cần audit và phân tích liên tục.',
  enterprise: 'Cho doanh nghiệp lớn với nhu cầu riêng (điều khoản mẫu).',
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
