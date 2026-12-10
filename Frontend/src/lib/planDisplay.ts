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
  starter: 'Cho shop nhỏ mới bắt đầu.',
  growth: 'Cho store đang phát triển.',
  // Batch 26.68: no "(điều khoản mẫu)" — Alan removed the sample label.
  enterprise: 'Cho doanh nghiệp lớn.',
}

const EN_DESCRIPTIONS: Record<string, string> = {
  free: 'Free plan.',
  starter: 'For a small shop getting started.',
  growth: 'For a growing store.',
  enterprise: 'For larger businesses.',
}

/** Localised description: from the map, otherwise the stored text. */
export function planDescription(code: string, lang: 'vi' | 'en', fallback: string): string {
  if (lang === 'vi') return VI_DESCRIPTIONS[code] ?? fallback
  return EN_DESCRIPTIONS[code] ?? fallback
}

/**
 * Core pricing-card lines (batch 26.71). The cards no longer repeat
 * the same eight common features on every plan; each plan shows only
 * its core difference and inherits the tier below it. The limits
 * (organizations / browser scans) are rendered separately by the
 * card, so they are not duplicated here.
 */
const CORE_LINES: Record<string, Record<'vi' | 'en', string[]>> = {
  free: {
    vi: ['Kiểm toán website & phát hiện dark pattern', 'Hành trình khách hàng'],
    en: ['Website audit & dark-pattern detection', 'Customer journey'],
  },
  starter: {
    vi: ['Mọi tính năng Free'],
    en: ['Everything in Free'],
  },
  growth: {
    vi: ['Mọi tính năng Starter'],
    en: ['Everything in Starter'],
  },
  enterprise: {
    vi: ['Mọi tính năng Growth'],
    en: ['Everything in Growth'],
  },
}

/** Core lines for a plan code; unknown (admin-added) plans show none. */
export function planCoreLines(code: string, lang: 'vi' | 'en'): string[] {
  return CORE_LINES[code]?.[lang] ?? []
}

/**
 * Extra lines shown after the Premium block (batch 26.71): only
 * Enterprise adds priority support and custom limits.
 */
const EXTRA_LINES: Record<string, Record<'vi' | 'en', string[]>> = {
  enterprise: {
    vi: ['Hỗ trợ ưu tiên & giới hạn tùy chỉnh'],
    en: ['Priority support & custom limits'],
  },
}

/** Extra lines for a plan code; most plans show none. */
export function planExtraLines(code: string, lang: 'vi' | 'en'): string[] {
  return EXTRA_LINES[code]?.[lang] ?? []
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
 * Localised feature bullet (batches 26.68, 26.70). Stored feature
 * strings are English; Vietnamese cards map them to Vietnamese so
 * the pricing cards are not half English / half Vietnamese. The
 * Enterprise support line is stored in Vietnamese ("Hỗ trợ ưu
 * tiên"), so English cards map it back to "Priority support".
 * Unknown strings pass through unchanged.
 */
const VI_FEATURE_LABELS: Record<string, string> = {
  'Dark-pattern detection': 'Phát hiện dark pattern',
  'CSV import': 'Nhập CSV',
  'Customer journey analytics': 'Hành trình khách hàng',
  'Process mining': 'Khai phá quy trình',
  'Risk assessment': 'Đánh giá rủi ro',
  'Recommendation engine': 'Khuyến nghị',
  Reports: 'Báo cáo',
  Overview: 'Tổng quan',
  'Custom limits on request': 'Giới hạn tùy chỉnh',
}

export function planFeatureLabel(feature: string, lang: 'vi' | 'en'): string {
  const f = feature.trim()
  if (lang === 'en' && f === 'Hỗ trợ ưu tiên') return 'Priority support'
  if (lang === 'vi') return VI_FEATURE_LABELS[f] ?? feature
  return feature
}
