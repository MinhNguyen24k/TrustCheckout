import type { Lang } from '@/lib/i18n'

/**
 * Process Mining premium-feature levels (batch 26.44).
 *
 * The level lives on the plan (`process_mining_level`,
 * admin-editable) and the backend enforces it; these labels are
 * display only. IMPORTANT semantics: every existing Process Mining
 * analysis (overview, diagram, bottlenecks, staff, conformance,
 * before/after comparison) is available on EVERY plan. The level
 * only gates the NEW premium features:
 *   1 = no new premium features yet
 *   2 = automatic data collection (tracking) + alerts
 *   3 = + journey segments / dropped-session replay, standard
 *       process config (SLA / cost / owner), simulation
 *   4 = + remediation task assignment, dark-pattern impact on the
 *       drop-off step / revenue at risk
 */
export const PROCESS_MINING_LEVEL_LABELS: Record<Lang, Record<number, string>> = {
  vi: {
    1: 'Khai phá quy trình đầy đủ; chưa mở tính năng cao cấp mới',
    2: 'Khai phá quy trình cao cấp: thu dữ liệu tự động & cảnh báo',
    3: 'Khai phá quy trình cao cấp: thêm hành trình theo nhóm/phiên, quy trình chuẩn (SLA/chi phí/người chịu trách nhiệm) & mô phỏng',
    4: 'Khai phá quy trình cao cấp toàn diện: thêm khắc phục giao việc & tác động dark pattern lên bước rớt/doanh thu có thể mất',
  },
  en: {
    1: 'Full process mining; new premium features not included yet',
    2: 'Premium process mining: automatic data collection & alerts',
    3: 'Premium process mining: plus journey segments/session replay, standard process (SLA/cost/owner) & simulation',
    4: 'Full premium process mining: plus remediation assignment & dark-pattern impact on drop-off/revenue at risk',
  },
}

export function processMiningLevelLabel(level: number, lang: Lang): string {
  const clamped = Math.min(4, Math.max(1, level || 1))
  return PROCESS_MINING_LEVEL_LABELS[lang][clamped]
}

/** Premium feature keys, mirroring the backend `features` object. */
export type ProcessPremiumFeature =
  | 'tracking'
  | 'alerts'
  | 'journey_segments'
  | 'step_config'
  | 'simulation'
  | 'remediation'
  | 'dark_pattern_impact'

/** Minimum plan level per premium feature (backend enforces it). */
export const PROCESS_PREMIUM_FEATURE_LEVELS: Record<ProcessPremiumFeature, number> = {
  tracking: 2,
  alerts: 2,
  journey_segments: 3,
  step_config: 3,
  simulation: 3,
  remediation: 4,
  dark_pattern_impact: 4,
}
